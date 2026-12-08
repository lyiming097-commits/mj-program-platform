"""Durable prepare/confirm/cancel. No remote calls inside warehouse transactions."""
from collections import defaultdict
from decimal import Decimal
from uuid import UUID
from django.db import transaction

from ..models import InventoryBalance
from ..locking import lock_command
from ...application.contracts import signature, command_key
from ...operations.models import OutboundOrder, TransferOrder
from .models import StockReservationCommand, StockReservation
from .allocation import connection_scope, require, validate_items, allocate, event, change_hold
from .documents import create_documents
from .representations import command_data
from .replacement import current_owner, next_revision, remaining_specs


def lock_documents(reservations):
    ids = [row.pk for row in reservations]
    list(OutboundOrder.objects.select_for_update(of=('self',)).filter(lines__stock_reservation_allocation__reservation_id__in=ids).order_by('pk'))
    list(TransferOrder.objects.select_for_update(of=('self',)).filter(lines__stock_reservation_allocation__reservation_id__in=ids).order_by('pk'))


def lock_balances(query):
    return {row.pk: row for row in query.select_for_update(of=('self',)).select_related(
        'warehouse__company', 'location', 'material', 'lot').order_by('pk')}


def lock_companies(company_ids, *, active=True):
    # Existing posting commands lock companies before documents and balances.
    # Creating a document also validates its company: never discover that lock
    # for the first time after an inventory row is already locked.
    from ...companies.scope import get_company
    for ident in sorted(set(company_ids)):
        get_company(ident, required=True, active=active, lock=True)


def reservation_companies(rows):
    return {row.company_id for row in rows} | {
        ident for row in rows for ident in row.allocations.values_list('balance__warehouse__company_id', flat=True)}


@transaction.atomic
def prepare_reservations(payload, *, actor, inventory_snapshot=None):
    key = command_key(payload.get('key'))
    lock_command('stock_reservation', key)
    digest = signature({'payload': payload, 'user': actor.user_id, 'actor': actor.actor_user_id})
    prior = StockReservationCommand.objects.filter(pk=key).first()
    if prior:
        require(prior.signature == digest, '同一预留令牌已用于不同内容', 'IDEMPOTENCY_CONFLICT')
        return command_data(prior)
    target, _ = connection_scope(payload.get('ledgerId'), payload.get('companyId'), payload.get('scopeSignature'))
    require(str(target.company_id) == str(payload.get('companyId')), '必须选择具体公司', 'COMPANY_REQUIRED')
    owners = payload.get('owners')
    require(isinstance(owners, list) and 0 < len(owners) <= 200, '每批须有1至200项预留依据')
    keys = [str(row.get('ownerKey', '')) for row in owners]
    require(all(keys) and all(len(k) <= 160 for k in keys) and len(keys) == len(set(keys)), '预留依据为空或重复')
    require(sum(len(row.get('items', [])) for row in owners) <= 2000, '预留明细超过2000行')
    previous, specs = {}, {}
    company_ids = {target.company_id}
    from ...master_data.models import Warehouse
    for owner in owners:
        specs[owner['ownerKey']] = validate_items(owner, payload, target)
        for _, _, warehouses, _ in specs[owner['ownerKey']]:
            company_ids.update(Warehouse.objects.filter(pk__in=warehouses).values_list('company_id', flat=True))
    lock_companies(company_ids)
    for owner in sorted(owners, key=lambda row: row['ownerKey']):
        lock_command('stock_reservation_owner', f"{target.ledger_id}:{owner['ownerKey']}")
        old = current_owner(target.ledger_id, owner['ownerKey'])
        require(str(old.revision if old else 0) == str(owner.get('version')), '预留依据版本已变化', 'REVISION_CONFLICT')
        require(not old or (old.command.status == 'confirmed' and not old.frozen_by_id), '预留依据正在处理中', 'RESERVATION_BUSY')
        require(bool(owner.get('sourceSignature')) and len(owner['sourceSignature']) <= 64, '缺少来源版本签名')
        try:
            UUID(str(owner.get('taskId'))); UUID(str(owner.get('productId')))
        except (ValueError, TypeError):
            require(False, '任务与产品须使用真实ID')
        specs[owner['ownerKey']] = remaining_specs(old, owner, specs[owner['ownerKey']], target.company_id)
        previous[owner['ownerKey']] = old
    olds = [row for row in previous.values() if row]
    lock_documents(olds)
    old_balance_ids = {x.balance_id for row in olds for x in row.allocations.all()}
    from django.db.models import Q
    candidates = Q(pk__in=old_balance_ids)
    for values in specs.values():
        for item, _, warehouses, _ in values:
            candidates |= Q(material_id=item['materialId'], warehouse_id__in=warehouses)
    balances = lock_balances(InventoryBalance.objects.filter(candidates))
    from .versions import validate_versions
    # Only the internal all-ledger cutover supplies a snapshot already checked
    # under the same inventory locks. Never take this from the wire payload.
    validate_versions(specs, balances, snapshot=inventory_snapshot)
    command = StockReservationCommand.objects.create(id=key, ledger_id=target.ledger_id, signature=digest,
        payload=payload, effective_user_id=actor.user_id, actor_user_id=actor.actor_user_id)
    for owner in owners:
        old = previous[owner['ownerKey']]
        reusable = defaultdict(Decimal)
        if old:
            old.frozen_by = command
            old.save(update_fields=['frozen_by'])
            for entry in old.allocations.all():
                reusable[entry.balance_id] += entry.held_quantity
        row = StockReservation.objects.create(command=command, ledger_id=target.ledger_id, company=target.company,
            purpose='production' if owner['ownerKey'].startswith('bom:') else 'direct',
            owner_key=owner['ownerKey'], task_id=owner['taskId'], product_id=owner['productId'],
            task_number=owner.get('taskNumber', ''), split_key=owner.get('splitKey', ''),
            source_signature=owner['sourceSignature'], revision=next_revision(target.ledger_id, owner['ownerKey']))
        entries = allocate(row, specs[owner['ownerKey']], balances, reusable, actor)
        create_documents(row, entries, actor)
    return command_data(command)


def confirm_reservations(key, *, ledger_id, actor):
    from .settlement import settle_command
    return settle_command(key, ledger_id=ledger_id, actor=actor, confirm=True)


def cancel_prepared_reservations(key, *, ledger_id, actor):
    from .settlement import settle_command
    return settle_command(key, ledger_id=ledger_id, actor=actor, confirm=False)


def cancel_reservations(payload, *, actor):
    from .cancellation import cancel_owners
    return cancel_owners(payload, actor=actor)
