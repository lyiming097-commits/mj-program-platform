from uuid import UUID
from rest_framework.views import APIView
from ..shared.errors import require
from ..shared.views import item_response
from .transport import authorize
from .ingress import dispatch

class Internal(APIView):
    authentication_classes=[]
    permission_classes=[]
    def post(self,request,action):
        authorize(request)
        data=request.data
        require(isinstance(data,dict),'请求须为对象')
        if action == 'master-tasks':
            from ..master_tasks.ingress import dispatch as receive_master
            return item_response(receive_master(data))
        try:
            UUID(str(data['operationId']))
            if action in ('batches','source-context','release-conditions'):
                require(isinstance(data.get('payload'),dict) and data.get('externalId') and len(data['externalId'])<=200
                    and type(data.get('sourceRevision')) is int and data['sourceRevision']>0 and data.get('sourceSignature'), '来源信封不完整')
            elif action not in ('source-status','source-withdraw','task-sheets','sheet-status','sheet-withdraw-prepare','sheet-withdraw-finalize','sheet-directory'):UUID(str(data['batchId']))
        except (KeyError,ValueError,TypeError):require(False,'请求身份或操作编号无效')
        if action in ('task-sheets','sheet-status','sheet-withdraw-prepare','sheet-withdraw-finalize'):
            from ..task_handoff.ingress import dispatch as receive_sheet
            return item_response(receive_sheet(data, action))
        if action=='sheet-directory':
            from ..workshops.models import Workshop
            from ..workshops.configuration import NAMES
            from ..workspace import workspace_id
            # These are production's supported receiving types. Absence of
            # capacity configuration must not prevent receipt; execution still
            # requires the real workshop/resources through the existing gate.
            maintained = {w.code:w for w in Workshop.objects.filter(ledger_id=workspace_id())}
            return item_response({'items':[{'code':code,'name':maintained[code].name if code in maintained else name,
                'configured':code in maintained} for code,name in NAMES.items()]})
        return item_response(dispatch(action,data))
