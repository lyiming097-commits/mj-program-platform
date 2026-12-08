from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from .base import ProcurementTests
from ..purchases.models import ArrivalFollowup, PurchaseOrderLine, ReturnRequest, ReturnResolution
from ..warehouse.models import WarehouseFeedback
from ..prototype_seed.common import SOURCE
from ..purchase_followup.query import QueryInput, FIELDS
from ..purchase_followup.reference import read_reference
from ..purchase_followup.sql_query import read_page, filter_options
from ..workbench.list_rules import natural_key


class FollowupSQLTests(ProcurementTests):
    def setUp(self):
        super().setUp()
        if connection.vendor!='postgresql':
            self.skipTest('PostgreSQL collection parity')

    def params(self, **changes):
        serializer=QueryInput(data={**dict(ledgerId=str(self.ledger.pk),status='all'),**changes})
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data

    def seed(self):
        from .test_followup_query import FollowupQueryTests
        order,lines=FollowupQueryTests.seed(self,65)
        order.header={'source':SOURCE,'prototype':{'buyer':'采购 11','category':'分类2','taskLabel':'=任务10','actualDate':timezone.localdate().isoformat()}}
        order.save()
        today=timezone.localdate()
        for i,line in enumerate(lines[:7]):
            line.required_date=today+timedelta(days=i-4);line.save()
            WarehouseFeedback.objects.create(ledger=self.ledger,order_line=line,source_app='test',external_id=str(i),source_revision=1,
                received_quantity='10.123456' if i==0 else '8.123456',inspected_quantity='10.123456' if i==0 else '6.123456',
                qualified_quantity='10.123456' if i==0 else '4.123456',abnormal_quantity=0 if i==0 else 2,status='partial',as_of=timezone.now(),
                source_snapshot={'documents':[{'active':True,'documentDate':today.isoformat(),'receivedQuantity':'1.123456'}]},created_by_user_id='prototype-seed:v2.3')
        ArrivalFollowup.objects.create(ledger=self.ledger,order=order,order_line=lines[0],expected_arrival_date=today+timedelta(days=1),created_by_user_id='test')
        fact=WarehouseFeedback.objects.get(order_line=lines[1])
        ret=ReturnRequest.objects.create(ledger=self.ledger,order=order,order_line=lines[1],warehouse_feedback=fact,quantity='1.123456',number='RET-PARITY',reason='test',source_snapshot={},status='completed',created_by_user_id='prototype-seed:v2.3')
        ReturnResolution.objects.create(ledger=self.ledger,return_request=ret,method='refund',note='test',created_by_user_id='test')
        return order,lines

    def test_page_tabs_groups_sort_and_filter_parity(self):
        self.seed();ctx=self.ctx()
        cases=[{},dict(page=2),dict(page=99),dict(group='supplier'),dict(group='category',sort='supplier'),dict(group='taskId',sort='expectedDate'),dict(scope='mine')]
        cases += [dict(status=k) for k in ['follow','completed','delayed','todayExpected','todayActual','inspection','returns','pendingInspection']]
        cases += [dict(filters=f) for f in [{'due':{'from':'2026-01-01','to':'2027-01-01'}},{'due':['invalid','']},{'buyer':['采购 11']},{'purpose':'独立采购'},{'id':'材料 0'},{'received':'10.123456'},{'note':['']},{'supplier':'不存在'}]]
        cases += [dict(q=q) for q in ['材料 001','采购 11','待到货','true','10.123456','今日应到','=任务10']]
        baseline=read_reference(ctx,self.params())[2]
        cases += [dict(q=r['warehouseAsOf']) for r in baseline if r['warehouseAsOf']][:2]
        cases += [dict(q=q) for q in ['2.0','0.0','1.123456','4.123456']]
        cases += [dict(filters={key:term}) for key,terms in {
            'received':['已到齐','未到','来源时间'],
            'inspection':['合格入库','仓库已检验','待到货后验收','异常','退货'],
            'note':['填写跟进备注','待补充延期原因'],
        }.items() for term in terms]
        with patch('procurement_management_api.purchase_followup.sql_query.rows',wraps=__import__('procurement_management_api.purchase_followup.projection',fromlist=['rows']).rows) as projection:
            for changes in cases:
                params=self.params(**changes)
                expected=read_reference(ctx,params)[0];actual=read_page(ctx,params)
                self.assertEqual(actual,expected,changes)
            self.assertTrue(all(len(call.args[3])<=20 for call in projection.call_args_list))

    def test_visible_composite_text_matches_list_and_complete_export(self):
        self.seed()
        from .base import PREFIX
        from ..purchase_followup.views import ExportView
        for key,term in [('received','已到齐'),('received','未到'),('inspection','合格入库'),('inspection','仓库已检验'),('inspection','待到货后验收'),('note','填写跟进备注')]:
            params=dict(ledgerId=str(self.ledger.pk),status='all',filters={key:term},columns=['id',key])
            data=self.api('post','purchase-followup/query',params)
            self.assertGreater(data['total'],0,(key,term))
            request=self.factory.post(PREFIX+'purchase-followup/export',params,format='json')
            request.auth_user_id='buyer'
            response=ExportView.as_view()(request)
            content=b''.join(response.streaming_content).decode('utf-8-sig')
            self.assertEqual(len(content.splitlines())-1,data['total'],(key,term))
            self.assertTrue(all(term in line for line in content.splitlines()[1:]),(key,term))

    def test_field_specific_candidates_and_unicode_contract(self):
        order,_=self.seed()
        names=['公司2','公司10','公司02','Ａ公司','公司A','Straße','STRASSE','ı','i','Σ','ς','\t未填写\u3000']
        for i,name in enumerate(names):
            order.pk=None;order.number='SORT-'+str(i);order.header={'supplierSnapshot':{'name':name}};order.save()
            PurchaseOrderLine.objects.create(ledger=self.ledger,order=order,line_no=1,item_name='test',unit='件',quantity=1,created_by_user_id='test')
        ctx=self.ctx()
        for field in FIELDS:
            params=self.params(field=field,status='completed',filters={'supplier':'不存在'},page=9)
            candidates=read_reference(ctx,params)[2]
            expected=sorted({str(r.get(field) or '') for r in candidates},key=natural_key)
            with patch('procurement_management_api.purchase_followup.sql_query.rows',side_effect=AssertionError('候选禁止调用展示投影')):
                actual=filter_options(ctx,params)
            self.assertEqual({r['value'] for r in actual['items']},set(expected[:50]),field)
            self.assertEqual([natural_key(r['value']) for r in actual['items']],[natural_key(v) for v in expected[:50]],field)
        for q in ['STRASSE','ı','Σ','公司']:
            actual=filter_options(ctx,self.params(field='supplier',optionQuery=q))
            expected=sorted({r['supplier'] for r in candidates if q.strip().casefold() in r['supplier'].strip().casefold()},key=natural_key)
            self.assertEqual({r['value'] for r in actual['items']},set(expected))

    def test_sql_budget_is_constant_and_projection_only_page(self):
        order,_=self.seed();params=self.params();ctx=self.ctx()
        with CaptureQueriesContext(connection) as small:
            read_page(ctx,params)
        PurchaseOrderLine.objects.bulk_create([PurchaseOrderLine(ledger=self.ledger,order=order,line_no=i+100,item_name='scale',unit='件',quantity=1,created_by_user_id='test') for i in range(1000)])
        with CaptureQueriesContext(connection) as large:
            result=read_page(ctx,params)
        self.assertEqual(len(result['items']),20)
        self.assertLessEqual(len(large),len(small)+1)
        self.assertLess(len(large),22)
