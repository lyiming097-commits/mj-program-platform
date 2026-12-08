"""Isolated HTTP fixture. No production credentials, routes or databases."""
import json, os, sys, threading
from uuid import uuid4
from unittest.mock import patch
from contextlib import redirect_stdout
from django.core.management import call_command
from django.core.wsgi import get_wsgi_application
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.test import TestCase
from wsgiref.simple_server import make_server, WSGIRequestHandler
from .base import ProcurementMixin
from ..task_handoff.models import ReceivedProductionLine
from ..production_bridge.models import ProductionBridgeDelivery
from ..master_tasks.worker import tick
from ..shared.serializers import wire


def main():
    assert os.environ['DB_HOST']=='127.0.0.1' and os.environ['DB_NAME'].startswith('master_')
    with redirect_stdout(sys.stderr): call_command('migrate', interactive=False, verbosity=0)
    class Fixture(ProcurementMixin, TestCase): pass
    test=Fixture();test.setUp();test.api('post','workshops/configurations',{'operationId':str(uuid4())})
    patch('platform_auth.middleware.introspect_auth_token',return_value={'userId':'manager','name':'manager','canUseSystemAdmin':True,'claims':{}}).start()
    app=get_wsgi_application()
    class Quiet(WSGIRequestHandler):
        def log_message(self,*args): pass
    def measured(environ,start_response):
        environ['HTTP_AUTHORIZATION']='Bearer isolated'
        with CaptureQueriesContext(connection) as queries:
            response=app(environ,start_response);chunks=list(response);response.close()
        print(json.dumps({'path':environ['PATH_INFO'],'sqlCount':len(queries)}),file=sys.stderr,flush=True)
        return chunks
    server=make_server('127.0.0.1',0,measured,handler_class=Quiet)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    def output(value): print(json.dumps(wire(value)),flush=True)
    output({'origin':'http://127.0.0.1:'+str(server.server_port)})
    for line in sys.stdin:
        data=json.loads(line)
        if data['action']=='peer':
            assert data['url'].startswith('http://127.0.0.1:');os.environ['PRODUCTION_BRIDGE_URL']=data['url'];output({'ok':True})
        elif data['action']=='prepare':
            row=ReceivedProductionLine.objects.get(active=True)
            result=test.api('post',f'received-task-sheets/lines/{row.pk}/prepare',{'operationId':str(uuid4()),'expectedVersion':row.row_version,
                'steps':[{'processCode':'wood'}],'materials':[]})['item']
            output(result)
        elif data['action']=='deliver':
            from ..production_bridge.delivery import deliver
            result=[]
            for row in ProductionBridgeDelivery.objects.exclude(status='sent').order_by('created_at'):
                result.append(deliver(row.pk))
            output(result)
        elif data['action']=='progress':
            tick();output({'ok':True})
        else: raise AssertionError(data)
    server.shutdown()
