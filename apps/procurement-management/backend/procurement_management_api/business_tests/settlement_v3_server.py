"""Disposable loopback browser fixture. Never mounted by an application route."""
import os
assert os.getenv('DB_HOST') == '127.0.0.1' and (os.getenv('DB_PORT'),os.getenv('DB_NAME')) in {('55467','settlement_v3_browser'),('55473','settlement_advance_browser')}, 'Disposable settlement browser database required'
assert os.getenv('PROCUREMENT_V3_BROWSER_TEST') == '1', 'Explicit browser fixture opt-in required'
import atexit,json,tempfile
from unittest.mock import patch
from wsgiref.simple_server import make_server,WSGIRequestHandler
os.environ.setdefault('DJANGO_SETTINGS_MODULE','mj_backend.settings')
import django
django.setup()
from django.conf import settings
from django.core.management import call_command
from django.core.wsgi import get_wsgi_application
from django.db import close_old_connections
from ..settlement.models import PurchaseExpense,PaymentRequest,SettlementAccount
from .test_settlement_v3 import SettlementV3Tests
if os.getenv('PROCUREMENT_V3_BROWSER_RESET') == '1':
    call_command('flush', interactive=False, verbosity=0)
assert not PaymentRequest.objects.exists() and not PurchaseExpense.objects.exists(), 'Browser fixture must start empty'
media=tempfile.TemporaryDirectory(prefix='procurement-v3-browser-');atexit.register(media.cleanup);settings.MEDIA_ROOT=media.name
f=SettlementV3Tests();f.setUp()
settings.ALLOWED_HOSTS=['127.0.0.1','localhost','testserver']
expense=f.expense(amount='100',number='V3-BROWSER-EXPENSE')
from ..tasks.models import TaskProduct
product = TaskProduct.objects.filter(task_id=f.received_task()['id']).first()
# Source-document modal acceptance uses real local purchase/outsource reads.
from django.utils import timezone
from ..purchases.models import PurchaseOrder, PurchaseOrderLine, PurchaseContractVersion, PurchaseAllocation
documents = {}
for kind, number, name in [('purchase', 'CGDD-BROWSER-SOURCE', '隔离采购物料'), ('outsource', 'WW-BROWSER-SOURCE', '隔离加工物料')]:
    order = PurchaseOrder.objects.create(ledger=f.ledger, number=number, kind=kind, purpose='independent', status='ordered',
        supplier_profile=f.profile, buyer_user_id='buyer', required_date=timezone.localdate(),
        header={'qualifiedAmount': '30', 'buyer': 'buyer'}, note='隔离来源单据备注', created_by_user_id='manager')
    line = PurchaseOrderLine.objects.create(ledger=f.ledger, order=order, line_no=1, item=f.item, item_code=f.item.code,
        item_name=name, model='BROWSER-SOURCE', unit=f.item.unit, quantity='3', unit_price='10', line_amount='30',
        required_date=timezone.localdate(), note='隔离物料备注', created_by_user_id='manager')
    contract = PurchaseContractVersion.objects.create(ledger=f.ledger, order=order, version_no=1, content_signature=number,
        header_snapshot={'header': {'supplierSnapshot': {'name': f.profile.supplier.name}}},
        lines_snapshot=[{'id': str(line.pk), 'itemCode': line.item_code, 'itemName': line.item_name,
            'model': line.model, 'unit': line.unit, 'quantity': '3', 'unitPrice': '10',
            'requiredDate': line.required_date.isoformat(), 'note': line.note}],
        total_amount='30', created_by_user_id='manager')
    order.ordered_contract = order.generated_contract = contract
    order.contract_number = 'HT-' + number
    order.ordered_at = timezone.now()
    order.save()
    PurchaseAllocation.objects.create(ledger=f.ledger,order=order,order_line=line,task=product.task,
        task_product=product,quantity='3',allocation_kind='task',created_by_user_id='manager')
    documents[kind] = str(order.pk)
# Additional draft sources exercise genuine paged auxiliary-expense selection.
for index in range(21):
    order=PurchaseOrder.objects.create(ledger=f.ledger,number=f'EXP-PAGED-{index:02}',kind='purchase',purpose='task',
        status='draft',supplier_profile=f.profile,buyer_user_id='buyer',required_date=timezone.localdate(),created_by_user_id='manager')
    line=PurchaseOrderLine.objects.create(ledger=f.ledger,order=order,line_no=1,item=f.item,item_code=f.item.code,
        item_name='隔离分页物料',unit=f.item.unit,quantity='1',unit_price='1',line_amount='1',required_date=timezone.localdate(),created_by_user_id='manager')
    PurchaseAllocation.objects.create(ledger=f.ledger,order=order,order_line=line,task=product.task,task_product=product,
        quantity='1',allocation_kind='task',created_by_user_id='manager')
SettlementAccount.objects.get_or_create(code='BROWSER-BANK',defaults={'ledger':f.ledger,'name':'隔离付款银行','kind':'bank','details':{'bankName':'隔离银行','bankAccount':'100001'},'created_by_user_id':'manager'})
SettlementAccount.objects.get_or_create(code='BROWSER-CASH',defaults={'ledger':f.ledger,'name':'隔离银行存款','kind':'cash','created_by_user_id':'manager'})
from .. import platform as platform_setup
from platform_auth.middleware import AuthTokenMiddleware
original=AuthTokenMiddleware.__call__
def authenticate(self,request):
    request.META['HTTP_AUTHORIZATION']='Bearer disposable-settlement-fixture'
    user=request.headers.get('X-Test-User','manager')
    with patch('platform_auth.middleware.introspect_auth_token',return_value={'userId':user,'name':user,'canUseSystemAdmin':False,'claims':{}}):
        return original(self,request)
patch.object(AuthTokenMiddleware,'__call__',authenticate).start()
app=get_wsgi_application()
class Quiet(WSGIRequestHandler):
    def log_message(self,*args):pass
server=make_server('127.0.0.1',0,app,handler_class=Quiet)
# Exercise the real persistent job runner only in this guarded disposable fixture.
import threading
from ..settlement.v3_jobs import step
from .base import organization
patch('procurement_management_api.org_client.get_auth_organization_snapshot', return_value=organization()).start()
stop = threading.Event()
def worker():
    while not stop.is_set():
        try:
            step()
        finally:
            close_old_connections()
        stop.wait(.2)
threading.Thread(target=worker, daemon=True).start()
atexit.register(stop.set)
print(json.dumps({'origin':f'http://127.0.0.1:{server.server_port}','ledger':str(f.ledger.pk),'expense':str(expense.pk),'task':str(product.task_id),'product':str(product.pk),'productCode':product.item_code,'documents':documents}),flush=True)
server.serve_forever()
