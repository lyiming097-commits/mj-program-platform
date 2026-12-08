from datetime import date, datetime, timezone as tz
from decimal import Decimal
from unittest.mock import patch
from django.db import connection
from django.test.utils import CaptureQueriesContext
from .base import ProcurementTests, PREFIX
from ..purchases.models import PurchaseOrder, PurchaseOrderLine, ArrivalFollowup, ReturnRequest, ReturnResolution
from ..warehouse.models import WarehouseFeedback

class FollowupQueryTests(ProcurementTests):
    def seed(self, count=55):
        order=PurchaseOrder.objects.create(ledger=self.ledger,number='MULTILINE',buyer_user_id='buyer',supplier_profile=self.profile,purpose='independent',required_date=date(2026,11,15),created_by_user_id='test')
        PurchaseOrderLine.objects.bulk_create([PurchaseOrderLine(ledger=self.ledger,order=order,line_no=i+1,item_name=f'材料 {i:03}',item_code=f'C-{i:03}',unit='件',quantity='10.123456',created_by_user_id='test') for i in range(count)])
        return order,list(order.lines.order_by('id'))
    def query(self,**overrides):
        return self.api('post','purchase-followup/query',dict(ledgerId=str(self.ledger.pk),status='all',**overrides))
    def test_purchase_line_paging_global_tabs_groups_and_complete_export(self):
        order,lines=self.seed()
        first=self.query(group='supplier');second=self.query(page=2,group='supplier');third=self.query(page=3,group='supplier')
        self.assertEqual([len(x['items']) for x in [first,second,third]],[20,20,15])
        self.assertEqual(len({r['id'] for x in [first,second,third] for r in x['items']}),55)
        self.assertEqual(first['tabs'],third['tabs'])
        self.assertEqual(next(t['count'] for t in first['tabs'] if t['id']=='all'),55)
        self.assertEqual(next(iter(first['groupMeta'].values()))['count'],55)
        self.assertEqual(first['items'][0]['quantity'],'10.123456')
        self.assertNotIn('contracts',first['items'][0]['server'])
        self.assertEqual(self.query(page=100)['page'],3)
        request=self.factory.post(PREFIX+'purchase-followup/export',dict(ledgerId=str(self.ledger.pk),status='all',columns=['id','supplier']),format='json')
        request.auth_user_id='buyer'
        from ..purchase_followup.views import ExportView
        response=ExportView.as_view()(request)
        content=b''.join(response.streaming_content).decode('utf-8-sig')
        self.assertEqual(len(content.splitlines()),56)
        self.assertIn('材料 054',content)
    def test_candidates_ignore_active_tab_page_and_column_filters(self):
        self.seed(55)
        data=self.api('post','purchase-followup/filter-options',dict(ledgerId=str(self.ledger.pk),status='completed',page=3,filters={'supplier':'不存在'},field='supplier'))
        self.assertEqual(data['items'],[{'value':self.profile.supplier.name,'label':self.profile.supplier.name}])
        self.assertEqual(self.query(filters={'supplier':'不存在'})['total'],0)
    def test_scope_merge_history_auth_and_sql_are_bounded(self):
        order,_=self.seed(1)
        with CaptureQueriesContext(connection) as small:
            self.query()
        PurchaseOrderLine.objects.bulk_create([PurchaseOrderLine(ledger=self.ledger,order=order,line_no=i+2,item_name='增加行',unit='件',quantity=1,created_by_user_id='test') for i in range(54)])
        with CaptureQueriesContext(connection) as many:
            data=self.query()
        self.assertEqual(data['total'],55)
        self.assertLessEqual(len(many),len(small)+1)
        self.assertLessEqual(len(many),20)
        self.api('post','purchase-followup/query',{},user='outsider',actor='manager',status=403)
        self.assertEqual(self.api('post','purchase-followup/query',dict(ledgerId=str(self.other.pk)))['total'],0)
        order.status='merged';order.save()
        self.assertEqual(self.query()['total'],0)
    def test_tabs_overlap_pending_inspection_returns_and_timezone_boundary(self):
        order,lines=self.seed(1);line=lines[0]
        fact=WarehouseFeedback.objects.create(ledger=self.ledger,order_line=line,source_app='warehouse-management',external_id='test',source_revision=1,received_quantity='8.123456',inspected_quantity='6.000001',qualified_quantity='4.000000',abnormal_quantity='2.000001',as_of=datetime(2026,11,14,23,30,tzinfo=tz.utc),source_snapshot={'inspectedQuantity':'6.000001','documents':[{'documentDate':'2026-11-15','receivedQuantity':'8.123456'}]},created_by_user_id='test')
        ArrivalFollowup.objects.create(ledger=self.ledger,order=order,order_line=line,expected_arrival_date=date(2026,11,17),created_by_user_id='test')
        with patch('procurement_management_api.purchase_followup.projection.timezone.now',return_value=datetime(2026,11,15,0,30,tzinfo=tz.utc)):
            data=self.query(timeZone='Asia/Shanghai')
            row=data['items'][0];tabs={r['id']:r['count'] for r in data['tabs']}
            self.assertEqual(row['warehouseExact']['pendingInspection'],'2.123455')
            self.assertEqual(row['warehouseExact']['remaining'],'2.000000')
            self.assertEqual(row['returnAvailable'],'2.000001')
            self.assertEqual([tabs[k] for k in ['todayExpected','todayActual','remaining','pendingInspection','inspection','delayed']],[1]*6)
            other=self.query(timeZone='America/Los_Angeles')
            self.assertEqual(next(t['count'] for t in other['tabs'] if t['id']=='todayActual'),0)
    def test_remote_task_candidates_preserve_contract_scope(self):
        task=self.received_task()
        self.assertEqual(self.api('get',f'tasks/options?ledgerId={self.ledger.pk}')['items'][0]['value'],task['id'])
        from ..tasks.models import ProcurementTask
        ProcurementTask.objects.filter(pk=task['id']).update(status='cancelled')
        self.assertEqual(self.api('get',f'tasks/options?ledgerId={self.ledger.pk}')['total'],0)
        self.api('get',f'tasks/options?ledgerId={self.ledger.pk}&mode=merge&ids={task["id"]}',status=400)
        self.api('get',f'tasks/options?ledgerId={self.ledger.pk}',user='outsider',status=403)

    def test_refunds_cancelled_returns_and_invalid_input(self):
        order, lines = self.seed(1)
        line = lines[0]
        fact = WarehouseFeedback.objects.create(ledger=self.ledger,order_line=line,source_app='warehouse-management',external_id='refund',source_revision=1,received_quantity='10.123456',inspected_quantity='10.123456',qualified_quantity='8.123455',abnormal_quantity='2.000001',status='partial',as_of=datetime(2026,11,15,tzinfo=tz.utc),created_by_user_id='test')
        returned = ReturnRequest.objects.create(ledger=self.ledger,number='RETURN-1',order=order,order_line=line,warehouse_feedback=fact,quantity='2.000001',reason='验货异常',source_snapshot={},status='processing',created_by_user_id='test')
        row=self.query()['items'][0]
        self.assertEqual(row['returnAvailable'],'0')
        self.assertEqual(len(row['openReturns']),1)
        returned.status='cancelled';returned.save()
        self.assertEqual(self.query()['items'][0]['returnAvailable'],'2.000001')
        returned.status='completed';returned.save()
        ReturnResolution.objects.create(ledger=self.ledger,return_request=returned,method='refund',closed=True,note='退款完成',created_by_user_id='test')
        data=self.query();row=data['items'][0]
        self.assertTrue(row['done']);self.assertEqual(row['openReturns'],[])
        self.assertEqual(row['unresolved'],0)
        self.assertEqual(next(t['count'] for t in data['tabs'] if t['id']=='completed'),1)
        for patch_data in [dict(pageSize=200),dict(timeZone='invalid'),dict(filters={'unexpected':'x'})]:
            self.api('post','purchase-followup/query',patch_data,status=400)
