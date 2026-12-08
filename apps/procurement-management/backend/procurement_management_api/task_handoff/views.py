from rest_framework import serializers as s
from rest_framework.views import APIView
from ..access.queries import context
from ..shared.serializers import StrictSerializer
from ..shared.views import validated, item_response
from ..workshops.commands import execute
from . import services


class DispatchInput(StrictSerializer):
    operationId = s.UUIDField()
    expectedVersion = s.IntegerField(min_value=1)
    lineIds = s.ListField(child=s.UUIDField(), required=False, default=list, max_length=1000)


class Dispatch(APIView):
    def post(self, request, kind, pk):
        ctx, data = context(request), validated(DispatchInput, request)
        ctx.require_business()
        sheet = services.sheet_for(ctx, kind, pk)
        from ..access.permissions import require_task_writer
        require_task_writer(ctx,sheet.task)
        return item_response(execute(ctx, sheet.ledger_id, f'scheduling-dispatch:{kind}:{pk}', data,
            lambda: services.dispatch(ctx, kind, sheet, data)))


class State(APIView):
    def get(self, request, kind, pk):
        ctx = context(request)
        return item_response(services.projection(kind, services.sheet_for(ctx, kind, pk)))


class ControlInput(StrictSerializer):
    operationId=s.UUIDField()
    expectedVersion=s.IntegerField(min_value=1)
    dispatchId=s.UUIDField()
    reason=s.CharField(max_length=2000,required=False,default='',allow_blank=True)


class Control(APIView):
    def post(self,request,kind,pk,action):
        from ..shared.errors import require
        from .withdrawal import command
        require(action in ('retry','withdraw'),'未知下发操作',status=404)
        ctx,data=context(request),validated(ControlInput,request)
        sheet=services.sheet_for(ctx,kind,pk)
        return item_response(execute(ctx,sheet.ledger_id,'scheduling-'+action+':'+str(pk),data,
            lambda:command(ctx,kind,sheet,data,action)))


class Directory(APIView):
    def get(self,request):
        from uuid import uuid4
        from ..production_bridge.transport import call
        context(request).require_business()
        return item_response(call('sheet-directory',{'operationId':str(uuid4())}))


class RetiredLocalIssue(APIView):
    """A tombstone for cached clients; no local execution implementation remains."""
    def get(self,request,**kwargs):
        from ..shared.errors import require
        context(request).require_business()
        require(False,'生产执行已转到生产排程，请使用新版任务单下发入口；工艺与领料由生产端配置',
                code='LOCAL_PRODUCTION_ISSUE_CLOSED',status=410)

    post=get
