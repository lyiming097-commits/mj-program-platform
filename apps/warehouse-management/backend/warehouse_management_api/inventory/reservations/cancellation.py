"""Explicit demand cancellation; dispatched goods remain physical, receivable goods."""
from django.db import transaction
from uuid import UUID

from ..locking import lock_command
from ..models import InventoryBalance
from ...application.contracts import command_key, signature
from .models import StockReservationCommand, StockReservation
from .allocation import require, event
from .representations import command_data
from .settlement import release
from .replacement import current_owner


@transaction.atomic
def cancel_owners(payload, *, actor):
    from .commands import lock_documents, lock_balances, lock_companies, reservation_companies
    key = command_key(payload.get('key'))
    lock_command('stock_reservation', key)
    digest = signature({'payload': payload, 'user': actor.user_id, 'actor': actor.actor_user_id})
    previous = StockReservationCommand.objects.filter(pk=key).first()
    if previous:
        require(previous.signature == digest, '同一预留令牌已用于不同内容', 'IDEMPOTENCY_CONFLICT')
        return command_data(previous)
    try:
        ledger = UUID(str(payload.get('ledgerId')))
        company = int(payload.get('companyId'))
        require(company > 0, '必须选择具体公司', 'COMPANY_REQUIRED')
    except (ValueError, TypeError):
        require(False, '必须选择具体账套及公司', 'COMPANY_REQUIRED')
    specs = payload.get('owners')
    require(isinstance(specs, list) and 0 < len(specs) <= 200 and all(isinstance(x, dict) for x in specs), '取消依据格式错误')
    require(len({x.get('ownerKey') for x in specs}) == len(specs), '取消依据重复')
    candidates = list(StockReservation.objects.filter(ledger_id=ledger,
        owner_key__in=[spec.get('ownerKey') for spec in specs]))
    lock_companies(reservation_companies(candidates), active=False)
    rows = []
    for spec in sorted(specs, key=lambda x: str(x.get('ownerKey'))):
        lock_command('stock_reservation_owner', f"{ledger}:{spec.get('ownerKey')}")
        row = current_owner(ledger, spec.get('ownerKey'))
        require(row is not None and str(row.revision) == str(spec.get('version')), '预留依据版本已变化', 'REVISION_CONFLICT')
        # Releasing an existing hold is safe even after its administrator binding
        # is disabled. It must still prove the ORIGINAL company and scope; this
        # exception never authorizes new allocation or stock posting.
        require(row.company_id == company, '预留与所选公司不一致', 'COMPANY_MISMATCH')
        require(bool(row.command.payload.get('scopeSignature')) and
            row.command.payload['scopeSignature'] == spec.get('scopeSignature', payload.get('scopeSignature')),
            '取消须使用原预留范围签名，不能推断或跨范围释放', 'BINDING_CHANGED')
        require(row.command.status == 'confirmed' and not row.frozen_by_id, '预留依据正在处理中', 'RESERVATION_BUSY')
        rows.append(row)
    lock_documents(rows)
    balances = lock_balances(InventoryBalance.objects.filter(pk__in=[x.balance_id for row in rows for x in row.allocations.all()]))
    for row in rows:
        release(row, balances, actor, 'release')
        in_transit = row.allocations.filter(transfer_line__transfer_order__dispatched=True,
            transfer_line__transfer_order__received=False).exists()
        row.cancel_requested = True
        row.status = 'pending-disposal' if in_transit else 'cancelled'
        row.save(update_fields=['cancel_requested', 'status', 'updated_at'])
        event(row, actor, 'cancel-demand', text='在途需求取消；正常接收但不续建目标预留' if in_transit else '取消未消费需求')
    command = StockReservationCommand.objects.create(id=key, ledger_id=ledger,
        signature=digest, payload=payload, status='confirmed', result={'ownerIds': [x.pk for x in rows]},
        effective_user_id=actor.user_id, actor_user_id=actor.actor_user_id)
    return command_data(command)
