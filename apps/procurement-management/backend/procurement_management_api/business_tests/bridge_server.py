"""Test-only integration fixture; refuses every database outside the disposable harness."""
import os,sys,json
from pathlib import Path
assert os.getenv('DB_HOST')=='127.0.0.1' and os.getenv('DB_PORT')=='55441' and os.getenv('DB_NAME','').startswith('procurement_bridge_e2e'), 'Isolated database required'
from unittest.mock import patch
from wsgiref.simple_server import make_server,WSGIRequestHandler,WSGIServer
from socketserver import ThreadingMixIn
os.environ.setdefault('DJANGO_SETTINGS_MODULE','mj_backend.settings')
import django
django.setup()
from django.core.management import call_command
from django.core.wsgi import get_wsgi_application
from django.db import connection
from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from .test_production_feeding import ProductionFeedingTests
from ..tasks.models import ProcurementTask
from ..bom.models import BomRunLine
from ..workshops.models import WorkshopTask
from ..production_bridge.models import ProductionReleaseIntent,ProductionReleaseBatch
from ..production_bridge.preparation import sync_pending_preparations
from ..production_bridge.delivery import tick
from ..production_bridge.worker import reconcile
from ..shared.serializers import wire
from ..warehouse_sync.reservations.models import WarehouseReservationOwner

class Fixture(WorkshopFixtures,ProcurementTests):pass
call_command('migrate',verbosity=0,interactive=False)
assert not ProcurementTask.objects.exists(),'Refusing to seed a nonempty database'
f=Fixture();f.setUp();f.setup_workshops();order,product=f.source()
from ..catalogs.models import Item
finished=Item.objects.create(code='BRIDGE-PRODUCT',name='桥接成品',unit='件',created_by_user_id='buyer')
product.item=finished;product.item_code=finished.code;product.item_name=finished.name;product.save()
output=order.disposition.bom_run_line;output.item_code=order.lines.get().item_code;output.save()
selection=ProductionFeedingTests.material(f,order,product,'3.000001')
owner=WarehouseReservationOwner.objects.get(pk=selection['ownerId'])
run=output.run
raw=Item.objects.create(code='BRIDGE-RAW',name='桥接原料',unit='kg',created_by_user_id='buyer')
material=BomRunLine.objects.get(pk=selection['runLineId']);material.item=raw;material.item_code=raw.code;material.item_name=raw.name;material.unit=raw.unit;material.parent_line=output;material.save()
from ..bom.disposition_services import disposition_source
from uuid import uuid4
owner.owner_key='bom:'+disposition_source(material);owner.remote_id=str(uuid4());owner.remote_version=1
owner.facts={**owner.facts,'id':owner.remote_id,'version':1,'factRevision':1,'ownerKey':owner.owner_key,'taskId':str(product.task_id),'productId':str(product.pk),'status':'active','productionConsumptions':[]}
owner.facts['allocations'][0]['itemId']=str(raw.pk);owner.save()
if not os.getenv('TASK_SHEET_HANDOFF_TEST'):
    order.lines.all().delete();disposition=order.disposition;order.delete();disposition.delete()
facts_unavailable=False
binding_company='1'
def live_facts(*a,**k):
    from ..shared.errors import DomainError
    if facts_unavailable:raise DomainError('隔离仓储事实暂不可用',status=503)
    return [WarehouseReservationOwner.objects.get(pk=owner.pk).facts]
patch('procurement_management_api.warehouse_sync.reservations.client.ReservationClient.facts',side_effect=live_facts).start()
patch('procurement_management_api.warehouse_sync.reservations.bindings.read_binding',side_effect=lambda *a,**k:{
    'companyId':binding_company,'materials':{str(x.pk):{'unit':x.unit} for x in Item.objects.all()}}).start()
from ..bom.queries import run_detail
patch('procurement_management_api.tasks.parts_planning.preview',side_effect=lambda *a,**k:run_detail(run,f.ctx('manager'),workbench=True)).start()
from .. import platform as _platform_setup
from platform_auth.middleware import AuthTokenMiddleware
original=AuthTokenMiddleware.__call__
def auth(self,request):
    request.META['HTTP_AUTHORIZATION']='Bearer isolated-fixture'
    user=request.headers.get('X-Test-User','manager')
    with patch('platform_auth.middleware.introspect_auth_token',return_value={'userId':user,'name':user,'canUseSystemAdmin':user!='outsider','claims':{}}):return original(self,request)
patch.object(AuthTokenMiddleware,'__call__',auth).start()
app=get_wsgi_application()
def application(environ,start_response):
    global facts_unavailable,binding_company
    if environ['PATH_INFO'].startswith('/__test__/'):
        data=json.loads(environ['wsgi.input'].read(int(environ.get('CONTENT_LENGTH') or 0)) or '{}')
        action=environ['PATH_INFO'].rsplit('/',1)[-1]
        if action=='activate':
            start_response('410 Gone',[('Content-Type','application/json')]);return [b'{"error":"Automatic production issue removed; use historical fixtures"}']
        elif action=='facts-unavailable':facts_unavailable=data['value']
        elif action=='tick':
            assert not connection.in_atomic_block
            sync_pending_preparations();tick();reconcile();tick()
            from ..task_handoff.withdrawal import tick as withdrawal_tick
            withdrawal_tick()
        elif action=='consume':
            owner.refresh_from_db();rows=[]
            for batch in ProductionReleaseBatch.objects.all():
                for output_line in batch.payload['lines']:
                    for m in output_line.get('materials',[]):rows.append({'taskId':m['taskId'],'feedingLineId':m['feedingLineId'],'consumedQuantity':m['quantity'] if data.get('consume',True) else '0'})
            owner.facts={**owner.facts,'factRevision':owner.facts['factRevision']+1,'productionConsumptions':rows,'consumedQuantity':str(sum(__import__('decimal').Decimal(r['consumedQuantity']) for r in rows))};owner.save()
        elif action=='warehouse-basis':
            result={'ledgerId':str(product.ledger_id),'taskId':str(product.task_id),'productId':str(product.pk),
                'ownerKey':owner.owner_key,'sourceSignature':owner.source_signature,
                'material':{'itemId':str(raw.pk),'code':raw.code,'name':raw.name,'unit':raw.unit},
                'outputs':[{'itemId':str(x.pk),'code':x.code,'name':x.name,'unit':x.unit} for x in (output.item,finished)],
                'quantity':str(material.quantity)}
            start_response('200 OK',[('Content-Type','application/json')]);return [json.dumps(wire(result)).encode()]
        elif action=='warehouse-facts':
            from ..warehouse_sync.reservations.models import WarehouseReservationCommand
            from ..warehouse_sync.reservations.state import remember_owners
            from ..warehouse_sync.reservations.worker import apply_facts
            if 'payload' in data:
                binding_company=data['payload']['companyId']
                command=WarehouseReservationCommand.objects.create(id=data['payload']['key'],ledger=product.ledger,
                    task=product.task,status='confirmed',operation='bom-confirm',signature='isolated-warehouse-protocol',
                    payload=data['payload'],operator={},created_by_user_id='buyer')
                remember_owners(command,data['facts'])
                from ..inventory.models import WarehouseInventoryFact
                from django.utils import timezone
                for fact in data.get('inventory',[]):
                    item=Item.objects.get(pk=fact['itemId'])
                    WarehouseInventoryFact.objects.update_or_create(company_external_id=fact['companyId'],
                        warehouse_external_id=fact['warehouseId'],material_external_id=fact['materialId'],defaults={
                            'item':item,'item_code':item.code,'item_name':item.name,'unit':fact['unit'],
                            'company_name':'隔离真实仓储','warehouse_name':fact['warehouseName'],
                            'qualified_on_hand':fact['qualifiedOnHand'],'reserved_quantity':fact['reservedQuantity'],
                            'business_reserved_quantity':fact['businessReservedQuantity'],'available_quantity':fact['availableQuantity'],
                            'pending_inspection_quantity':fact['pendingInspectionQuantity'],'is_current':True,
                            'content_signature':'isolated-real-warehouse','as_of':timezone.now(),'created_by_user_id':'buyer'})
            else:
                for fact in data['facts']['owners']:
                    local_owner=WarehouseReservationOwner.objects.get(ledger=product.ledger,owner_key=fact['ownerKey'])
                    apply_facts(local_owner.pk,fact)
        elif action=='warehouse-protocol':
            from django.urls import resolve
            from rest_framework.test import APIRequestFactory
            request=getattr(APIRequestFactory(),data.get('method','get'))('/api/internal/warehouse-collaboration/'+data['path'],data=data.get('body',{}),format='json')
            match=resolve(request.path)
            with patch('procurement_management_api.warehouse.collaboration_views.authorize',return_value='warehouse-management-backend'):
                response=match.func(request,**match.kwargs)
            assert response.status_code==200,response.data
            start_response('200 OK',[('Content-Type','application/json')]);return [json.dumps(wire(response.data)).encode()]
        rows=[{'id':str(b.pk),'status':b.status,'quantity':str(b.quantity),'version':str(b.row_version),'payload':b.payload,'envelope':b.delivery.payload,'progress':b.progress_snapshot} for b in ProductionReleaseBatch.objects.all()]
        result={'ledgerId':str(product.ledger_id),'orderId':str(order.pk),'productId':str(product.pk),'taskId':str(product.task_id),'runId':str(run.pk),'runLineId':str(material.pk),'outputId':str(output.pk),'batches':rows,
            'tasks':[{'id':str(t.pk),'quantity':str(t.quantity),'completed':str(t.completed_quantity),'handed':str(t.handed_quantity),'status':t.status} for t in WorkshopTask.objects.all()]}
        start_response('200 OK',[('Content-Type','application/json')]);return [json.dumps(wire(result)).encode()]
    return app(environ,start_response)
class Quiet(WSGIRequestHandler):
    def log_message(self,*args):pass
class Threaded(ThreadingMixIn,WSGIServer):daemon_threads=True
server=make_server('127.0.0.1',int(os.environ['BRIDGE_TEST_PORT']),application,handler_class=Quiet,server_class=Threaded)
print(json.dumps({'origin':'http://127.0.0.1:'+str(server.server_port)}),flush=True)
server.serve_forever()
