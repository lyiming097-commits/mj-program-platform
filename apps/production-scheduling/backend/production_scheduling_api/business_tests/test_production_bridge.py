"""Isolated source contracts, frozen routes and at-least-once delivery."""
from copy import deepcopy
from decimal import Decimal
from uuid import uuid4
from .base import ProcurementMixin
from django.test import TestCase,TransactionTestCase
from ..shared.services import signature
from ..shared.errors import DomainError
from ..production_bridge.ingress import dispatch
from ..production_bridge.models import ProductionIncomingBatch
from ..workshops.models import WorkshopTask
from ..workshops.process_models import MaterialProcessRoute, MaterialProcessStep

class BridgeFixture(ProcurementMixin):
    def setUp(self):
        super().setUp()
        from ..workshops.aps.models import APSMutex
        APSMutex.objects.get_or_create(key='shared')
        # Foundation is installed by migrations; sample directory is explicit in the fixture.
        self.route=MaterialProcessRoute.objects.create(item=self.item,unit='件',created_by_user_id='manager')
        MaterialProcessStep.objects.create(route=self.route,position=0,process_code='wood',timed_work_hours='0.5',created_by_user_id='manager')
        payload={'ledgerId':str(uuid4()),'taskId':str(uuid4()),'productId':str(uuid4()),'splitKey':'',
            'orderNumber':'ORDER-100','contractName':'隔离合同','productDueDate':self.due,
            'product':{'code':self.item.code,'name':self.item.name,'unit':'件','quantity':'10'},
            'compilerUserId':'manager','compilerName':'编制人','taskType':'standard','purposes':['订单生产'],
            'outputs':[{'sourceLineId':'line1','kind':'production','quantity':'10','item':{'code':self.item.code,'name':self.item.name,'unit':'件'},'inputs':[]}]}
        self.envelope={'operationId':str(uuid4()),'sourceApp':'procurement-management','externalId':'source:product1',
            'sourceRevision':1,'sourceSignature':signature(payload),'payload':payload}
        self.context=dispatch('release-conditions',self.envelope)

    def batch(self,amount='4.000001'):
        ident=str(uuid4());route=self.context['routes'][0]
        return {**self.envelope,'operationId':ident,'payload':{'batchId':ident,'documentDate':self.due,
            'sheets':{'wood':{'number':'X'+uuid4().hex,'leaderUserId':'production','leaderName':'组长'}},
            'lines':[{'sourceLineId':'line1','kind':'production','quantity':amount,'productionNumber':'SCRW'+uuid4().hex,
                'route':{k:v for k,v in route.items() if k!='feeding'},'materialReadyDate':self.due,'materials':[],
                'executions':[{'id':str(uuid4()),'workshop':'wood','segment':0,'positions':[0]}]}]}}


class ProductionBridgeTests(BridgeFixture,TestCase):
    def test_import_replay_and_independent_batches(self):
        data=self.batch();first=dispatch('batches',data)
        self.assertEqual(dispatch('batches',data),first)
        self.assertEqual(dispatch('batches',{**data,'operationId':str(uuid4())})['taskIds'],first['taskIds'])
        dispatch('batches',self.batch('5.999999'))
        self.assertEqual(ProductionIncomingBatch.objects.count(),2)
        self.assertEqual(sum(t.quantity for t in WorkshopTask.objects.all()),Decimal(10))
        with self.assertRaises(DomainError):dispatch('batches',self.batch('0.000001'))
        self.assertEqual(ProductionIncomingBatch.objects.count(),2)

    def test_route_lookup_live_and_issued_route_frozen(self):
        data=self.batch();self.route.row_version+=1;self.route.save()
        context=dispatch('release-conditions',self.envelope)
        self.assertNotEqual(context['routes'][0]['routeVersion'],self.context['routes'][0]['routeVersion'])
        result=dispatch('batches',data)
        task=WorkshopTask.objects.get(pk=result['taskIds'][0])
        self.assertEqual(task.execution_steps.get().unit_hours,Decimal('0.5'))

    def test_queued_frozen_delivery_survives_catalog_rename_and_disable(self):
        from ..workshops.process_models import ProcessDefinition
        data=self.batch()
        definition=ProcessDefinition.objects.get(code='wood')
        definition.name='已改名木工';definition.enabled=False;definition.row_version+=1;definition.save()
        current=dispatch('release-conditions',self.envelope)
        self.assertFalse(current['routes'][0]['canIssue'])
        result=dispatch('batches',data)
        step=WorkshopTask.objects.get(pk=result['taskIds'][0]).execution_steps.get()
        self.assertEqual(step.name,data['payload']['lines'][0]['route']['steps'][0]['name'])
        self.assertEqual(step.unit_hours,Decimal('0.5'))

    def test_queued_legacy_offer_survives_no_current_directory_entry(self):
        from ..workshops.process_models import ProcessDefinition
        data=self.batch()
        # An old default could be offered without ever becoming a material route
        # or issued task. Migration preserves that frozen source offer, but does
        # not create an unused default directory entry from the offer alone.
        self.route.steps.all().delete();self.route.delete()
        ProcessDefinition.objects.filter(code='wood').delete()
        result=dispatch('batches',data)
        task=WorkshopTask.objects.get(pk=result['taskIds'][0])
        self.assertEqual(task.execution_steps.get().unit_hours,Decimal('0.5'))
        self.assertEqual(task.execution_steps.get().name,data['payload']['lines'][0]['route']['steps'][0]['name'])
        self.assertFalse(ProcessDefinition.objects.filter(code='wood').exists())

    def test_source_version_and_operation_signature_conflicts(self):
        data=self.batch();dispatch('batches',data)
        changed=deepcopy(data);changed['payload']['lines'][0]['quantity']='3'
        with self.assertRaises(DomainError):dispatch('batches',changed)
        source=deepcopy(self.envelope);source['payload']['productDueDate']='2030-01-01';source['sourceSignature']=signature(source['payload'])
        with self.assertRaises(DomainError):dispatch('source-context',source)

    def test_material_version_limit_and_late_fact_preserves_plan(self):
        result=dispatch('batches',self.batch());task=WorkshopTask.objects.get(pk=result['taskIds'][0])
        task.plan_details={**task.plan_details,'plannedStart':'2026-11-20','plannedEnd':'2026-11-21'};task.save()
        fact={'readyQuantity':'0','required':True,'sourceActive':True,'state':'waiting','reasons':['待领料'],'materials':[],'materialReadyDate':'2026-12-01'}
        data={'operationId':str(uuid4()),'batchId':result['batchId'],'revision':2,'facts':{str(task.pk):fact}}
        dispatch('materials',data);task.refresh_from_db()
        self.assertEqual(task.plan_details['plannedStart'],'2026-11-20')
        self.assertEqual(task.plan_details['materialReadyDate'],'2026-12-01')
        data['operationId']=str(uuid4());data['revision']=1
        self.assertTrue(dispatch('materials',data)['ignored'])
        data['revision']=3;data['facts'][str(task.pk)]['readyQuantity']='11'
        with self.assertRaises(DomainError):dispatch('materials',data)

    def test_same_operation_different_action_refused(self):
        data=self.batch();result=dispatch('batches',data)
        with self.assertRaises(DomainError):dispatch('materials',{'operationId':data['operationId'],'batchId':result['batchId'],'revision':1,'facts':{}})

    def test_new_catalog_identity_can_be_synced_without_route(self):
        data=deepcopy(self.envelope);data['externalId']='another';data['operationId']=str(uuid4())
        data['payload']['product']['code']='NEW-PRODUCT'
        data['payload']['outputs'][0]['item']['code']='NEW-OUTPUT'
        data['sourceSignature']=signature(data['payload'])
        result=dispatch('source-context',data)
        self.assertFalse(result['routes'][0]['canIssue'])
        from ..catalogs.models import Item
        self.assertTrue(Item.objects.filter(code='NEW-OUTPUT',unit='件').exists())

    def test_new_source_cannot_remove_or_reduce_issued_demand(self):
        dispatch('batches',self.batch())
        data=deepcopy(self.envelope);data['operationId']=str(uuid4());data['sourceRevision']=2
        data['payload']['outputs'][0]['quantity']='1';data['sourceSignature']=signature(data['payload'])
        with self.assertRaises(DomainError):dispatch('source-context',data)
        data['payload']['outputs']=[];data['sourceSignature']=signature(data['payload'])
        with self.assertRaises(DomainError):dispatch('source-context',data)

    def test_frozen_material_quantity_tail_and_execution_assignment(self):
        material_id=str(uuid4());raw={'code':'RAW','name':'原料','unit':'kg'}
        self.envelope['payload']['outputs'][0]['inputs']=[{'runLineId':material_id,'quantity':'3.000001','item':raw}]
        self.envelope['sourceRevision']=2;self.envelope['operationId']=str(uuid4())
        self.envelope['sourceSignature']=signature(self.envelope['payload'])
        self.context=dispatch('release-conditions',self.envelope)
        first=self.batch()
        first['payload']['lines'][0]['materials']=[{'runLineId':material_id,'quantity':'1.2','item':raw,
            'taskId':first['payload']['lines'][0]['executions'][0]['id'],'feedingLineId':str(uuid4()),'routePosition':0,'claims':[]}]
        bad=deepcopy(first);bad['payload']['lines'][0]['materials'][0]['quantity']='1'
        with self.assertRaises(DomainError):dispatch('batches',bad)
        bad=deepcopy(first);bad['payload']['lines'][0]['materials'][0]['taskId']=str(uuid4())
        with self.assertRaises(DomainError):dispatch('batches',bad)
        dispatch('batches',first)
        last=self.batch('5.999999');last['payload']['lines'][0]['materials']=[{**first['payload']['lines'][0]['materials'][0],
            'quantity':'1.800001','taskId':last['payload']['lines'][0]['executions'][0]['id'],'feedingLineId':str(uuid4())}]
        dispatch('batches',last)
        self.assertEqual(ProductionIncomingBatch.objects.count(),2)

    def test_two_phase_cancellation_keeps_issued_history(self):
        from ..production_bridge.cancellation import status
        data=self.batch();result=dispatch('batches',data)
        before=status({'batchId':result['batchId']})
        cancel={'operationId':str(uuid4()),'batchId':result['batchId'],'expectedVersion':before['version'],
            'taskVersions':before['taskVersions'],'reason':'调整未开工需求','actor':{'userId':'manager'}}
        first=dispatch('cancel-prepare',cancel)
        self.assertEqual(first['status'],'cancelling')
        self.assertEqual(dispatch('cancel-prepare',cancel),first)
        task=WorkshopTask.objects.get(pk=result['taskIds'][0])
        self.api('post',f'workshops/tasks/{task.pk}/plan',{'operationId':str(uuid4()),'expectedVersion':str(task.row_version),'plannedStart':self.due,'plannedEnd':self.due},status=409)
        with self.assertRaises(DomainError):dispatch('cancel-finalize',{'operationId':str(uuid4()),'batchId':result['batchId'],'materialProof':False,'cancellationOperationId':cancel['operationId']})
        dispatch('cancel-finalize',{'operationId':str(uuid4()),'batchId':result['batchId'],'materialProof':True,'cancellationOperationId':cancel['operationId']})
        task.refresh_from_db();self.assertEqual(task.status,'cancelled')
        self.assertIsNotNone(task.production_sheet_execution.line.sheet.issued_at)
        self.assertEqual(dispatch('batches',data),result)

    def test_cancel_detects_plan_version_conflict(self):
        from ..production_bridge.cancellation import status
        result=dispatch('batches',self.batch());before=status({'batchId':result['batchId']})
        WorkshopTask.objects.filter(pk=result['taskIds'][0]).update(row_version=2)
        with self.assertRaises(DomainError):dispatch('cancel-prepare',{'operationId':str(uuid4()),'batchId':result['batchId'],'expectedVersion':before['version'],
            'taskVersions':before['taskVersions'],'reason':'修改','actor':{'userId':'manager'}})
        self.assertEqual(ProductionIncomingBatch.objects.get(pk=result['batchId']).status,'active')

    def test_queued_batch_uses_known_frozen_source_after_new_revision(self):
        pending=self.batch()
        source=deepcopy(self.envelope);source['operationId']=str(uuid4());source['sourceRevision']=2
        source['payload']['productDueDate']='2030-01-01';source['sourceSignature']=signature(source['payload'])
        dispatch('source-context',source)
        result=dispatch('batches',pending)
        task=WorkshopTask.objects.get(pk=result['taskIds'][0])
        self.assertEqual(task.required_date.isoformat(),self.due)
        with self.assertRaises(DomainError):dispatch('source-context',{**self.envelope,'operationId':str(uuid4())})

    def test_cancel_resume_keeps_quantity_and_rejects_late_finalize(self):
        from ..production_bridge.cancellation import status
        result=dispatch('batches',self.batch());before=status(result)
        operation=str(uuid4())
        dispatch('cancel-prepare',{'operationId':operation,'batchId':result['batchId'],'expectedVersion':before['version'],
            'taskVersions':before['taskVersions'],'reason':'核对','actor':{'userId':'manager'}})
        dispatch('cancel-abort',{'operationId':str(uuid4()),'batchId':result['batchId'],'cancellationOperationId':operation,'reason':'保留原任务','actor':{'userId':'manager'}})
        with self.assertRaises(DomainError):dispatch('cancel-finalize',{'operationId':str(uuid4()),'batchId':result['batchId'],'cancellationOperationId':operation,'materialProof':True})
        self.assertEqual(ProductionIncomingBatch.objects.get(pk=result['batchId']).status,'active')
        self.assertEqual(WorkshopTask.objects.get(pk=result['taskIds'][0]).quantity,Decimal('4.000001'))

class ProductionBridgeConcurrencyTests(BridgeFixture,TransactionTestCase):
    def test_concurrent_replay_commits_one_sheet_and_one_capacity_identity(self):
        from concurrent.futures import ThreadPoolExecutor
        from django.db import close_old_connections,connection
        if connection.vendor!='postgresql':self.skipTest('requires PostgreSQL locks')
        data=self.batch('10')
        def receive():
            close_old_connections()
            try:return dispatch('batches',deepcopy(data))
            finally:close_old_connections()
        with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(lambda _:receive(),range(4)))
        self.assertTrue(all(x==results[0] for x in results))
        self.assertEqual(ProductionIncomingBatch.objects.count(),1)
        self.assertEqual(WorkshopTask.objects.count(),1)
        from ..workshops.production_sheets.models import ProductionTaskSheet
        self.assertEqual(ProductionTaskSheet.objects.count(),1)
