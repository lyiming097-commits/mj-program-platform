"""Loopback-only fixture process for three independent PostgreSQL services."""
import json, os, sys, threading
from contextlib import redirect_stdout
from django.core.management import call_command
from django.core.wsgi import get_wsgi_application
from django.db import connection
from django.test.utils import CaptureQueriesContext
from wsgiref.simple_server import make_server, WSGIRequestHandler
from .test_material_availability import MaterialAvailabilityTests
from ..task_handoff.registration import register
from ..warehouse_sync.reservations.models import WarehouseReservationOwner
from ..workshops.feeding_models import ProductionFeedingTaskLine
from ..shared.serializers import wire
from ..production_bridge import material_availability


def main():
    assert os.environ['DB_HOST']=='127.0.0.1' and os.environ['DB_PORT']=='55447'
    assert os.environ['DB_NAME'].startswith('material_availability_')
    with redirect_stdout(sys.stderr): call_command('migrate',interactive=False,verbosity=0)
    test=MaterialAvailabilityTests(); test.setUp()
    raw=test.claim.dispatch.freeze.snapshot['lines'][0]
    outgoing=test.claim.dispatch.delivery.payload
    owner_key='bom:'+raw['materials'][0]['sourceKey']
    class Quiet(WSGIRequestHandler):
        def log_message(self,*args): pass
    app=get_wsgi_application()
    def measured(environ,start_response):
        with CaptureQueriesContext(connection) as queries:
            response=app(environ,start_response); chunks=list(response); response.close()
        statements=[q['sql'] for q in queries]
        print(json.dumps({'path':environ['PATH_INFO'],'sqlCount':len(statements),
            'writes':[q for q in statements if q.lstrip().upper().startswith(('INSERT','UPDATE','DELETE'))]}),file=sys.stderr,flush=True)
        return chunks
    server=make_server('127.0.0.1',0,measured,handler_class=Quiet)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    def output(value): print(json.dumps(wire(value)),flush=True)
    output({'origin':'http://127.0.0.1:'+str(server.server_port),'dispatch':outgoing,'raw':raw,
        'scope':{'ledgerId':str(test.ledger.pk),'taskId':str(test.order.pk)},'ownerKey':owner_key})
    for text in sys.stdin:
        data=json.loads(text); action=data['action']
        if action=='owner':
            remote=data['remote']
            WarehouseReservationOwner.objects.create(ledger=test.ledger,task=test.order,product=test.product,
                owner_key=owner_key,source_signature=raw['bomSignature'],remote_id=remote['id'],remote_version=remote['version'],
                status='active',facts={'companyId':remote['companyId']},created_by_user_id='fixture')
            output({'ok':True})
        elif action=='register':
            output(register(data['payload']))
        elif action=='feeding':
            line=ProductionFeedingTaskLine.objects.select_related('plan__owner','plan__bom_line','task').get()
            task=line.task; owner=line.plan.owner
            output({'id':str(task.pk),'ledgerId':str(test.ledger.pk),'companyId':owner.facts['companyId'],
                'number':'MATERIAL-INTEGRATION','orderNumber':test.order.number,'workshopId':str(task.workshop_id),'workshopName':task.workshop.name,
                'taskDate':test.due,'dueDate':test.due,'active':True,'revision':1,'feedingRevision':'1','publicationVersion':'1',
                'quantity':str(task.quantity),'qualifiedQuantity':'0','item':{'itemId':str(test.item.pk),**raw['item'],'specification':''},
                'feedingLines':[{'id':str(line.pk),'quantity':str(line.quantity),
                    'item':{'itemId':str(line.plan.bom_line.item_id),**raw['materials'][0]['item'],'specification':''},
                    'reservationBasis':{'ledgerId':str(test.ledger.pk),'companyId':owner.facts['companyId'],
                        'taskId':str(test.order.pk),'productId':str(test.product.pk),'ownerKey':owner.owner_key,
                        'sourceSignature':owner.source_signature,'splitKey':''}}]})
        elif action=='read': output(material_availability.read(test.payload))
        else: raise AssertionError(action)
    server.shutdown()
