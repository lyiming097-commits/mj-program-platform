"""Loopback-only official user endpoint fixture; no production Auth or writes."""
import json, os, sys, threading
from contextlib import redirect_stdout
from unittest.mock import patch
from uuid import uuid4
from django.core.management import call_command
from django.core.wsgi import get_wsgi_application
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.test import TestCase
from wsgiref.simple_server import make_server,WSGIRequestHandler
from .base import ProcurementMixin
from ..task_handoff.ingress import dispatch
from ..task_handoff.models import ReceivedProductionLine
from ..workshops.models import WorkshopTask
from ..production_bridge.models import ProductionBridgeDelivery
from ..shared.serializers import wire


def main():
    assert os.environ['DB_HOST']=='127.0.0.1' and os.environ['DB_PORT']=='55447'
    assert os.environ['DB_NAME'].startswith('material_availability_')
    with redirect_stdout(sys.stderr):call_command('migrate',interactive=False,verbosity=0)
    class Fixture(ProcurementMixin,TestCase): pass
    test=Fixture();test.setUp();test.api('post','workshops/configurations',{'operationId':str(uuid4())})
    class Quiet(WSGIRequestHandler):
        def log_message(self,*args):pass
    middleware=patch('platform_auth.middleware.introspect_auth_token',return_value={
        'userId':'manager','name':'manager','canUseSystemAdmin':True,'claims':{}});middleware.start()
    app=get_wsgi_application()
    def measured(environ,start_response):
        environ['HTTP_AUTHORIZATION']='Bearer isolated'
        with CaptureQueriesContext(connection) as queries:
            response=app(environ,start_response);chunks=list(response);response.close()
        print(json.dumps({'path':environ['PATH_INFO'],'sqlCount':len(queries),
            'writes':[q['sql'] for q in queries if q['sql'].lstrip().upper().startswith(('INSERT','UPDATE','DELETE'))]}),file=sys.stderr,flush=True)
        return chunks
    server=make_server('127.0.0.1',0,measured,handler_class=Quiet)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    def output(value):print(json.dumps(wire(value)),flush=True)
    output({'origin':'http://127.0.0.1:'+str(server.server_port)})
    for text in sys.stdin:
        data=json.loads(text)
        if data['action']=='receive':
            result=dispatch(data['payload']);row=ReceivedProductionLine.objects.get()
            output({**result,'lineId':str(row.pk)})
        elif data['action']=='prepare':
            row=ReceivedProductionLine.objects.get()
            result=test.api('post',f'received-task-sheets/lines/{row.pk}/prepare',{
                'operationId':str(uuid4()),'expectedVersion':row.row_version,'steps':[{'processCode':'wood'}],
                'materials':[{'runLineId':m['runLineId'],'routePosition':0} for m in row.payload['materials']]})['item']
            row.refresh_from_db()
            output({'taskId':str(WorkshopTask.objects.get().pk),'registration':row.registration.payload})
        elif data['action']=='registered':
            ProductionBridgeDelivery.objects.filter(action='execution-register').update(status='sent'); output({'ok':True})
        elif data['action']=='peer':
            assert data['url'].startswith('http://127.0.0.1:')
            os.environ['PRODUCTION_BRIDGE_URL']=data['url']; output({'ok':True})
        else:raise AssertionError(data['action'])
    server.shutdown()
