"""Prepare warehouse -> commit local business -> confirm warehouse, recoverably."""
from django.db import connection, transaction
from ...shared.errors import DomainError, require
from .client import ReservationClient
from . import state
from .guards import applying
from .models import WarehouseReservationCommand
from .rejections import prepare_rejected


def prepare_and_apply(ctx, task, payload, *, operation, data, local_apply, client=None):
    require(not connection.in_atomic_block, '预留编排必须在业务事务之外启动', code='REMOTE_TRANSACTION_FORBIDDEN', status=500)
    client = client or ReservationClient()
    original = state.begin(ctx, task, payload, operation, data)
    if original.status == 'confirmed':
        return state.representation(original)
    if original.status in ('cancelled', 'failed'):
        raise state.command_error(DomainError('此预留命令已取消，请核对原结果后重新确认',
            code='COMMAND_CANCELLED', status=409), original)
    row = state.claim(original.pk)
    if row is None:
        return state.representation(WarehouseReservationCommand.objects.get(pk=original.pk))
    if row.status in ('staged', 'confirming', 'compensating', 'blocked'):
        return _recover(row, client)
    try:
        prepared = client.command('prepare', row.payload, row.operator)
        require(prepared['status'] == 'prepared', '仓储准备结果与本地阶段不一致', code='RESERVATION_STATE_CONFLICT', status=409)
        state.save_step(row, 'prepared', result=prepared)
    except Exception as error:
        # Replaying the original key is required even for a lost prepare response.
        terminal = prepare_rejected(error)
        state.save_step(row, 'failed' if terminal else 'preparing', error=str(error), finish=True)
        raise state.command_error(error, row)
    try:
        with applying(row.pk), transaction.atomic():
            state.locked(row)
            result = local_apply(row)
            state.save_step(row, 'staged', result=prepared, local_result=result)
    except Exception as error:
        state.save_step(row, 'compensating', error=str(error))
        _recover(row, client)
        raise state.command_error(error, row)
    return _recover(row, client)


def _recover(row, client):
    try:
        if row.status in ('preparing', 'prepared'):
            # No local commit exists. Resolve the original prepare first, then
            # explicitly compensate; never infer failure from a timeout/404.
            result = client.command('prepare', row.payload, row.operator)
            state.save_step(row, 'compensating', result=result)
        if row.status == 'compensating':
            result = client.command('cancel-prepared', row.payload, row.operator)
            require(result['status'] == 'cancelled', '仓储尚未确认补偿完成', status=409)
            return state.representation(state.save_step(row, 'cancelled', result=result, finish=True))
        if row.status in ('staged', 'confirming', 'blocked'):
            result = client.command('confirm', row.payload, row.operator)
            require(result['status'] == 'confirmed', '仓储尚未确认预留完成', status=409)
            return state.representation(state.save_step(row, 'confirmed', result=result, finish=True))
    except Exception as error:
        if row.status == 'preparing' and prepare_rejected(error):
            return state.representation(state.save_step(row, 'failed', error=str(error), finish=True))
        # After local commit, never release a possibly confirmed remote hold.
        status = 'staged' if row.status in ('staged', 'confirming', 'blocked') else row.status
        return state.representation(state.save_step(row, status, error=str(error), finish=True))
    return state.representation(row)


def recover(key, *, client=None):
    require(not connection.in_atomic_block, '恢复不得等待于本地写事务中', status=500)
    row = state.claim(key)
    return _recover(row, client or ReservationClient()) if row else state.representation(WarehouseReservationCommand.objects.get(pk=key))
