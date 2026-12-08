"""Direct production issuance and asynchronous forecasts use real local facts."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4
from django.db import transaction
from django.utils import timezone
from .base import ProcurementTests
from .test_production_contract_coverage import CoverageFixtures
from ..purchases.models import ArrivalFollowup, PurchaseOrder
from ..warehouse_sync.reservations.models import WarehouseReservationOwner
from ..workshops.models import WorkshopTask
from ..workshops.feeding_models import ProductionFeedingTaskLine, ProductionFeedingPublication, ProductionIssueCoverage
from ..workshops.arrival_models import ProductionArrival, ProductionArrivalRefresh
from ..workshops.arrival_refresh import tick, claim, refresh, enqueue, read_many
from ..workshops.contract_coverage import bind_pending, budget


class AutomaticArrivalTests(CoverageFixtures, ProcurementTests):
    def setUp(self):
        super().setUp()
        self.setup_workshops()

    def issue(self,order,selection,**kwargs):
        return self.issue_via_sheet(order.pk,
            self.issue_body(order,feedingPlan=[selection],**kwargs))['item']

    def projection(self,order):
        tick(limit=50)
        return ProductionArrival.objects.get(production_line=order.lines.get())

    def test_no_stock_contract_or_binding_can_issue_without_network_or_fake_facts(self):
        order,product,material,selection=self.sales_source()
        from ..warehouse_sync.models import WarehouseSyncBinding,WarehouseObjectBinding
        WarehouseObjectBinding.objects.all().delete();WarehouseSyncBinding.objects.all().delete()
        with patch('procurement_management_api.warehouse_sync.reservations.client.ReservationClient.facts',side_effect=AssertionError('network')):
            result=self.issue(order,selection)
        self.assertTrue(result['taskIds'])
        feeding=ProductionFeedingTaskLine.objects.get()
        self.assertEqual(feeding.quantity,8)
        self.assertIsNone(feeding.plan.owner_id)
        self.assertEqual(feeding.plan.coverage_mode,'deferred')
        self.assertFalse(ProductionFeedingPublication.objects.exists())
        self.assertFalse(ProductionIssueCoverage.objects.exists())
        self.assertFalse(WarehouseReservationOwner.objects.exists())
        p=self.projection(order)
        self.assertEqual((p.state,p.arrival_date),('waiting',None))
        self.assertIn('待安排',p.reasons[0])
        self.assertEqual(budget(material)['committed'],0)

    def test_internal_source_issues_and_ordered_contract_supplies_date(self):
        order,product,material,selection=self.sales_source()
        for source in product.source_allocations.all():
            source.document.kind='internal';source.document.save(update_fields=['kind'])
        self.issue(order,selection)
        purchase,line,_=self.contract(material)
        p=self.projection(order)
        self.assertEqual(p.state,'expected')
        self.assertEqual(p.arrival_date,line.required_date)

    def test_contract_only_counts_after_confirm_order_not_approval(self):
        order,product,material,selection=self.sales_source()
        self.issue(order,selection)
        purchase,line,_=self.contract(material,status='approved')
        self.assertEqual(self.projection(order).state,'waiting')
        purchase.status='ordered';purchase.ordered_at=timezone.now();purchase.save()
        self.assertEqual(self.projection(order).state,'expected')

    def test_partial_contracts_latest_date_and_followup_delay(self):
        order,_,material,selection=self.sales_source()
        self.issue(order,selection)
        purchase,first,_=self.contract(material,'3',days=2)
        self.assertEqual(self.projection(order).state,'waiting')
        _,last,_=self.contract(material,'5',days=5)
        p=self.projection(order)
        self.assertEqual(p.arrival_date,last.required_date)
        delayed=timezone.localdate()+timedelta(days=12)
        ArrivalFollowup.objects.create(ledger=self.ledger,order=purchase,order_line=first,
            expected_arrival_date=delayed,created_by_user_id='buyer')
        self.assertEqual(self.projection(order).arrival_date,delayed)

    def test_actual_holds_replace_contract_without_changing_original_issue(self):
        order,product,material,selection=self.sales_source()
        self.issue(order,selection)
        self.contract(material)
        before=ProductionFeedingTaskLine.objects.get().issue_snapshot
        self.assertEqual(self.projection(order).state,'expected')
        from ..bom.disposition_services import disposition_source
        owner=WarehouseReservationOwner.objects.create(ledger=self.ledger,task=product.task,product=product,
            owner_key='bom:'+disposition_source(material),source_signature=material.run.source_signature,
            status='active',facts={'companyId':'1','consumedQuantity':'0','productionConsumptions':[],
                'allocations':[{'kind':'outbound','companyId':'1','itemId':str(material.item_id),'heldQuantity':'8'}]},
            created_by_user_id='test')
        p=self.projection(order)
        self.assertEqual((p.state,p.arrival_date),('ready',None))
        feeding=ProductionFeedingTaskLine.objects.get()
        self.assertEqual(feeding.plan.owner_id,owner.pk)
        self.assertEqual(feeding.issue_snapshot,before)
        self.assertTrue(ProductionFeedingPublication.objects.exists())
        self.assertEqual(sum(Decimal(a['quantity']) for r in p.basis for a in r['allocations']),8)
        self.assertFalse(any(a['kind']=='contract' for r in p.basis for a in r['allocations']))

    def test_legacy_date_input_does_not_override_automatic_date(self):
        order,_,material,selection=self.sales_source()
        self.contract(material)
        self.issue(order,selection,arrivalDates=[{'targetId':selection['targetId'],'arrivalDate':'2000-01-01'}])
        p=self.projection(order)
        self.assertGreater(p.arrival_date,timezone.localdate())
        self.assertIsNone(ProductionFeedingTaskLine.objects.get().arrival_date)

    def test_new_generation_invalidates_inflight_result_and_expired_lease_recovers(self):
        order,_,_,selection=self.sales_source()
        self.issue(order,selection)
        job=claim();self.assertIsNotNone(job)
        enqueue(job.task_id)
        self.assertFalse(refresh(job))
        self.assertFalse(ProductionArrival.objects.exists())
        job=claim();self.assertIsNotNone(job)
        ProductionArrivalRefresh.objects.filter(pk=job.pk).update(lease_until=timezone.now()-timedelta(seconds=1))
        recovered=claim();self.assertNotEqual(job.lease_token,recovered.lease_token)
        self.assertFalse(refresh(job));self.assertTrue(refresh(recovered))

    def test_event_and_refresh_roll_back_with_source_transaction(self):
        order,_,_,selection=self.sales_source()
        self.issue(order,selection)
        tick(limit=50)
        generation=ProductionArrivalRefresh.objects.get(task=order.task).generation
        with self.assertRaises(RuntimeError),transaction.atomic():
            enqueue(order.task_id)
            raise RuntimeError('failure')
        self.assertEqual(ProductionArrivalRefresh.objects.get(task=order.task).generation,generation)
        self.assertEqual(tick(limit=50),0)

    def test_completed_and_external_history_keep_projection(self):
        order,_,material,selection=self.sales_source()
        self.issue(order,selection);self.contract(material)
        before=self.projection(order)
        order.refresh_from_db();order.status='completed';order.save()
        enqueue(order.task_id);tick(limit=50)
        after=ProductionArrival.objects.get(pk=before.pk)
        self.assertEqual((after.source_signature,after.updated_at),(before.source_signature,before.updated_at))

    def test_read_only_detail_performs_no_forecast_write_or_warehouse_call(self):
        order,_,material,selection=self.sales_source()
        self.issue(order,selection);self.contract(material);p=self.projection(order)
        with patch('procurement_management_api.workshops.arrival_refresh.calculate',side_effect=AssertionError('GET calculate')):
            data=self.api('get',f'production-tasks/{order.pk}')['item']
        self.assertEqual(data['lines'][0]['arrivalVersion'],str(p.row_version))
        p.refresh_from_db();self.assertEqual(data['lines'][0]['arrivalUpdatedAt'],p.updated_at.isoformat())

    def test_reporting_still_requires_real_material_issue(self):
        order,_,_,selection=self.sales_source()
        self.issue(order,selection)
        task=WorkshopTask.objects.get()
        result=self.api('post',f'workshops/tasks/{task.pk}/reports',self.cmd(task,operationIndex=0,quantity='1',workerUserId='production'),status=409)
        self.assertEqual(result['code'],'MATERIAL_NOT_READY')

    def test_explicit_assignment_permission_and_optimistic_version_remain_required(self):
        order,_,_,selection=self.sales_source()
        self.issue_via_sheet(order.pk,self.issue_body(order),status=409)
        self.issue_via_sheet(order.pk,self.issue_body(order,feedingPlan=[selection]),user='outsider',status=404)
        self.issue_via_sheet(order.pk,self.issue_body(order,feedingPlan=[selection],expectedVersion=99),status=409)
        self.assertFalse(WorkshopTask.objects.exists())

    def test_missing_dates_stay_waiting_even_if_legacy_request_supplies_date(self):
        from ..purchases.models import PurchaseOrderLine,PurchaseContractVersion
        from ..purchases.queries import contract_content
        from ..shared.services import signature
        order,_,material,selection=self.sales_source()
        purchase,line,_=self.contract(material)
        line.required_date=None;line.save()
        purchase.required_date=None;purchase.save()
        replacement=PurchaseContractVersion.objects.create(ledger=self.ledger,order=purchase,version_no=2,
            content_signature=signature(contract_content(purchase)),header_snapshot={},lines_snapshot=[],total_amount=0,created_by_user_id='manager')
        purchase.ordered_contract=purchase.generated_contract=replacement;purchase.save()
        self.issue(order,selection,arrivalDates=[{'targetId':selection['targetId'],'arrivalDate':self.due}])
        p=self.projection(order)
        self.assertEqual((p.state,p.arrival_date),('waiting',None))
        self.assertTrue(any('日期待定' in reason for reason in p.reasons))

    def test_two_output_lines_share_one_source_without_double_allocation(self):
        from ..production.models import ProductionLine
        order,_,material,selection=self.sales_source()
        first=order.lines.get();first.quantity=5;first.save()
        second=ProductionLine.objects.create(ledger=self.ledger,order=order,line_no=2,item=self.item,
            item_code=self.item.code,item_name=self.item.name,unit=self.item.unit,quantity=5,created_by_user_id='manager')
        self.contract(material,'4')
        self.issue_via_sheet(order.pk,self.issue_body(order,
            feedingPlan=[{**selection,'targetId':str(line.pk),'totalQuantity':'4'} for line in (first,second)]))
        tick(limit=50)
        projections=list(ProductionArrival.objects.order_by('production_line_id'))
        self.assertEqual(sorted(p.state for p in projections),['expected','waiting'])
        self.assertEqual(sum(Decimal(a['quantity']) for p in projections for row in p.basis for a in row['allocations']),4)
        self.contract(material,'4',days=5);tick(limit=50)
        self.assertEqual(ProductionArrival.objects.filter(state='expected').count(),2)
        self.assertEqual(sum(Decimal(a['quantity']) for p in ProductionArrival.objects.all() for row in p.basis for a in row['allocations']),8)

    def test_forecast_reordering_keeps_effective_source_allocation(self):
        order,_,material,selection=self.sales_source()
        first,line,allocation=self.contract(material,days=5)
        self.issue(order,selection)
        self.projection(order)
        self.contract(material,days=1)
        p=self.projection(order)
        sources=[source for row in p.basis for source in row['allocations']]
        self.assertEqual({s['allocationId'] for s in sources},{str(allocation.pk)})
        self.assertEqual(p.arrival_date,line.required_date)

    def test_different_bom_path_never_borrows_allocation(self):
        order,_,material,selection=self.sales_source()
        _,_,allocation=self.contract(material)
        source=material
        source.pk=None;source.line_no=99;source.source_level_path='another-source';source.parent_line=None;source.save()
        allocation.disposition.bom_run_line=source;allocation.disposition.save()
        self.issue(order,selection)
        self.assertEqual(self.projection(order).state,'waiting')

    def test_order_revocation_returns_forecast_to_waiting(self):
        order,_,material,selection=self.sales_source()
        purchase,_,_=self.contract(material)
        self.issue(order,selection)
        self.assertEqual(self.projection(order).state,'expected')
        purchase.status='cancelled';purchase.save()
        p=self.projection(order)
        self.assertEqual((p.state,p.arrival_date),('waiting',None))

    def test_excel_and_detail_read_same_projection_and_ignore_saved_manual_date(self):
        from io import BytesIO
        from openpyxl import load_workbook
        from .test_preissue_production_sheets import PreissueProductionSheetTests
        from ..workshops.production_sheets.models import ProductionTaskSheet
        from ..documents.production_excel import production_document,render
        order,product,material,selection=self.sales_source()
        self.order,self.line=product.task,order.lines.get()
        sheet=self.api('post','workshops/production-sheets',PreissueProductionSheetTests.payload(self))['item']
        self.issue(order,selection);self.contract(material)
        p=self.projection(order)
        detail=self.api('get',f"workshops/production-sheets/{sheet['id']}")['item']['lines'][0]
        doc=production_document(ProductionTaskSheet.objects.get(pk=sheet['id']))
        self.assertEqual(detail['arrivalVersion'],doc['lines'][0]['arrivalVersion'])
        self.assertEqual(detail['arrivalDate'],p.arrival_date.isoformat())
        self.assertEqual(load_workbook(BytesIO(render(doc))).active['H8'].value.date(),p.arrival_date)

    def test_initializer_dry_run_then_resumable_apply_keeps_business_quantities(self):
        import json
        from io import StringIO
        from django.core.management import call_command
        order,_,_,selection=self.sales_source()
        self.issue(order,selection)
        before=list(ProductionFeedingTaskLine.objects.values_list('pk','quantity','issue_snapshot'))
        output=StringIO();call_command('initialize_production_arrivals',stdout=output)
        self.assertEqual(json.loads(output.getvalue())['candidateOrders'],1)
        self.assertEqual(json.loads(output.getvalue())['queuedTasks'],0)
        output=StringIO();call_command('initialize_production_arrivals',apply=True,process=True,stdout=output)
        self.assertEqual(json.loads(output.getvalue())['processedTasks'],1)
        self.assertEqual(list(ProductionFeedingTaskLine.objects.values_list('pk','quantity','issue_snapshot')),before)

    def test_wood_production_without_stock_or_contract_can_issue(self):
        order,_,_,selection=self.sales_source()
        from ..warehouse_sync.models import WarehouseSyncBinding
        WarehouseSyncBinding.objects.all().delete()
        self.issue_via_sheet(order.pk,
            self.issue_body(order,('wood',),feedingPlan=[{**selection,'workshopCode':'wood'}]))
        self.assertEqual(WorkshopTask.objects.get().workshop.code,'wood')
        self.assertEqual(self.projection(order).state,'waiting')
        self.assertFalse(ProductionFeedingPublication.objects.exists())

    def test_changed_reservation_company_stays_pending_and_cannot_publish(self):
        from ..workshops.feeding_feed import payload
        order,_,material,selection=self.sales_source(held='8')
        self.issue(order,selection)
        self.assertEqual(self.projection(order).state,'ready')
        owner=WarehouseReservationOwner.objects.get()
        owner.facts['companyId']='other-company';owner.save()
        self.contract(material)
        p=self.projection(order)
        self.assertEqual((p.state,p.arrival_date),('waiting',None))
        self.assertTrue(any('公司' in reason for reason in p.reasons))
        self.assertFalse(payload(ProductionFeedingPublication.objects.get())['active'])


from django.test import TransactionTestCase
from .base import ProcurementMixin, PREFIX


class AutomaticArrivalTransactions(CoverageFixtures, ProcurementMixin, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.setup_workshops()

    def test_concurrent_idempotent_issue_creates_one_demand_and_one_refresh(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connections
        from django.urls import resolve
        order,_,_,selection=self.sales_source()
        path,body=self.sheet_issue_command(order,self.issue_body(order,feedingPlan=[selection]));barrier=Barrier(2)
        def send(_):
            try:
                request=self.factory.post(PREFIX+path,body,format='json')
                request.auth_user_id=request.auth_actor_user_id='manager';request.auth_user_name='manager'
                request.auth_is_proxy=request.auth_can_use_system_admin=False
                barrier.wait(timeout=10)
                match=resolve(request.path)
                response=match.func(request,**match.kwargs)
                return response.status_code,response.data
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(send,range(2)))
        self.assertEqual([r[0] for r in results],[200,200])
        self.assertEqual(results[0][1],results[1][1])
        self.assertEqual(ProductionFeedingTaskLine.objects.count(),1)
        self.assertEqual(ProductionArrivalRefresh.objects.filter(task=order.task).count(),1)
        job=claim();self.assertIsNotNone(job);self.assertIsNone(claim())
        self.assertTrue(refresh(job))

    def test_mid_refresh_failure_rolls_back_projection_and_retains_retry(self):
        order,_,material,selection=self.sales_source()
        self.issue_via_sheet(order.pk,self.issue_body(order,feedingPlan=[selection]))
        self.contract(material)
        original=ProductionArrival.save;counter=[0]
        def fail_second(instance,*args,**kwargs):
            counter[0]+=1
            if counter[0]==2:raise RuntimeError('injected failure')
            return original(instance,*args,**kwargs)
        with self.assertLogs('procurement_management_api.workshops.arrival_refresh',level='ERROR'):
            with patch.object(ProductionArrival,'save',fail_second):self.assertEqual(tick(limit=10),0)
        self.assertFalse(ProductionArrival.objects.exists())
        job=ProductionArrivalRefresh.objects.get(task=order.task)
        self.assertLess(job.completed_generation,job.generation)
        self.assertIn('injected failure',job.error)
        ProductionArrivalRefresh.objects.filter(pk=job.pk).update(retry_at=None)
        self.assertEqual(tick(limit=10),1)
        self.assertEqual(ProductionArrival.objects.get().state,'expected')

    def test_incremental_migration_and_historical_initialization_preserve_issue_evidence(self):
        from io import StringIO
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor
        from django.core.management import call_command
        order,_,material,selection=self.sales_source()
        self.contract(material);self.legacy_issue(order,selection)
        feeding=ProductionFeedingTaskLine.objects.get()
        before=(feeding.quantity,feeding.arrival_date,feeding.issue_snapshot,
            list(feeding.issue_coverages.values_list('pk','quantity','snapshot')))
        executor=MigrationExecutor(connection)
        try:
            executor.migrate([('procurement_management_api','0097_production_coverage_integrity')])
            self.assertNotIn('production_arrivals',connection.introspection.table_names())
        finally:
            MigrationExecutor(connection).migrate([('procurement_management_api','0098_production_automatic_arrival')])
        call_command('initialize_production_arrivals',apply=True,process=True,stdout=StringIO())
        feeding.refresh_from_db()
        self.assertEqual((feeding.quantity,feeding.arrival_date,feeding.issue_snapshot,
            list(feeding.issue_coverages.values_list('pk','quantity','snapshot'))),before)
        self.assertEqual(ProductionArrival.objects.get().state,'expected')
