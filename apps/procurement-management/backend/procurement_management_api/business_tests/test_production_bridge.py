"""Conservation of release quantities and immutable warehouse execution identities."""
from copy import deepcopy
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4
from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from ..bom.models import BomRunLine
from ..catalogs.models import Item
from ..production_bridge import planner
from ..production_bridge.models import ProductionReleaseIntent, ProductionReleaseBatch, ProductionBridgeDelivery
from ..shared.services import signature
from ..shared.errors import DomainError
from ..workshops.models import WorkshopTask

class ProductionBridgeTests(WorkshopFixtures, ProcurementTests):
    def setUp(self):
        super().setUp();self.setup_bridge()

    def setup_bridge(self):
        self.setup_workshops()
        order,self.product=self.source();self.order=order
        self.run=order.disposition.bom_run_line.run
        self.output=order.disposition.bom_run_line
        self.output.item_code=self.item.code;self.output.save()
        self.raw=Item.objects.create(code='RAW',name='原料',unit='kg',created_by_user_id='buyer')
        self.material=BomRunLine.objects.create(ledger=self.ledger,run=self.run,line_no=2,parent_line=self.output,
            item=self.raw,item_code='RAW',item_name='原料',unit='kg',quantity='3.000001',source_type='buy',suggested_action='purchase',created_by_user_id='buyer')
        self.steps=[{'processCode':'wood','workshopCode':'wood','name':'木作','routePosition':0,'unitHours':None,'hoursSource':'missing'}]
        self.routes=[{'sourceLineId':str(self.output.pk),'routeVersion':'1','canIssue':True,'steps':self.steps,
            'feeding':[{'runLineId':str(self.material.pk),'name':'原料','routePosition':0}]},
            {'sourceLineId':'assembly:'+str(self.product.pk)+':','routeVersion':None,'canIssue':False,'steps':[],'feeding':[]}]
        self.config={'confirmed':True,'headers':{'wood':{'leaderUserId':'production','leaderName':'production'}},
            'feeding':[{'sourceLineId':str(self.output.pk),'runLineId':str(self.material.pk),'routePosition':0}],
            'routes':[{'sourceLineId':str(self.output.pk),'routeVersion':'1','stepsSignature':signature(self.steps)}]}
        self.intent=ProductionReleaseIntent.objects.create(ledger=self.ledger,product=self.product,run=self.run,
            config=self.config,status='active',created_by_user_id='buyer')

    def historical_batch(self):
        from .production_bridge_fixtures import historical_batch
        return historical_batch(self.intent,self.order.lines.get(),self.material,self.steps)

    def test_proxy_is_read_only_and_progress_replay(self):
        self.historical_batch()
        batch=self.intent.batches.get();task=WorkshopTask.objects.get(external_batch_id=batch.pk)
        self.api('post',f'workshops/tasks/{task.pk}/reports',self.cmd(task,operationIndex=0,quantity='1',workerUserId='production'),status=410)
        from ..production_bridge.warehouse_bridge import progress
        data={'operationId':str(uuid4()),'batchId':str(batch.pk),'taskId':str(task.pk),'revision':1,'quantity':'10',
            'completedQuantity':'4.000001','handedQuantity':'0','operationTotals':['4.000001'],'cycle':1,'status':'running','plan':{},'actor':{'userId':'production'}}
        first=progress(data);self.assertEqual(progress(data),first)
        task.refresh_from_db();self.assertEqual(task.completed_quantity,Decimal('4.000001'))
        altered={**data,'completedQuantity':'5'}
        with self.assertRaises(DomainError):progress(altered)

    def test_formal_feeding_protocol_preserves_output_and_material_identities(self):
        from ..production_bridge.warehouse_bridge import sync_feeding
        from ..warehouse_sync.reservations.models import WarehouseReservationOwner
        from ..bom.disposition_services import disposition_source
        from ..workshops.feeding_models import ProductionFeedingPublication, ProductionFeedingTaskLine
        from ..workshops.feeding_feed import payload
        WarehouseReservationOwner.objects.create(ledger=self.ledger,product=self.product,task=self.product.task,
            owner_key='bom:'+disposition_source(self.material),source_signature=self.run.source_signature,
            status='active',facts={'companyId':'isolated'},created_by_user_id='buyer')
        self.historical_batch()
        batch=self.intent.batches.get();task=batch.executions.get().task
        sync_feeding(batch);sync_feeding(batch)
        result=payload(ProductionFeedingPublication.objects.get(task=task))
        self.assertEqual(result['item'],{'itemId':str(task.production_line.item_id),'code':task.item_code,
            'name':task.item_name,'unit':task.unit,'specification':task.production_line.model})
        self.assertEqual(result['feedingLines'][0]['item'],{'itemId':str(self.raw.pk),'code':'RAW',
            'name':'原料','unit':'kg','specification':self.material.model})
        self.assertEqual(result['feedingLines'][0]['id'],batch.payload['lines'][0]['materials'][0]['feedingLineId'])
        self.assertTrue(result['active'])
        self.assertEqual(ProductionFeedingTaskLine.objects.filter(task=task).count(),1)

    def test_only_formally_ordered_allocations_with_eta_cover_future_work(self):
        from ..purchases.models import PurchaseAllocation,ArrivalFollowup
        from ..bom.models import MaterialDisposition
        from ..bom.disposition_services import disposition_source
        doc=self.ordered()
        from ..purchases.models import PurchaseOrder,PurchaseOrderLine
        order=PurchaseOrder.objects.get(pk=doc['id']);purchase=order.lines.get()
        disposition=MaterialDisposition.objects.create(ledger=self.ledger,bom_run_line=self.material,source_key=disposition_source(self.material),action='purchase',quantity='3.000001',created_by_user_id='buyer')
        allocation=PurchaseAllocation.objects.create(ledger=self.ledger,order=order,order_line=purchase,task=self.product.task,
            task_product=self.product,disposition=disposition,quantity='3.000001',created_by_user_id='buyer')
        with patch.object(planner,'held_capacity',return_value=Decimal(0)):
            lots=planner.coverage(self.intent,self.material)
            self.assertEqual(sum(x['quantity'] for x in lots),Decimal('3.000001'))
            from django.utils import timezone
            ArrivalFollowup.objects.create(ledger=self.ledger,order=order,order_line=purchase,expected_arrival_date='2030-01-10',created_by_user_id='buyer')
            self.assertEqual(planner.coverage(self.intent,self.material)[-1]['date'],'2030-01-10')
            purchase.followups.all().delete()
            order.status='draft';order.save();self.assertEqual(sum(x['quantity'] for x in planner.coverage(self.intent,self.material)),0)
            order.status='ordered';order.required_date=None;order.save();purchase.required_date=None;purchase.save()
            self.assertEqual(sum(x['quantity'] for x in planner.coverage(self.intent,self.material)),0)

    def test_pending_batches_are_not_sent_but_progress_retry_keeps_stable_operation(self):
        from ..production_bridge.delivery import deliver,tick
        batch=self.historical_batch()
        batch.delivery.status='pending';batch.delivery.save()
        with patch('procurement_management_api.production_bridge.delivery.call') as sender:
            self.assertIsNone(deliver(batch.delivery_id,sender));tick();sender.assert_not_called()
        batch.delivery.refresh_from_db();self.assertEqual(batch.delivery.attempts,0)
        row=ProductionBridgeDelivery.objects.create(action='progress',payload={'operationId':str(uuid4())},created_by_user_id='buyer')
        calls=[]
        def send(action,data):
            calls.append(deepcopy(data))
            if len(calls)==1:raise TimeoutError('receipt lost')
            return {'ok':True}
        self.assertIsNone(deliver(row.pk,send))
        self.assertEqual(deliver(row.pk,send),{'ok':True})
        self.assertEqual(calls[0],calls[1])

    def test_service_caller_is_checked_online_each_request(self):
        from ..production_bridge.transport import authorize
        from rest_framework.test import APIRequestFactory
        req=APIRequestFactory().post('/',HTTP_X_INTERNAL_SERVICE='production-scheduling-backend',HTTP_X_INTERNAL_AUTH_SECRET='isolated')
        with patch('procurement_management_api.production_bridge.transport.exchange',return_value={'ok':True,'serviceName':'production-scheduling-backend','appId':'production-scheduling'}) as auth:
            authorize(req);authorize(req);self.assertEqual(auth.call_count,2)
        bad=APIRequestFactory().post('/',HTTP_X_INTERNAL_SERVICE='other-backend',HTTP_X_INTERNAL_AUTH_SECRET='isolated')
        with self.assertRaises(DomainError):authorize(bad)

    def test_rejected_cancel_retains_quota_and_can_be_reconfirmed(self):
        from ..production_bridge.cancellation import begin,advance
        from ..production_bridge.delivery import deliver
        self.historical_batch()
        batch=self.intent.batches.get();batch.status='accepted';batch.save()
        task=batch.executions.get().task
        facts={'batchId':str(batch.pk),'revision':1,'facts':{str(task.pk):{'materials':[],'hasActualConsumption':False}}}
        with patch('procurement_management_api.production_bridge.cancellation.call',return_value={'version':'1','taskVersions':{str(task.pk):'1'}}),patch('procurement_management_api.production_bridge.cancellation.refresh_materials',return_value=facts):
            begin(self.ctx('buyer'),batch,{'operationId':uuid4(),'expectedVersion':batch.row_version,'reason':'调整'})
        batch.refresh_from_db();delivery=ProductionBridgeDelivery.objects.get(pk=batch.progress_snapshot['cancellation']['deliveryId'])
        def reject(*args):raise DomainError('版本变化',code='VERSION_CONFLICT',status=409)
        self.assertIsNone(deliver(delivery.pk,reject));advance(batch.pk)
        batch.refresh_from_db();self.assertEqual(batch.status,'accepted');self.assertEqual(batch.progress_snapshot['cancellation']['phase'],'rejected')
        self.assertEqual(sum(x.quantity for x in self.intent.batches.exclude(status='cancelled')),Decimal(10))

    def test_cancel_resume_never_frees_allowance(self):
        from ..production_bridge.cancellation import begin,advance,resume
        self.historical_batch()
        batch=self.intent.batches.get();batch.status='accepted';batch.save();task=batch.executions.get().task
        with patch('procurement_management_api.production_bridge.cancellation.call',return_value={'version':'1','taskVersions':{str(task.pk):'1'}}),patch('procurement_management_api.production_bridge.cancellation.refresh_materials',return_value={'facts':{str(task.pk):{'materials':[],'hasActualConsumption':False}}}):
            begin(self.ctx('buyer'),batch,{'operationId':uuid4(),'expectedVersion':batch.row_version,'reason':'核对'})
        batch.refresh_from_db();ProductionBridgeDelivery.objects.filter(pk=batch.progress_snapshot['cancellation']['deliveryId']).update(status='sent')
        advance(batch.pk);batch.refresh_from_db()
        resume(self.ctx('buyer'),batch,{'operationId':uuid4(),'expectedVersion':batch.row_version,'reason':'继续执行'})
        batch.refresh_from_db();ProductionBridgeDelivery.objects.filter(pk=batch.progress_snapshot['cancellation']['deliveryId']).update(status='sent')
        advance(batch.pk);batch.refresh_from_db();self.assertEqual(batch.status,'accepted')
        task.refresh_from_db();self.assertNotEqual(task.status,'cancelled')
        self.assertEqual(self.intent.batches.exclude(status='cancelled').count(),1)

    def test_inflight_delivery_is_not_a_confirmed_receipt(self):
        from datetime import timedelta
        from django.utils import timezone
        from ..production_bridge.delivery import deliver
        row=ProductionBridgeDelivery.objects.create(action='progress',payload={},lease_until=timezone.now()+timedelta(seconds=60),created_by_user_id='buyer')
        self.assertIsNone(deliver(row.pk,lambda *_:self.fail('must not send twice')))

    def test_wrapper_and_outsourced_branches_do_not_create_duplicate_manufacturing(self):
        self.order.lines.all().delete();disposition=self.order.disposition;self.order.delete();disposition.delete()
        self.assertEqual(planner.production_requirements(self.run),[])
        self.material.source_type='make';self.material.save()
        self.assertEqual([x[0].pk for x in planner.production_requirements(self.run)],[self.material.pk])
        self.output.source_type='outsource';self.output.save()
        self.assertEqual(planner.production_requirements(self.run),[])

    def test_material_fact_failure_or_incomplete_reply_cannot_use_cached_facts(self):
        from ..production_bridge.warehouse_bridge import refresh_materials
        from ..warehouse_sync.reservations.models import WarehouseReservationOwner
        from ..bom.disposition_services import disposition_source
        self.historical_batch()
        batch=self.intent.batches.get()
        owner=WarehouseReservationOwner.objects.create(ledger=self.ledger,product=self.product,
            task=self.product.task,owner_key='bom:'+disposition_source(self.material),
            remote_id=str(uuid4()),remote_version=1,facts={'companyId':'test','factRevision':2},created_by_user_id='buyer')
        with patch('procurement_management_api.warehouse_sync.reservations.client.ReservationClient.facts',side_effect=DomainError('仓储离线',status=503)):
            with self.assertRaises(DomainError):refresh_materials({'batchId':batch.pk})
        with patch('procurement_management_api.warehouse_sync.reservations.client.ReservationClient.facts',return_value=[]):
            with self.assertRaises(DomainError) as raised:refresh_materials({'batchId':batch.pk})
        self.assertEqual(raised.exception.code,'MATERIAL_FACTS_INCOMPLETE')
        with patch('procurement_management_api.warehouse_sync.reservations.client.ReservationClient.facts',return_value=[{
            'id':owner.remote_id,'version':1,'factRevision':1}]):
            with self.assertRaises(DomainError):refresh_materials({'batchId':batch.pk})

    def test_malformed_warehouse_command_returns_validation_error(self):
        from ..production_bridge.warehouse_bridge import warehouse_command
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError):warehouse_command({'operationId':str(uuid4()),'batchId':str(uuid4())})

    def test_warehouse_command_is_durable_and_replay_keeps_one_source(self):
        from ..production_bridge.warehouse_bridge import warehouse_command
        from ..workshops.models import WarehouseCollaboration
        self.historical_batch()
        batch=self.intent.batches.get();batch.status='accepted';batch.save();task=batch.executions.get().task
        task.status='handed_off';task.completed_quantity=task.quantity;task.handed_quantity=task.quantity;task.operation_totals=[str(task.quantity)];task.save()
        data={'operationId':str(uuid4()),'batchId':str(batch.pk),'taskId':str(task.pk),'actor':{'userId':'production'}}
        binding={'companyId':'isolated','materials':{str(task.production_line.item_id):{'unit':task.unit}}}
        with patch('procurement_management_api.warehouse_sync.reservations.bindings.read_binding',return_value=binding):
            first=warehouse_command(data);self.assertEqual(warehouse_command(data),first)
        self.assertEqual(WarehouseCollaboration.objects.filter(task=task).count(),1)
        self.assertNotEqual(first['status'],'received')

    def test_cancellation_keeps_quota_until_inactive_source_ack_and_final_receipt(self):
        from ..production_bridge.cancellation import begin,advance
        from ..workshops.feeding_models import ProductionFeedingPublication
        self.historical_batch()
        batch=self.intent.batches.get();batch.status='accepted';batch.save();task=batch.executions.get().task
        publication=ProductionFeedingPublication.objects.create(ledger=self.ledger,task=task,company_id='isolated',status='ready',created_by_user_id='buyer')
        with patch('procurement_management_api.production_bridge.cancellation.call',return_value={'version':'1','taskVersions':{str(task.pk):'1'}}),patch('procurement_management_api.production_bridge.cancellation.refresh_materials',return_value={'facts':{str(task.pk):{'materials':[],'hasActualConsumption':False}}}):
            begin(self.ctx('buyer'),batch,{'operationId':uuid4(),'expectedVersion':batch.row_version,'reason':'取消未开工需求'})
            batch.refresh_from_db();ProductionBridgeDelivery.objects.filter(pk=batch.progress_snapshot['cancellation']['deliveryId']).update(status='sent')
            advance(batch.pk);advance(batch.pk);batch.refresh_from_db()
            self.assertEqual(batch.progress_snapshot['cancellation']['phase'],'warehouse')
            self.assertEqual(self.intent.batches.exclude(status='cancelled').count(),1)
            publication.refresh_from_db();self.assertEqual(publication.status,'pending')
            publication.status='ready';publication.save();advance(batch.pk);batch.refresh_from_db()
            self.assertEqual(batch.progress_snapshot['cancellation']['phase'],'finalize')
            self.assertEqual(self.intent.batches.exclude(status='cancelled').count(),1)
            ProductionBridgeDelivery.objects.filter(pk=batch.progress_snapshot['cancellation']['deliveryId']).update(status='sent')
            advance(batch.pk);batch.refresh_from_db();self.assertEqual(batch.status,'cancelled')
            self.assertFalse(self.intent.batches.exclude(status='cancelled').exists())
