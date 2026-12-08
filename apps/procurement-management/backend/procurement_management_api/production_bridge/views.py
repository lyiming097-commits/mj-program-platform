from uuid import UUID
from rest_framework.views import APIView
from ..shared.errors import require
from ..shared.views import item_response
from ..access.queries import context
from ..access.permissions import visible_tasks, require_task_writer
from ..access.reserve_scope import product_ids
from .models import ProductionReleaseBatch
from .transport import authorize
from .warehouse_bridge import progress,refresh_materials,warehouse_command

class Internal(APIView):
    authentication_classes=[]
    permission_classes=[]
    def post(self,request,action):
        authorize(request);data=request.data
        require(isinstance(data,dict),'请求须为对象')
        if action == 'master-progress':
            from ..master_tasks.services import accept_progress
            return item_response(accept_progress(data))
        if action == 'materials/availability':
            from .material_availability import read
            return item_response(read(data))
        try:
            UUID(str(data['operationId']));UUID(str(data['batchId']))
        except (KeyError,TypeError,ValueError):require(False,'请求身份或操作编号无效')
        from ..task_handoff.registration import register
        actions={'execution-register':register,'progress':progress,'materials/read':refresh_materials,'warehouse-command':warehouse_command}
        require(action in actions,'未知生产对接操作',status=404)
        return item_response(actions[action](data))

def visible_release_batches(ctx, task):
    batches = ProductionReleaseBatch.objects.filter(intent__product__task=task)
    allowed = product_ids(ctx, task)
    return batches if allowed is None else batches.filter(intent__product_id__in=allowed)


class ReleaseHistory(APIView):
    def get(self, request, pk):
        ctx = context(request)
        task = visible_tasks(ctx).filter(pk=pk).first()
        require(task, '任务不存在或无权访问', status=404)
        batches = visible_release_batches(ctx, task).select_related('delivery', 'intent')
        return item_response({'batches': [
            {'id': str(batch.pk), 'productId': str(batch.intent.product_id),
             'version': str(batch.row_version), 'quantity': str(batch.quantity),
             'status': batch.status, 'cancellation': batch.progress_snapshot.get('cancellation'),
             'error': batch.delivery.error if batch.delivery_id else '',
             'deliveryStopped': bool(batch.delivery_id and batch.delivery.status != 'sent'
                                     and batch.delivery.action == 'batches')}
            for batch in batches.order_by('created_at', 'id')]})


class CancelRelease(APIView):
    resume=False
    def post(self,request,pk,batch_id):
        from rest_framework import serializers as s
        from ..shared.serializers import StrictSerializer
        from ..shared.views import validated
        from .cancellation import begin,resume
        class Input(StrictSerializer):
            operationId=s.UUIDField()
            expectedVersion=s.IntegerField(min_value=1)
            reason=s.CharField(max_length=2000)
        ctx=context(request);task=visible_tasks(ctx).filter(pk=pk).first()
        require(task,'任务不存在或无权访问',status=404);require_task_writer(ctx,task)
        data=validated(Input,request)
        batch=visible_release_batches(ctx,task).filter(pk=batch_id).first()
        require(batch,'批次不存在或无权访问',status=404)
        return item_response((resume if self.resume else begin)(ctx,batch,data))
