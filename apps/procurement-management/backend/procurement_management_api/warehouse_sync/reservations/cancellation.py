"""A cancellation is durable before remote release; unknown results keep the task frozen."""
from django.db import transaction, connection
from ...access.permissions import require_task_writer
from ...shared.errors import require
from ...shared.services import check_version, touch
from ...audit.services import log
from .models import WarehouseReservationCommand, WarehouseReservationOwner
from .client import ReservationClient
from .guards import applying
from . import state


def cancel(ctx, task, data, *, client=None):
    require(not connection.in_atomic_block, '取消预留不能在数据库写锁内等待仓储', status=500)
    require(str(data['ledgerId']) == str(task.ledger_id), '必须选择任务所属的具体账套', code='LEDGER_MISMATCH', status=409)
    key = str(data['operationId'])
    with applying(key):
        require_task_writer(ctx, task)
        previous = WarehouseReservationCommand.objects.filter(pk=key).first()
        if previous:
            require(previous.operation == 'cancel-demand' and previous.task_id == task.pk,
                '操作令牌已用于其他内容', code='IDEMPOTENCY_CONFLICT', status=409)
            payload = previous.payload
        else:
            check_version(task, data['expectedVersion'])
            keys = [spec['ownerKey'] for spec in data['owners']]
            require(len(keys) == len(set(keys)), '取消依据不能重复')
            owners = {row.owner_key:row for row in WarehouseReservationOwner.objects.filter(task=task, ledger_id=task.ledger_id, owner_key__in=keys)}
            require(set(owners) == set(keys), '预留依据不属于当前任务', status=404)
            for spec in data['owners']:
                row = owners[spec['ownerKey']]
                require(str(row.remote_version) == str(spec['version']), '预留版本已变化，请刷新核对', code='REVISION_CONFLICT', status=409)
                require(str(row.facts.get('companyId')) == str(data['companyId']), '预留与所选公司不一致', code='COMPANY_MISMATCH', status=409)
            specs = [{**spec, 'scopeSignature':owners[spec['ownerKey']].facts.get('scopeSignature', '')} for spec in data['owners']]
            payload = {'key':key, 'ledgerId':str(task.ledger_id), 'companyId':str(data['companyId']),
                'scopeSignature':next(iter(owners.values())).facts.get('scopeSignature', ''), 'owners':specs, 'reason':data['reason']}
        state.begin(ctx, task, payload, 'cancel-demand', data, expected_task_version=data['expectedVersion'])
    return recover(key, client=client)


def recover(key, *, client=None):
    require(not connection.in_atomic_block, '取消恢复不能在数据库写锁内等待仓储', status=500)
    row = state.claim(key)
    if row is None:
        return state.representation(WarehouseReservationCommand.objects.get(pk=key))
    require(row.operation == 'cancel-demand', '不是取消预留命令', status=400)
    try:
        result = (client or ReservationClient()).command('cancel', row.payload, row.operator)
        require(result.get('status') == 'confirmed', '仓储尚未确认取消结果，须查询原命令', status=409)
        with applying(row.pk), transaction.atomic():
            state.locked(row)
            from ...catalogs.models import Ledger
            from ...tasks.models import ProcurementTask
            Ledger.objects.select_for_update().get(pk=row.ledger_id)
            task = ProcurementTask.objects.select_for_update().get(pk=row.task_id)
            # Persist returned facts and the completion marker in the same local transaction.
            state.save_step(row, 'confirmed', result=result)
            from types import SimpleNamespace
            operator = SimpleNamespace(user_id=row.operator['userId'], actor_user_id=row.operator['actorUserId'],
                is_proxy=row.operator.get('isProxy', row.operator['userId'] != row.operator['actorUserId']))
            touch(task, operator)
            log(operator, task, 'warehouse_reservation_cancel', {'commandId':str(row.pk), 'reason':row.operation_data['reason']})
            return state.representation(state.save_step(row, 'confirmed', local_result={'taskVersion':str(task.row_version)}, finish=True))
    except Exception as error:
        # Never infer release from a timeout, missing facts or a local failure.
        return state.representation(state.save_step(row, 'preparing', error=str(error), finish=True))
