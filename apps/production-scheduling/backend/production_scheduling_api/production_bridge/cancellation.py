"""Two-phase cancellation freezes execution before procurement releases an allowance."""
from ..shared.errors import require
from ..shared.services import touch
from ..shared.serializers import wire
from ..workshops.models import WorkshopTask
from ..workshops.production_sheets.models import ProductionTaskSheet
from ..assembly.models import AssemblySheet
from .models import ProductionIncomingBatch
from types import SimpleNamespace


def status(data):
    batch=ProductionIncomingBatch.objects.filter(pk=data['batchId']).first()
    require(batch,'下达批次不存在',status=404)
    return {'batchId':str(batch.pk),'status':batch.status,'version':str(batch.row_version),
        'taskVersions':{str(x.task_id):str(x.task.row_version) for x in batch.executions.select_related('task')},
        'taskIds':[str(x) for x in batch.executions.values_list('task_id',flat=True)]}


def cancel(action,data):
    batch=ProductionIncomingBatch.objects.select_for_update().filter(pk=data['batchId']).first()
    require(batch,'批次不存在',status=404)
    tasks=list(WorkshopTask.objects.select_for_update().filter(integration__batch=batch).order_by('pk'))
    actor=SimpleNamespace(user_id='service:procurement-management')
    if action=='cancel-prepare':
        require(batch.status=='active','批次已在撤销或已经撤销',status=409)
        require(str(batch.row_version)==str(data.get('expectedVersion')),'批次版本已变化，请重新核对',code='VERSION_CONFLICT',status=409)
        require(data.get('taskVersions')=={str(t.pk):str(t.row_version) for t in tasks},'排程或生产版本已变化，请重新核对',code='VERSION_CONFLICT',status=409)
        require(all(not t.reports.exists() and not t.handoffs.exists() and not t.completed_quantity and not t.handed_quantity and not t.warehouse_requests.exists() for t in tasks),
            '任务已开工或存在交接、仓储记录，不能直接撤销',code='EXECUTION_LOCKED',status=409)
        require(isinstance(data.get('reason'),str) and bool(data['reason'].strip()),'撤销原因必填')
        batch.status='cancelling';batch.cancellation={'reason':data['reason'],'actor':data['actor'],'operationId':data['operationId']}
    elif action=='cancel-finalize':
        require(batch.status=='cancelling','请先冻结执行并核对仓储撤销结果',status=409)
        require(data.get('cancellationOperationId')==batch.cancellation.get('operationId'),'撤销申请已变化',status=409)
        require(data.get('materialProof') is True,'尚未确认仓储无实际领料事实',status=409)
        for task in tasks:
            require(not task.reports.exists() and not task.handoffs.exists() and not task.completed_quantity and not task.handed_quantity,'任务已开工，不能撤销',status=409)
            task.status='cancelled';touch(task,actor)
        batch.status='cancelled'
        production_ids=[t.production_sheet_execution.line.sheet_id for t in tasks if t.production_line_id]
        assembly_ids=[t.assembly_line.sheet_id for t in tasks if t.assembly_line_id]
        # Published history remains present; cancelled sheets cease to be executable list rows.
        AssemblySheet.objects.filter(pk__in=assembly_ids).update(status='cancelled')
    elif action=='cancel-abort':
        require(batch.status!='cancelled','已确认撤销不能恢复，请重新下达',status=409)
        require(batch.status=='cancelling' and data.get('cancellationOperationId')==batch.cancellation.get('operationId'),'撤销申请已变化',status=409)
        batch.status='active'
        batch.cancellation={**batch.cancellation,'resumedBy':data['actor'],'resumeReason':data['reason']}
    touch(batch,actor)
    from ..master_tasks.worker import mark_tasks
    mark_tasks([task.pk for task in tasks])
    return status(data)
