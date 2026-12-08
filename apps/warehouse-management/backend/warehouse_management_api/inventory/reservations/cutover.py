"""All historical ledgers prepare and settle in one warehouse transaction."""
from django.db import transaction
from django.db.models import Q
from ...application.contracts import command_key, signature
from ..locking import lock_command
from .allocation import require, connection_scope, validate_items
from .commands import prepare_reservations, lock_companies, reservation_companies, lock_balances
from ..models import InventoryBalance
from .versions import inventory_versions, validate_versions
from .settlement import settle_command
from .representations import command_data
from .models import StockReservationCommand, StockReservation


@transaction.atomic
def prepare_group(payload, *, actor):
    key = command_key(payload.get('key'))
    lock_command('stock_reservation', key)
    digest = signature({'payload': payload, 'user': actor.user_id, 'actor': actor.actor_user_id})
    previous = StockReservationCommand.objects.filter(pk=key).first()
    if previous:
        require(previous.signature == digest, '同一历史切换令牌已用于不同内容', 'IDEMPOTENCY_CONFLICT')
        return command_data(previous)
    target, _ = connection_scope(payload.get('ledgerId'), payload.get('companyId'), payload.get('scopeSignature'))
    groups = payload.get('groups')
    require(isinstance(groups, list) and len(groups) <= 100 and all(isinstance(group, dict) for group in groups), '历史切换分组格式错误')
    require(all(isinstance(group.get('owners'), list) and 0 < len(group['owners']) <= 200
        and all(isinstance(owner, dict) and isinstance(owner.get('items'), list) for owner in group['owners'])
        for group in groups), '历史预留依据格式错误')
    keys = [str(command_key(group.get('key'))) for group in groups]
    require(len(keys) == len(set(keys)) and str(key) not in keys, '历史切换分组令牌重复')
    require(sum(len(owner.get('items', [])) for group in groups for owner in group.get('owners', [])) <= 2000, '历史切换超过2000行，整批停止')
    identities = [(str(group.get('ledgerId')), owner.get('ownerKey')) for group in groups for owner in group.get('owners', [])]
    require(len(identities) == len(set(identities)), '历史依据跨分组重复')
    for child_key in sorted(keys):
        lock_command('stock_reservation', child_key)
    company_ids = {target.company_id}
    specs = {}
    candidates = Q(pk__in=[])
    for group in groups:
        binding, _ = connection_scope(group.get('ledgerId'), group.get('companyId'), group.get('scopeSignature'))
        company_ids.add(binding.company_id)
        for owner in group.get('owners', []):
            values = validate_items(owner, group, binding)
            specs[(str(group['ledgerId']), owner.get('ownerKey'))] = values
            for item, _, warehouses, _ in values:
                candidates |= Q(material_id=item['materialId'], warehouse_id__in=warehouses)
            for item in owner.get('items', []):
                source, _ = connection_scope(item.get('sourceLedgerId', group['ledgerId']), expected=item.get('sourceScopeSignature', group['scopeSignature']))
                company_ids.add(source.company_id)
    lock_companies(company_ids)
    for ledger, owner_key in sorted(identities):
        lock_command('stock_reservation_owner', f'{ledger}:{owner_key}')
        require(not StockReservation.objects.filter(ledger_id=ledger, owner_key=owner_key).exists(),
            '历史依据已有预留，请先核对，不允许覆盖现有预留', 'HISTORY_CONFLICT')
    balances = lock_balances(InventoryBalance.objects.filter(candidates))
    validate_versions(specs, balances)
    snapshot = inventory_versions(balances)
    # No child command or hold survives if any ledger has a conflict.
    for group in sorted(groups, key=lambda row: (str(row['ledgerId']), str(row['key']))):
        require(not StockReservationCommand.objects.filter(pk=group['key']).exists(), '历史子命令已独立使用，须核对原切换', 'IDEMPOTENCY_CONFLICT')
        prepare_reservations(group, actor=actor, inventory_snapshot=snapshot)
    parent = StockReservationCommand.objects.create(id=key, ledger_id=target.ledger_id,
        signature=digest, payload=payload, status='prepared', result={'groupKeys': keys},
        effective_user_id=actor.user_id, actor_user_id=actor.actor_user_id)
    return command_data(parent)


@transaction.atomic
def settle_group(key, *, ledger_id, actor, confirm):
    key = command_key(key)
    lock_command('stock_reservation', key)
    parent = StockReservationCommand.objects.filter(pk=key, ledger_id=ledger_id).first()
    require(parent is not None and 'groupKeys' in parent.result, '历史切换命令不存在', 'NOT_FOUND')
    desired = 'confirmed' if confirm else 'cancelled'
    if parent.status == desired:
        return command_data(parent)
    require(parent.status == 'prepared', '历史切换已经完成，不能反向覆盖', 'COMMAND_STATE_CONFLICT')
    if confirm:
        connection_scope(parent.ledger_id, parent.payload['companyId'], parent.payload['scopeSignature'])
    children = list(StockReservationCommand.objects.filter(pk__in=parent.result['groupKeys']).order_by('ledger_id', 'pk'))
    require(len(children) == len(parent.result['groupKeys']), '历史子命令缺失，禁止部分切换')
    rows = list(StockReservation.objects.filter(command__in=children))
    lock_companies(reservation_companies(rows), active=confirm)
    for child in children:
        settle_command(child.pk, ledger_id=child.ledger_id, actor=actor, confirm=confirm)
    parent.status = desired
    parent.save(update_fields=['status', 'updated_at'])
    return command_data(parent)
