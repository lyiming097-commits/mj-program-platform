"""Isolated procurement HTTP fixture for total demand and read-only progress."""
import json, os, sys, threading
from contextlib import redirect_stdout
from django.core.management import call_command
from django.core.wsgi import get_wsgi_application
from django.db import connection
from django.test.utils import CaptureQueriesContext
from wsgiref.simple_server import make_server, WSGIRequestHandler
from .test_task_handoff import TaskSheetDispatchTests
from ..master_tasks.services import mark, refresh
from ..master_tasks.models import ProductionMasterSource
from ..production_bridge.models import ProductionBridgeDelivery
from ..production_bridge.delivery import deliver
from ..shared.serializers import wire


def main():
    assert os.environ['DB_HOST']=='127.0.0.1' and os.environ['DB_NAME'].startswith('master_')
    with redirect_stdout(sys.stderr): call_command('migrate',interactive=False,verbosity=0)
    test=TaskSheetDispatchTests();test.setUp()
    source=mark(test.product,'manager');refresh(source.pk)
    app=get_wsgi_application()
    class Quiet(WSGIRequestHandler):
        def log_message(self,*args): pass
    def measured(environ,start_response):
        with CaptureQueriesContext(connection) as queries:
            response=app(environ,start_response);chunks=list(response);response.close()
        print(json.dumps({'path':environ['PATH_INFO'],'sqlCount':len(queries)}),file=sys.stderr,flush=True)
        return chunks
    server=make_server('127.0.0.1',0,measured,handler_class=Quiet)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    def output(value): print(json.dumps(wire(value)),flush=True)
    output({'origin':'http://127.0.0.1:'+str(server.server_port),'productId':str(test.product.pk),
        'taskId':str(test.product.task_id),'ledgerId':str(test.product.ledger_id)})
    for line in sys.stdin:
        data=json.loads(line)
        if data['action']=='peer':
            assert data['url'].startswith('http://127.0.0.1:');os.environ['PRODUCTION_BRIDGE_URL']=data['url'];output({'ok':True})
        elif data['action']=='issue':
            output(test.send(test.sheet())['item'])
        elif data['action']=='deliver':
            output([deliver(row.pk) for row in ProductionBridgeDelivery.objects.exclude(status='sent').order_by('created_at')])
        elif data['action']=='refresh':
            output(refresh(source.pk))
        elif data['action']=='projection':
            row=ProductionMasterSource.objects.get(pk=source.pk)
            output({'revision':row.revision,'progressRevision':row.progress_revision,'progress':row.progress,
                'deliveries':list(ProductionBridgeDelivery.objects.values('action','status','attempts','error'))})
        elif data['action']=='payload': output(ProductionBridgeDelivery.objects.filter(action='master-tasks').latest('created_at').payload)
        else: raise AssertionError(data)
    server.shutdown()
