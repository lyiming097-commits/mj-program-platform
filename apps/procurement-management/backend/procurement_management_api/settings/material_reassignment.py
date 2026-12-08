"""Signed, expiring preview and atomic reassignment of unmade balances."""
from collections import defaultdict
from copy import deepcopy

from django.core import signing
from django.db.models import F
from ..shared.errors import require
from ..shared.services import signature, touch
from ..audit.services import log
from ..purchases.prepurchase_models import PrePurchase
from ..purchases.material_policy import valid_purchaser

SALT = 'fixed-material-reassignment-v1'


def rules(data):
    return {str(row['itemId']): sorted(row['userIds'])
            for row in data.get('productRules', {}).get('materialPurchasers', [])}


def plan(ctx, before, after, *, lock=False):
    old, new = rules(before), rules(after)
    changed = sorted(key for key in old.keys() | new.keys() if old.get(key) != new.get(key))
    query = PrePurchase.objects.filter(item_id__in=changed, status='active').annotate(
        balance=F('task_quantity')+F('extra_quantity')-F('ordered_task_quantity')-F('ordered_extra_quantity')).filter(balance__gt=0)
    if lock:
        query = query.select_for_update(of=('self',))
    rows = list(query.select_related('item').order_by('pk'))
    groups = defaultdict(list)
    state = []
    for row in rows:
        allowed = new.get(str(row.item_id), [])
        current_valid = valid_purchaser(ctx, row.purchaser_user_id)
        if allowed and row.purchaser_user_id in allowed and current_valid:
            recipient, needs = row.purchaser_user_id, False
        elif len(allowed) == 1 and valid_purchaser(ctx, allowed[0]):
            recipient, needs = allowed[0], False
        elif not allowed and valid_purchaser(ctx, row.handler_user_id):
            recipient, needs = row.handler_user_id, False
        else:
            recipient, needs = '', True
        groups[str(row.item_id)].append((row, recipient, needs))
        state.append([str(row.pk), str(row.row_version), str(row.balance), row.purchaser_user_id,
                      row.handler_user_id, recipient, needs])
    digest = signature({'before': old, 'after': new, 'balances': state, 'orgRevision': ctx.org_revision,
                        'eligible': sorted(str(person.get('userId') or person.get('id')) for person in ctx.employees
                                           if valid_purchaser(ctx, str(person.get('userId') or person.get('id'))))})
    summaries = []
    for item_id, entries in groups.items():
        item = entries[0][0].item
        summaries.append({'itemId': item_id, 'code': item.code, 'name': item.name, 'model': item.model, 'unit': item.unit,
                          'recordCount': len(entries), 'remainingQuantity': str(sum(row.balance for row, _, _ in entries)),
                          'reassignCount': sum(recipient != row.purchaser_user_id for row, recipient, _ in entries),
                          'requiresReceiver': any(needs for _, _, needs in entries), 'allowedUserIds': new.get(item_id, []),
                          'deleting': item_id not in new})
    return changed, groups, digest, summaries


def preview(ctx, before, after, version):
    _, _, digest, summaries = plan(ctx, before, after)
    token = signing.dumps({'digest': digest, 'version': str(version), 'userId': ctx.user_id}, salt=SALT, compress=True)
    return {'token': token, 'expiresIn': 600, 'items': summaries,
            'recordCount': sum(row['recordCount'] for row in summaries)}


def apply(ctx, before, after, payload, version):
    changed, groups, digest, summaries = plan(ctx, before, after, lock=True)
    if not changed:
        return
    try:
        token = signing.loads(payload.get('previewToken', ''), salt=SALT, max_age=600)
    except signing.BadSignature:
        token = {}
    require(token == {'digest': digest, 'version': str(version), 'userId': ctx.user_id},
            '固定物料改派预览已过期，或规则、余额、人员发生变化，请重新预览，草稿已保留',
            code='MATERIAL_REASSIGNMENT_PREVIEW_CHANGED', status=409)
    choices = payload.get('receivers', {})
    require(set(choices) <= set(groups), '改派接收人物料不属于本次预览')
    new = rules(after)
    version = signature(sorted((key, users) for key, users in new.items()))
    for item_id, entries in groups.items():
        for row, recipient, needs in entries:
            if needs:
                recipient = choices.get(item_id, '')
                require(recipient, f'{row.item.name}须明确选择存量余额接收人')
                require(not new.get(item_id) or recipient in new[item_id], '存量接收人不在新的允许名单内')
            ctx.employee(recipient, business=True)
            previous = {'purchaserUserId': row.purchaser_user_id, 'assignment': deepcopy(row.purchasing_assignment_snapshot)}
            row.purchaser_user_id = recipient
            row.purchasing_assignment_snapshot = {'source': 'material_rule' if new.get(item_id) else 'registrant',
                'ruleVersion': version, 'allowedUserIds': new.get(item_id, []), 'purchaserUserId': recipient,
                'operatorUserId': ctx.user_id, 'reason': '固定物料规则保存改派'}
            touch(row, ctx)
            log(ctx, row, 'material_rule_reassignment', {'before': previous,
                'after': row.purchasing_assignment_snapshot, 'remainingQuantity': str(row.balance)})
