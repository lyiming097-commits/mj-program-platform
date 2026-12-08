from copy import deepcopy
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from django.db import connection
from django.test import TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from .base import ProcurementMixin
from .test_parts_planning import PartsPlanningFixtures
from ..catalogs.models import Item
from ..inventory.models import InventoryPolicy, WarehouseInventoryFact, InventoryReservation
from ..bom.models import BomRun, MaterialDisposition
from ..bom.disposition_services import disposition_source
from ..inventory.queries import policy_projection
from ..inventory.stock_models import WarehouseStockSnapshot, WarehouseStockState, WarehouseStockRefresh
from ..inventory.stock_refresh import publish, request_refresh, execute
from ..inventory.stock_query import read_stock
from ..inventory.warehouse_summary import export_stock
from ..warehouse_sync.summary_reader import read_summary
from ..warehouse_sync.live_inventory import apply_inventory_read
from ..shared.errors import DomainError


class StockSnapshotTests(PartsPlanningFixtures, ProcurementMixin, TransactionTestCase):
    def prepare(self):
        self.remote.advance()
        data = read_summary()
        publish(data)
        return data

    def test_get_preparing_and_all_read_endpoints_enforce_effective_identity(self):
        self.warehouse_mock.reset_mock()
        with CaptureQueriesContext(connection) as queries:
            result = self.api('get','inventory/warehouse-summary?page=1')
        self.assertTrue(result['preparing'])
        self.assertFalse(result['asOf'])
        self.warehouse_mock.assert_not_called()
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT','UPDATE','DELETE')) for q in queries))
        for path in ['inventory/warehouse-summary?page=1','inventory/warehouse-summary/materials/1','inventory/warehouse-summary/export']:
            self.api('get',path,user='outsider',actor='manager',status=403)
            self.api('get',path,user='',status=401)
        self.api('post','inventory/warehouse-summary/refresh',user='outsider',actor='manager',status=403)
        self.assertFalse(WarehouseStockRefresh.objects.exists())

    def test_read_is_local_no_writes_and_zero_stock_materials_survive(self):
        self.remote.warehouses=[]
        self.prepare()
        self.warehouse_mock.reset_mock()
        with CaptureQueriesContext(connection) as queries:
            data=self.api('get','inventory/warehouse-summary?page=1&pageSize=20')
        self.assertEqual(data['total'],1)
        self.assertEqual(data['results'][0]['available'],0)
        self.assertTrue(data['snapshotId'])
        self.assertEqual(data['companies'],self.remote.companies)
        self.warehouse_mock.assert_not_called()
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT','UPDATE','DELETE')) for q in queries))
        self.assertEqual(self.api('get','inventory/warehouse-summary')['items'],data['items'])

    def test_company_changes_display_only_and_dynamic_plan_deductions(self):
        self.remote.warehouses=['1','2']
        self.remote.set_stock(self.item,'8.123456',reserved='2.000001')
        self.remote.set_stock(self.item,'4',warehouse='2')
        self.prepare()
        policy=InventoryPolicy.objects.create(ledger=self.ledger,item=self.item,target_quantity=20,
            daily_consumption=2,replenishment_days=3,created_by_user_id='test')
        global_row=read_stock({'page':1,'ledgerId':str(self.ledger.pk)})['results'][0]
        company_row=read_stock({'page':1,'ledgerId':str(self.ledger.pk),'companyId':'18'})['results'][0]
        expected=policy_projection(policy)
        self.assertEqual(Decimal(str(global_row['suggested'])),Decimal(expected['suggestedQuantity']))
        self.assertEqual(company_row['suggested'],global_row['suggested'])
        self.assertEqual(company_row['warehouseExact']['available'],'4.000000')
        self.remote.warehouse_companies['2']='17'
        self.remote.advance()
        self.prepare()
        task=self.received_task()
        run=self.preview(task)
        line=BomRun.objects.get(pk=run['id']).lines.get()
        disposition=MaterialDisposition.objects.create(ledger=self.ledger,bom_run_line=line,source_key=disposition_source(line),action='reserve',quantity=3,confirmed_at=timezone.now(),created_by_user_id='test')
        fact=WarehouseInventoryFact.objects.filter(item=self.item).first()
        InventoryReservation.objects.create(ledger=self.ledger,disposition=disposition,warehouse_fact=fact,quantity=3,created_by_user_id='test')
        self.warehouse_mock.reset_mock()
        after=read_stock({'page':1,'ledgerId':str(self.ledger.pk)})['results'][0]
        self.assertEqual(after['warehouseExact']['planned'],'3.000000')
        self.assertEqual(after['warehouseExact']['available'],'7.123455')
        self.warehouse_mock.assert_not_called()

    def test_failures_partial_pages_and_lost_leases_retain_complete_snapshot(self):
        old=self.prepare()
        baseline=WarehouseStockState.objects.get().snapshot_id
        job=request_refresh()
        self.assertEqual(request_refresh().pk,job.pk)
        self.warehouse_mock.side_effect=DomainError('上游离线',status=503)
        self.assertEqual(execute(job.pk).status,'failed')
        self.assertEqual(WarehouseStockState.objects.get().snapshot_id,baseline)
        self.assertEqual(read_stock({'page':1})['refresh']['status'],'failed')
        job=request_refresh()
        job.status='running';job.lease_until=timezone.now()-timedelta(seconds=1);job.save()
        with patch('procurement_management_api.inventory.stock_refresh.read_summary',return_value=old):
            self.assertEqual(execute(job.pk).status,'completed')
        self.assertEqual(execute(job.pk).attempts,1)
        job=request_refresh();job.status='running';job.lease_token='current';job.lease_until=timezone.now()+timedelta(seconds=30);job.save()
        with self.assertRaises(DomainError):publish(old,job=job,token='expired')
        self.assertEqual(WarehouseStockSnapshot.objects.count(),2)

    def test_atomic_publication_and_newer_realtime_fact_cannot_be_overwritten(self):
        self.remote.set_stock(self.item,'8')
        old=self.prepare()
        baseline=WarehouseStockState.objects.get().snapshot_id
        self.remote.advance();self.remote.set_stock(self.item,'9')
        apply_inventory_read(read_summary())
        with self.assertRaises(DomainError):publish(old)
        self.assertEqual(WarehouseInventoryFact.objects.get().qualified_on_hand,9)
        self.assertEqual(WarehouseStockState.objects.get().snapshot_id,baseline)
        current=read_summary()
        with patch('procurement_management_api.inventory.stock_refresh.WarehouseStockRow.objects.bulk_create',side_effect=RuntimeError('中途失败')):
            with self.assertRaises(RuntimeError):publish(current)
        self.assertEqual(WarehouseStockSnapshot.objects.count(),1)
        self.assertEqual(WarehouseStockState.objects.get().snapshot_id,baseline)

    def test_filter_statistics_detail_and_export_do_not_depend_on_current_page(self):
        original=read_summary();template=original['rows'][0]
        original['rows']=[{**deepcopy(template),'materialId':str(n),'code':f'STOCK-{n:04}','positions':[],
             **{key:'0.000000' for key in ['qualifiedOnHand','reservedQuantity','pendingInspectionQuantity','availableQuantity','allocatableQuantity','businessReservedQuantity']}}
            for n in range(1,56)]
        original['rows'][-1]['status']='停用'
        Item.objects.create(code='STOCK-0055',name='停用物料',unit=self.item.unit,kind='material',default_supply='buy',created_by_user_id='test')
        publish(original)
        pages=[read_stock({'page':page,'pageSize':20}) for page in (1,2,3)]
        ids=[row['id'] for page in pages for row in page['results']]
        self.assertEqual(len(ids),55);self.assertEqual(len(set(ids)),55)
        self.assertEqual(pages[0]['statistics']['total'],55)
        self.assertIn('仓储物料已停用',pages[0]['filterCandidates']['status'])
        data=read_stock({'page':1,'filters':'{"status":["仓储物料已停用"]}'})
        self.assertEqual(data['total'],1)
        detail=self.api('get','inventory/warehouse-summary/materials/55')['item']
        self.assertEqual(detail['code'],'STOCK-0055')
        csv=''.join(export_stock({'search':'STOCK-00'}))
        self.assertEqual(len(csv.splitlines()),56)
        self.assertIn('STOCK-0055',csv)

    def test_running_inventory_metric_is_set_based_and_export_rejects_bad_snapshot(self):
        from ..purchases.models import PurchaseOrder, PurchaseOrderLine
        self.prepare()
        order=PurchaseOrder.objects.create(ledger=self.ledger,number='STOCK-RUNNING',purpose='stock',status='ordered',created_by_user_id='test')
        PurchaseOrderLine.objects.create(ledger=self.ledger,order=order,line_no=1,item=self.item,
            item_code=self.item.code,item_name=self.item.name,unit=self.item.unit,quantity=10,created_by_user_id='test')
        data=read_stock({'page':1,'ledgerId':str(self.ledger.pk),'metric':'running'})
        self.assertEqual(data['total'],1)
        self.assertEqual(data['statistics']['running'],1)
        self.assertEqual(read_stock({'page':1,'metric':'running'})['total'],1)
        order.status='cancelled';order.save()
        self.assertEqual(read_stock({'page':1,'metric':'running'})['total'],0)
        self.api('get','inventory/warehouse-summary/export?snapshotId=invalid',status=400)
        self.api('get','inventory/warehouse-summary/export?snapshotId=00000000-0000-0000-0000-000000000000',status=409)

    def test_expired_source_cursor_restarts_whole_refresh(self):
        data=self.prepare();baseline=WarehouseStockState.objects.get().snapshot_id
        job=request_refresh()
        with patch('procurement_management_api.inventory.stock_refresh.read_summary',side_effect=[
            DomainError('游标过期',code='SNAPSHOT_EXPIRED',status=409),data]) as remote:
            self.assertEqual(execute(job.pk).status,'completed')
        self.assertEqual(remote.call_count,2)
        self.assertNotEqual(WarehouseStockState.objects.get().snapshot_id,baseline)
