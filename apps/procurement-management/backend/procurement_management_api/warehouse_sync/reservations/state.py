"""Short local transactions for leases and command transitions; never network."""
from datetime import timedelta
from uuid import uuid4
from django.db import transaction
from django.utils import timezone

from ...catalogs.models import Ledger
from ...tasks.models import ProcurementTask
from ...shared.errors import DomainError, require
from ...shared.serializers import wire
from ...shared.services import signature
from .models import WarehouseReservationCommand, WarehouseReservationOwner

LEASE = timedelta(seconds=120)


def snapshot(value):
    if isinstance(value, set):
        return [snapshot(entry) for entry in sorted(value, key=str)]
    if isinstance(value, dict):
        return {key: snapshot(entry) for key, entry in wire(value).items()}
    if isinstance(value, (list, tuple)):
        return [snapshot(entry) for entry in value]
    return wire(value)


def operator_for(ctx):
    user, actor = ctx.employee(ctx.user_id), ctx.employee(ctx.actor_user_id)
    return {'userId': ctx.user_id, 'name': user.get('name') or ctx.user_id,
        'actorUserId': ctx.actor_user_id, 'actorName': actor.get('name') or ctx.actor_user_id,
        'isProxy': ctx.is_proxy}


def command_error(error, row):
    """Expose the durable outcome without replacing the original business error."""
    if isinstance(error, DomainError):
        detail = error.detail if isinstance(error.detail, dict) else {'cause': error.detail}
        error.detail = {**detail, 'reservationCommandId': str(row.pk), 'reservationStatus': row.status,
            'reservationRetryAllowed': row.status in ('cancelled', 'failed') and not row.local_result}
    return error


@transaction.atomic
def begin(ctx, task, payload, operation, data, *, expected_task_version=None):
    Ledger.objects.select_for_update(no_key=True).get(pk=task.ledger_id)
    current_task = ProcurementTask.objects.select_for_update(no_key=True).get(pk=task.pk)
    digest = signature({'payload': snapshot(payload), 'operation': operation, 'data': snapshot(data), 'user': ctx.user_id, 'actor': ctx.actor_user_id})
    previous = WarehouseReservationCommand.objects.filter(pk=payload['key']).first()
    if previous:
        if previous.signature != digest:
            error = DomainError('预留操作 ID 已用于其他内容', code='IDEMPOTENCY_CONFLICT', status=409)
            # A conflicting key must never disclose another task/operator's state.
            if (previous.task_id == task.pk and previous.ledger_id == task.ledger_id
                    and previous.operation == operation
                    and previous.operator.get('userId') == ctx.user_id
                    and previous.operator.get('actorUserId') == ctx.actor_user_id):
                command_error(error, previous)
            raise error
        return previous
    if expected_task_version is not None:
        from ...shared.services import check_version
        check_version(current_task, expected_task_version)
    from ...access.permissions import require_task_writer
    require_task_writer(ctx, task)
    # Serialize the coverage guard with production issuance before a remote
    # prepare/cancel can release stock. The durable command freezes subsequent
    # task mutations while the network request is in flight.
    from decimal import Decimal
    from ...workshops.contract_coverage import preserve
    changed = {record['ownerKey']: sum((Decimal(item['quantity']) for item in record.get('items', [])), Decimal(0))
        for record in payload.get('owners', []) if record['ownerKey'].startswith('bom:')}
    owners = WarehouseReservationOwner.objects.filter(task=task, owner_key__in=changed).select_related('product')
    for product_id, split_key in sorted({(str(owner.product_id), owner.split_key) for owner in owners}):
        product = next(owner.product for owner in owners if str(owner.product_id) == product_id)
        preserve(product, split_key, held_overrides=changed)
    return WarehouseReservationCommand.objects.create(id=payload['key'], ledger_id=task.ledger_id, task=task,
        payload=snapshot(payload), operation=operation, operation_data=snapshot(data), signature=digest,
        operator=operator_for(ctx), created_by_user_id=ctx.user_id)


@transaction.atomic
def claim(key):
    row = WarehouseReservationCommand.objects.select_for_update().get(pk=key)
    if row.status in ('confirmed', 'cancelled', 'failed'):
        return None
    if row.lease_until and row.lease_until > timezone.now():
        return None
    row.lease_token, row.lease_until = uuid4(), timezone.now()+LEASE
    row.attempts += 1
    row.save()
    return row


def locked(row):
    # Shared writer order: public settings -> all ledgers -> task -> command.
    # Claim leases lock only the command and commit before business work.
    from ...settings.services import _lock_global
    _lock_global()
    ledger_ids = row.operation_data.get('ledgerIds', [str(row.ledger_id)]) if row.operation == 'historical-cutover' else [str(row.ledger_id)]
    list(Ledger.objects.select_for_update().filter(pk__in=ledger_ids).order_by('pk'))
    if row.task_id:
        ProcurementTask.objects.select_for_update().get(pk=row.task_id)
    current = WarehouseReservationCommand.objects.select_for_update().get(pk=row.pk)
    require(current.lease_token == row.lease_token, '预留恢复租约已由其他执行器接管', code='RESERVATION_LEASE_LOST', status=409)
    return current


@transaction.atomic
def save_step(row, status, *, result=None, error='', local_result=None, finish=False):
    current = locked(row)
    current.status, current.error = status, error[:2000]
    if result is not None:
        current.remote_result = wire(result)
    if local_result is not None:
        current.local_result = wire(local_result)
    if finish:
        current.lease_token, current.lease_until = None, None
        current.next_attempt_at = timezone.now()+timedelta(seconds=30) if status not in ('confirmed', 'cancelled', 'failed') else None
    current.save()
    row.status, row.remote_result, row.local_result = current.status, current.remote_result, current.local_result
    if result is not None and status in ('staged', 'confirmed'):
        remember_owners(current, result)
    return current


def remember_owners(command, result):
    from .fact_validation import validate
    facts = validate(command, result)
    allowed = {str(command.ledger_id)} | ({str(group['ledgerId']) for group in command.payload.get('groups', [])} if command.operation == 'historical-cutover' else set())
    for fact in facts:
        ledger_id = fact.get('ledgerId', str(command.ledger_id))
        require(str(ledger_id) in allowed, '仓储预留结果账套超出原命令范围', code='RESERVATION_FACT_MISMATCH', status=409)
        row, _ = WarehouseReservationOwner.objects.update_or_create(ledger_id=ledger_id, owner_key=fact['ownerKey'],
            defaults={'task_id': fact['taskId'], 'product_id': fact['productId'], 'split_key': fact.get('splitKey', ''),
                'source_signature': fact['sourceSignature'], 'remote_id': fact['id'], 'remote_version': int(fact['version']),
                'status': fact['status'], 'facts': fact, 'created_by_user_id': command.created_by_user_id})
        # update_or_create retains JSON string FK values on the returned
        # instance. Reload their model types before comparing the BOM identity.
        row.refresh_from_db()
        from ...workshops.contract_coverage import bind_pending
        bind_pending(row)
        if command.status == 'confirmed':
            from types import SimpleNamespace
            from ...workshops.coverage_records import reconcile
            operator = SimpleNamespace(user_id=command.operator.get('userId') or command.created_by_user_id,
                actor_user_id=command.operator.get('actorUserId') or command.created_by_user_id,
                is_proxy=command.operator.get('isProxy', False))
            reconcile(operator, row.product, row.split_key, reason='warehouse-command:' + str(command.pk))
        from ...inventory.models import InventoryReservation, InventoryTransferRequest
        if fact['ownerKey'].startswith('bom:'):
            source = fact['ownerKey'][4:]
            InventoryReservation.objects.filter(disposition__ledger_id=ledger_id, disposition__source_key=source, status='planned').update(warehouse_reservation=row)
            InventoryTransferRequest.objects.filter(disposition__ledger_id=ledger_id, disposition__source_key=source, status='planned').update(warehouse_reservation=row)


def representation(row):
    return {**row.local_result, 'reservationCommandId': str(row.pk), 'reservationStatus': row.status,
        'reservationError': row.error, 'warehouseReservations': row.remote_result.get('owners', [])}
