"""Fixed-material purchasing policy, shared by every commercial entry point.

Lock order: settings marker -> ledger/task -> balances/orders. Network reads
stay outside this short transaction (including the warehouse coordinator).
"""
from functools import wraps
from contextvars import ContextVar

from django.db import transaction
from ..shared.errors import DomainError, require
from ..shared.services import signature
from ..settings.resolver import effective_data, invalidate_read_cache, settings_read_scope

_locked_policy = ContextVar('procurement_policy_locked', default=False)


def policy_transaction(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        from ..settings.services import _lock_global
        with transaction.atomic():
            if _locked_policy.get():
                return fn(*args, **kwargs)
            _lock_global()
            invalidate_read_cache()
            token = _locked_policy.set(True)
            try:
                with settings_read_scope():
                    return fn(*args, **kwargs)
            finally:
                _locked_policy.reset(token)
    return wrapped


def policy():
    value = effective_data()
    rules = {str(row['itemId']): list(row['userIds'])
             for row in value['productRules'].get('materialPurchasers', [])}
    # Independent from unrelated public-setting edits.
    version = signature(sorted((key, sorted(users)) for key, users in rules.items()))
    return rules, version


def valid_purchaser(ctx, user_id):
    try:
        ctx.employee(user_id, business=True)
        return True
    except DomainError:
        return False


def assign(ctx, item_id, registrant, requested='', *, expected_version=None, current=None,
           policy_snapshot=None, validate_purchaser=None):
    rules, version = policy_snapshot if policy_snapshot is not None else policy()
    allowed = rules.get(str(item_id), [])
    require(expected_version in (None, '', version), '固定物料规则已变化，请刷新后重新选择采购负责人，草稿已保留',
            code='MATERIAL_RULE_CHANGED', status=409)
    if allowed:
        recipient = requested or (allowed[0] if len(allowed) == 1 else '')
        require(recipient, '该物料有多名允许采购人员，请到新版桌面选择采购负责人',
                code='MATERIAL_PURCHASER_REQUIRED', status=409)
        require(recipient in allowed, '采购负责人不在该物料的允许名单内', code='MATERIAL_PURCHASER_FORBIDDEN', status=403)
    else:
        recipient = requested or current or registrant
    if validate_purchaser is None:
        ctx.employee(recipient, business=True)
    else:
        validate_purchaser(recipient)
    return recipient, {'source': 'material_rule' if allowed else 'registrant',
                       'ruleVersion': version, 'allowedUserIds': allowed, 'purchaserUserId': recipient}


def require_balance_operator(ctx, row, *, buyer=None):
    # Unconfigured, untouched legacy registrations retain their old handling.
    rules, _ = policy()
    require(valid_purchaser(ctx, row.purchaser_user_id), '采购负责人已失效，请设置管理员移交未制单余额',
            code='MATERIAL_ASSIGNMENT_STALE', status=409)
    routed = bool(rules.get(str(row.item_id))) or row.purchaser_user_id != row.handler_user_id
    if routed:
        require(ctx.user_id == row.purchaser_user_id, '仅该预采购的采购负责人可办理；换人请先移交未制单余额',
                code='MATERIAL_RECIPIENT_REQUIRED', status=403)
        if buyer is not None:
            require(buyer == row.purchaser_user_id, '采购单负责人必须与所选余额的采购负责人一致',
                    code='MATERIAL_BUYER_MISMATCH', status=409)
        ctx.employee(row.purchaser_user_id, business=True)
    if rules.get(str(row.item_id)):
        require(row.purchaser_user_id in rules[str(row.item_id)], '余额采购负责人已不符合物料规则，请管理员处理移交',
                code='MATERIAL_ASSIGNMENT_STALE', status=409)


def capabilities(ctx, row):
    from .prepurchase_services import remaining
    active = row.status == 'active' and remaining(row) > 0 and row.task.status not in ('cancelled', 'returned') and row.ledger.enabled
    reason = ''
    try:
        require_balance_operator(ctx, row)
    except DomainError as error:
        reason = str(error)
    return {'canMake': active and not reason, 'canAdjust': active and not reason,
            'purchaserValid': valid_purchaser(ctx, row.purchaser_user_id),
            'canTransfer': active and (ctx.can_manage_settings or ctx.user_id == row.purchaser_user_id),
            'readOnlyReason': reason}


def resolve_line_item(line, rules):
    """Exact UUID, or code AND unit. Never resolve on a display name."""
    from ..catalogs.models import Item
    if line.item_id:
        return str(line.item_id)
    code, unit = line.item_code.strip(), line.unit.strip()
    if not rules:
        return ''
    restricted = Item.objects.filter(pk__in=rules)
    candidates = restricted.filter(code=code) if code else restricted.none()
    if candidates.exists():
        exact = list(Item.objects.filter(code=code, unit=unit).values_list('pk', flat=True)[:2])
        require(len(exact) == 1, '手填行无法确定受限物料及单位，请选择物料档案',
                code='MATERIAL_IDENTITY_REQUIRED', status=409)
        return str(exact[0])
    # Blank codes cannot identify uncoded restricted materials safely.
    require(bool(code), '存在固定物料规则时，无编码手填行请先选择物料档案',
            code='MATERIAL_IDENTITY_REQUIRED', status=409)
    return ''


def identity(line):
    return [str(line.item_id or ''), line.item_code, line.unit, line.model]


def freeze_order(ctx, order, *, previous_lines=None):
    """Freeze independently of contract_content, preserving signed contracts."""
    rules, version = policy()
    snapshot = order.material_purchasing_snapshot or {}
    frozen = {row['lineId']: row for row in snapshot.get('lines', [])}
    legacy = snapshot.get('mode') == 'legacy'
    rows = []
    for line in order.lines.order_by('line_no'):
        key, ident = str(line.pk), identity(line)
        old = frozen.get(key)
        if old and old['identity'] == ident:
            entry = old
        elif legacy and (previous_lines is None or previous_lines.get(key) == ident):
            entry = {'lineId': key, 'identity': ident, 'allowedUserIds': [], 'legacy': True}
        else:
            item_id = resolve_line_item(line, rules)
            allowed = rules.get(item_id, [])
            entry = {'lineId': key, 'identity': ident, 'itemId': item_id, 'allowedUserIds': allowed,
                     'recipientUserId': order.buyer_user_id if allowed else '', 'ruleVersion': version}
        if entry.get('allowedUserIds'):
            require(order.buyer_user_id == entry['recipientUserId'] == ctx.user_id,
                    '受限物料只能由冻结的采购负责人本人办理，采购单负责人须与接收人一致',
                    code='MATERIAL_RECIPIENT_REQUIRED', status=403)
            require(ctx.user_id in entry['allowedUserIds'], '当前人员不在该物料的允许采购名单内',
                    code='MATERIAL_PURCHASER_FORBIDDEN', status=403)
            ctx.employee(ctx.user_id, business=True)
        rows.append(entry)
    order.material_purchasing_snapshot = {'mode': 'frozen', 'lines': rows}
    order.save(update_fields=['material_purchasing_snapshot'])


def direct_buyer(item_id, fallback, ctx):
    rules, _ = policy()
    return ctx.user_id if str(item_id) in rules else fallback
