"""Run through manage.py shell in the dedicated disposable PostgreSQL only."""
import json,time,statistics
from decimal import Decimal
from concurrent.futures import ThreadPoolExecutor
from django.conf import settings
from django.db import transaction,connection,close_old_connections
from django.utils import timezone
from procurement_management_api.catalogs.models import Ledger,Supplier,SupplierLedgerProfile,Item
from procurement_management_api.purchases.models import PurchaseOrder,PurchaseOrderLine,PurchaseContractVersion
from procurement_management_api.access.queries import AccessContext
from procurement_management_api.settlement.v3_source_reads import page
from procurement_management_api.settlement.models import PaymentRequest,PaymentRequestLine,PurchaseExpense,InputInvoice,InvoiceProductLine
from procurement_management_api.settlement.v3_reads import page as settlement_page

config=settings.DATABASES['default']
assert config['NAME']=='settlement_v3_verify' and str(config['PORT'])=='55467' and config['HOST']=='127.0.0.1','Only the dedicated disposable DB is allowed'
ledger,_=Ledger.objects.get_or_create(code='SETTLEMENT-V3-PERF',defaults={'name':'隔离性能验收','subject_id':'987654','created_by_user_id':'verify'})
supplier,_=Supplier.objects.get_or_create(code='SETTLEMENT-V3-PERF',defaults={'name':'隔离供应商','created_by_user_id':'verify'})
profile,_=SupplierLedgerProfile.objects.get_or_create(ledger=ledger,supplier=supplier,defaults={'created_by_user_id':'verify'})
item,_=Item.objects.get_or_create(code='SETTLEMENT-V3-PERF',defaults={'name':'隔离物料','unit':'个','kind':'part','default_supply':'buy','created_by_user_id':'verify'})
if not PurchaseOrder.objects.filter(ledger=ledger).exists():
    started=time.monotonic()
    with transaction.atomic():
        for batch in range(10):
            orders=[PurchaseOrder(ledger=ledger,number=f'PERF-{batch*1000+i:05}',purpose='independent',status='ordered',supplier_profile=profile,ordered_at=timezone.now(),buyer_user_id='verify',header={'arrivalStatus':'qualified'},created_by_user_id='verify') for i in range(1000)]
            PurchaseOrder.objects.bulk_create(orders,batch_size=1000)
            contracts=[PurchaseContractVersion(ledger=ledger,order=order,version_no=1,content_signature='isolated-'+str(order.pk),header_snapshot={},lines_snapshot=[],total_amount=Decimal(100),created_by_user_id='verify') for order in orders]
            PurchaseContractVersion.objects.bulk_create(contracts,batch_size=1000)
            for order,contract in zip(orders,contracts):order.ordered_contract=contract;order.generated_contract=contract
            PurchaseOrder.objects.bulk_update(orders,['ordered_contract','generated_contract'],batch_size=1000)
            PurchaseOrderLine.objects.bulk_create([PurchaseOrderLine(ledger=ledger,order=order,line_no=n+1,item=item,item_code=item.code,item_name=item.name,unit='个',quantity=1,unit_price=20,line_amount=20,created_by_user_id='verify') for order in orders for n in range(5)],batch_size=1000)
    print('Fixture seconds',time.monotonic()-started,flush=True)
if not PaymentRequest.objects.filter(ledger=ledger).exists():
    for batch in range(10):
        with transaction.atomic():
            requests=[PaymentRequest(ledger=ledger,number=f'PERF-PAY-{batch*1000+i:05}',flow_version=3,kind='non_order',status='supervisor',amount=100,requested_date=timezone.localdate(),expected_payment_date=timezone.localdate(),document_date=timezone.localdate(),requester_user_id='verify',supervisor_user_id='verify-supervisor',supplier_name=supplier.name,payee_name=supplier.name,bank_account='isolated',payment_method='银行转账',created_by_user_id='verify') for i in range(1000)]
            PaymentRequest.objects.bulk_create(requests,batch_size=1000)
            PaymentRequestLine.objects.bulk_create([PaymentRequestLine(ledger=ledger,request=request,line_no=n+1,amount=20,non_order_subject='隔离性能明细',current_account='2241',created_by_user_id='verify') for request in requests for n in range(5)],batch_size=1000)
            PurchaseExpense.objects.bulk_create([PurchaseExpense(ledger=ledger,number=f'PERF-EX-{batch*1000+i:05}',category='运输费用',issuer_name=supplier.name,payee_name=supplier.name,amount=100,registered_date=timezone.localdate(),occurred_date=timezone.localdate(),owner_user_id='verify',created_by_user_id='verify') for i in range(1000)],batch_size=1000)
            invoices=[InputInvoice(ledger=ledger,invoice_number=f'PERF-INV-{batch*1000+i:05}',issuer_name=supplier.name,invoice_type='增值税专用发票',invoice_date=timezone.localdate(),purpose='goods',total_amount=113,base_amount=100,tax_amount=13,created_by_user_id='verify') for i in range(1000)]
            InputInvoice.objects.bulk_create(invoices,batch_size=1000)
            InvoiceProductLine.objects.bulk_create([InvoiceProductLine(ledger=ledger,invoice=invoice,line_no=n+1,name='隔离票面物料',tax_rate=13,net_amount=20,tax_amount=Decimal('2.6'),total_amount=Decimal('22.6'),created_by_user_id='verify') for invoice in invoices for n in range(5)],batch_size=1000)
with connection.cursor() as cursor:
    for table in ('purchase_orders','purchase_order_lines','purchase_contract_versions','payment_requests','payment_request_lines','purchase_expenses','input_invoices','invoice_product_lines'):cursor.execute('ANALYZE '+table)
ctx=AccessContext('verify','verify',False,False,frozenset({'finance'}),[],[],1)
def request(index,kind='sources'):
    close_old_connections();started=time.monotonic()
    try:
        result=settlement_page(ctx,kind,{'ledgerId':str(ledger.pk),'page':index%10+1,'pageSize':20})
        assert result.data['total']==(20000 if kind=='sources' else 10000) and len(result.data['items'])==20,result.data
        return time.monotonic()-started
    finally:close_old_connections()
def report(values):return {'count':len(values),'p95':sorted(values)[int(len(values)*.95)-1],'max':max(values),'median':statistics.median(values)}
checks={}
for kind in ('sources','requests','expenses','invoices'):
    serial=[request(i,kind) for i in range(20)]
    with ThreadPoolExecutor(max_workers=5) as pool:concurrent=list(pool.map(lambda i:request(i,kind),range(20)))
    checks[kind]={'serial':report(serial),'concurrency5':report(concurrent),'pass':max(serial+concurrent)<=5 and max(report(serial)['p95'],report(concurrent)['p95'])<=2}
    print(kind,json.dumps(checks[kind]),flush=True)
result={'purchaseSources':10000,'expenseSources':10000,'purchaseLines':50000,'paymentLines':50000,'invoiceLines':50000,'checks':checks,'pass':all(x['pass'] for x in checks.values())}
print(json.dumps(result,ensure_ascii=False,indent=2),flush=True)
from pathlib import Path
Path('apps/procurement-management/docs/settlement-v3-performance.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
assert result['pass'],result
