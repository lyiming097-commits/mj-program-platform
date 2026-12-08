"""Freeze execution before the sender may release any source allowance."""
from types import SimpleNamespace
from ..shared.errors import require
from ..shared.services import touch
from ..workshops.models import WorkshopTask
from ..production_bridge.cancellation import cancel
from .models import ReceivedProductionDispatch

ACTOR = SimpleNamespace(user_id='service:procurement-management')


def state(outgoing):
    return {'dispatchId': str(outgoing.pk), 'sheetId': str(outgoing.sheet_id),
            'status': outgoing.status, 'version': str(outgoing.row_version),
            'lineVersions': {str(row.pk): str(row.row_version) for row in outgoing.lines.all()},
            'batches': {str(row.batch_id): {'version': str(row.batch.row_version),
                'taskVersions': {str(r.task_id): str(r.task.row_version) for r in row.batch.executions.select_related('task')}}
                for row in outgoing.lines.select_related('batch') if row.batch_id}}


def handle(action, data):
    outgoing = ReceivedProductionDispatch.objects.select_for_update().filter(pk=data['dispatchId']).first()
    require(outgoing, '下发记录不存在', status=404)
    if action == 'sheet-status':
        return state(outgoing)
    if action == 'sheet-withdraw-prepare':
        require(outgoing.status == 'received', '来单正在撤回或已撤回', status=409)
        current = state(outgoing)
        require(data.get('expectedState') == current, '来单、工艺或执行版本已变化，请重新核对', code='VERSION_CONFLICT', status=409)
        require(isinstance(data.get('reason'), str) and bool(data['reason'].strip()), '撤回原因必填')
        for ident, batch in current['batches'].items():
            cancel('cancel-prepare', {'batchId': ident, 'expectedVersion': batch['version'],
                'taskVersions': batch['taskVersions'], 'reason': data['reason'],
                'actor': data['actor'], 'operationId': data['operationId']})
        outgoing.status = 'withdrawing'
        outgoing.withdrawal = {'operationId': data['operationId'], 'reason': data['reason']}
    elif action == 'sheet-withdraw-finalize':
        require(outgoing.status == 'withdrawing' and data.get('prepareOperationId') == outgoing.withdrawal.get('operationId'),
                '撤回申请已变化', status=409)
        require(data.get('materialProof') is True, '仓储领料事实尚未核验', status=409)
        for row in outgoing.lines.select_related('batch'):
            if row.batch_id:
                cancel('cancel-finalize', {'batchId': str(row.batch_id), 'materialProof': True,
                    'cancellationOperationId': data['prepareOperationId']})
        outgoing.lines.update(active=False)
        outgoing.status = 'withdrawn'
    touch(outgoing, ACTOR)
    from ..master_tasks.models import ProductionMasterTask
    ProductionMasterTask.objects.filter(sheet_lines__line__dispatch=outgoing).update(progress_checked_at=None)
    return state(outgoing)
