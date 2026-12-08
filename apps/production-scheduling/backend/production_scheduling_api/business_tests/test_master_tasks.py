from copy import deepcopy
from uuid import uuid4
from django.test import TestCase
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from .test_task_handoff import ReceivedSheetFixture
from ..shared.errors import DomainError
from ..shared.services import signature
from ..master_tasks.ingress import dispatch
from ..master_tasks.models import ProductionMasterTask
from ..task_handoff.models import ReceivedProductionLine
from ..workshops.models import WorkshopTask


class MasterTests(ReceivedSheetFixture, TestCase):
    def demand(self, revision=1, **patch):
        payload = {'orderNumber': self.data['header']['orderNumber'], 'contractName': '合同',
            'product': self.line['product'], 'requiredQuantity': '10.000000', 'active': True,
            'confirmedAt': timezone.now().isoformat(), 'productDueDate': self.due,
            'demands': [{'key': 'production:'+self.line['sourceId'], 'kind': 'production', 'splitKey': '',
                         'item': self.line['item'], 'quantity': '10.000000', 'finalOutput': True}], 'blockers': []}
        payload.update(patch)
        return {'operationId': str(uuid4()), 'sourceApp': 'procurement-management',
            'sourceLedgerId': self.data['sourceLedgerId'], 'sourceOrderId': self.data['header']['taskId'],
            'sourceProductId': self.line['productId'], 'sourceRevision': revision,
            'sourceSignature': signature(payload), 'payload': payload}

    def query(self, **patch):
        return self.api('post', 'workshops/aps/master-tasks/query', {'page':1,'pageSize':20, **patch})

    def prepare(self):
        line=ReceivedProductionLine.objects.get(active=True)
        self.api('post',f'received-task-sheets/lines/{line.pk}/prepare',{'operationId':str(uuid4()),'expectedVersion':1,
            'steps':[{'processCode':'wood'}],'materials':[]})
        return WorkshopTask.objects.get()

    def test_demand_before_sheet_unknown_stock_and_waiting_issue(self):
        data=self.demand(); dispatch(data); dispatch(data)
        row=self.query()['items'][0]
        self.assertEqual(row['issueState'],'none')
        self.assertIsNone(row['storedQuantity'])
        self.assertEqual(row['producedQuantity'],'0.000000')
        self.assertFalse(WorkshopTask.objects.exists())
        self.receive(); self.prepare()
        row=self.query()['items'][0]
        self.assertEqual(row['issueState'],'full')
        self.assertEqual(row['taskCount'],1)
        self.assertIsNone(row['remainingHours'])
        self.assertEqual(self.query(q='SCRW-TEST')['total'],1)
        self.assertEqual(self.query(workshop='wood')['total'],1)
        self.assertEqual(self.query(workshop='sheet')['total'],0)
        self.assertEqual(self.query(risk='hours')['total'],1)
        self.assertEqual(self.query(scheduleState='none')['total'],1)

    def test_sheet_before_demand_uses_stub_and_full_master_summary(self):
        self.receive()
        row=self.query()['items'][0]
        self.assertIsNone(row['requiredQuantity'])
        self.assertIsNone(row['productionPercent'])
        task=self.prepare(); dispatch(self.demand())
        row=self.query()['items'][0]
        self.assertEqual(row['taskCount'],1)
        detail=self.api('get','workshops/aps/master-tasks/'+row['id'])['item']
        self.assertEqual(detail['sheets']['total'],1)
        self.assertEqual(detail['taskCount'],1)
        self.assertEqual(WorkshopTask.objects.count(),1)

    def test_versions_frozen_commitments_and_withdrawal(self):
        data=self.demand();dispatch(data);self.receive()
        with self.assertRaises(DomainError): dispatch(self.demand(2, requiredQuantity='9',demands=[]))
        self.assertEqual(ProductionMasterTask.objects.get().source_version,1)
        newer=self.demand(3,productDueDate=None);dispatch(newer)
        self.assertTrue(dispatch(self.demand(2))['ignoredOlder'])
        conflict=deepcopy(newer);conflict['operationId']=str(uuid4());conflict['payload']['orderNumber']='different';conflict['sourceSignature']=signature(conflict['payload'])
        with self.assertRaises(DomainError): dispatch(conflict)
        self.api('post','workshops/aps/master-tasks/query',{},user='outsider',status=403)

    def test_sql_count_page_constant_and_reads_do_not_write(self):
        dispatch(self.demand());self.receive();self.prepare()
        with CaptureQueriesContext(connection) as queries: self.query()
        count=len(queries)
        for n in range(5):
            data=self.demand();data['sourceProductId']=str(uuid4());dispatch(data)
            incoming=deepcopy(self.data)
            incoming.update(operationId=str(uuid4()),dispatchId=str(uuid4()),sheetId=str(uuid4()))
            incoming['header']['number']='X-QUERY-'+str(n)
            incoming['lines'][0].update(productId=data['sourceProductId'],sourceId=str(uuid4()),
                sourceKey='production:'+str(uuid4()),sheetLineId=str(uuid4()))
            from ..task_handoff.ingress import dispatch as receive_sheet
            receive_sheet(incoming)
            line=ReceivedProductionLine.objects.get(payload__productId=data['sourceProductId'])
            self.api('post',f'received-task-sheets/lines/{line.pk}/prepare',{'operationId':str(uuid4()),'expectedVersion':1,
                'steps':[{'processCode':'wood'}],'materials':[]})
        with CaptureQueriesContext(connection) as queries: self.query()
        self.assertLessEqual(len(queries),count+1)
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT','UPDATE','DELETE')) for q in queries))

    def test_worker_emits_only_changed_progress(self):
        from ..master_tasks.worker import tick
        from ..production_bridge.models import ProductionBridgeDelivery
        dispatch(self.demand());tick();tick()
        self.assertEqual(ProductionBridgeDelivery.objects.filter(action='master-progress').count(),1)

    def test_production_requires_current_accepted_chain_and_inventory_is_separate(self):
        from copy import copy
        from decimal import Decimal
        from ..master_tasks.models import ProductionMasterExecution
        from ..workshops.models import ProductionHandoff, WarehouseCollaboration
        dispatch(self.demand());self.receive();first=self.prepare()
        link=ProductionMasterExecution.objects.get(task=first)
        last=copy(first);last.pk=uuid4();last.route_segment=1;last.predecessor=first;last.save(force_insert=True)
        ProductionMasterExecution.objects.create(master=link.master,task=last,batch=link.batch,
            demand_key=link.demand_key,output_key=link.output_key,created_by_user_id='test')
        for task in (first,last):
            task.status='done';task.completed_quantity=Decimal('10');task.save()
        self.assertEqual(self.query()['items'][0]['producedQuantity'],'0.000000')
        for task in (first,last):
            task.status='handed_off';task.handed_quantity=Decimal('10');task.save()
            ProductionHandoff.objects.create(ledger=self.ledger,task=task,cycle=1,decision='accept',quantity=10,
                recipient_user_id='manager',recipient_name='manager',created_by_user_id='test')
        row=self.query()['items'][0]
        self.assertEqual(row['producedQuantity'],'10.000000')
        self.assertEqual(row['productionPercent'],100)
        self.assertIsNone(row['storedQuantity'])
        self.assertEqual(self.query(executionState='done')['total'],1)
        WarehouseCollaboration.objects.create(ledger=self.ledger,task=last,kind='production_receipt',quantity=10,
            warehouse_snapshot={'facts':{'postedQuantity':'3.000001'}},created_by_user_id='test')
        self.assertEqual(self.query()['items'][0]['storedQuantity'],'3.000001')
        # Historical acceptance is not acceptance of a new rework cycle.
        last.cycle=2;last.status='running';last.save()
        row=self.query()['items'][0]
        self.assertEqual(row['producedQuantity'],'0.000000')
        self.assertEqual(row['storedQuantity'],'3.000001')
        self.assertEqual(self.query(executionState='done')['total'],0)

    def test_multi_product_sheet_and_same_numbers_do_not_merge_identities(self):
        dispatch(self.demand())
        second=deepcopy(self.line);second.update(sheetLineId=str(uuid4()),sourceId=str(uuid4()),productId=str(uuid4()),
            sourceKey='production:'+str(uuid4()),lineNo=2)
        self.data['lines'].append(second);self.receive()
        self.assertEqual(self.query()['total'],2)
        self.assertEqual(self.query(q='X-TEST')['total'],2)
        for row in self.query()['items']:
            detail=self.api('get','workshops/aps/master-tasks/'+row['id'])['item']
            self.assertEqual(detail['sheets']['total'],1)
        other=self.demand();other['sourceLedgerId']=str(uuid4());dispatch(other)
        self.assertEqual(self.query()['total'],3)

    def test_unissued_remainder_prevents_full_schedule_and_history_cannot_revive_withdrawn(self):
        data=self.demand(requiredQuantity='20.000000');data['payload']['demands'][0]['quantity']='20.000000';data['sourceSignature']=signature(data['payload']);dispatch(data)
        self.receive();task=self.prepare()
        task.plan_details={'plannedStart':self.due,'plannedEnd':self.due};task.save()
        self.assertEqual(self.query()['items'][0]['scheduleState'],'partial')
        self.assertEqual(self.query(scheduleState='full')['total'],0)
        self.assertEqual(self.query(scheduleState='partial')['total'],1)
        # A different product with no admitted work may be withdrawn, never revived.
        old=self.demand(active=False,withdrawn=True,demands=[],requiredQuantity='0');old['sourceProductId']=str(uuid4());dispatch(old)
        revive=deepcopy(old);revive.update(operationId=str(uuid4()),sourceRevision=2)
        revive['payload'].update(active=True,withdrawn=False);revive['sourceSignature']=signature(revive['payload'])
        with self.assertRaises(DomainError):dispatch(revive)

    def test_backfill_readonly_and_apply_are_idempotent_without_new_execution(self):
        from io import StringIO
        from django.core.management import call_command
        from ..master_tasks.models import ProductionMasterSheetLine, ProductionMasterExecution
        self.receive();self.prepare()
        ProductionMasterExecution.objects.all().delete();ProductionMasterSheetLine.objects.all().delete()
        call_command('backfill_production_masters',stdout=StringIO())
        self.assertFalse(ProductionMasterSheetLine.objects.exists())
        for _ in range(2):
            call_command('backfill_production_masters',apply=True,stdout=StringIO())
            call_command('backfill_production_masters',apply=True,kind='batches',stdout=StringIO())
        self.assertEqual(ProductionMasterSheetLine.objects.count(),1)
        self.assertEqual(ProductionMasterExecution.objects.count(),1)
        self.assertEqual(WorkshopTask.objects.count(),1)

    def test_unknown_demand_and_blockers_remain_visible_without_completion_percent(self):
        dispatch(self.demand(requiredQuantity=None, blockers=['内部生产需求量待核对']))
        row = self.query(risk='source')['items'][0]
        self.assertIsNone(row['requiredQuantity'])
        self.assertIsNone(row['productionPercent'])
        self.assertIsNone(row['producedQuantity'])
        self.assertEqual(self.query(executionState='done')['total'], 0)
        detail = self.api('get', 'workshops/aps/master-tasks/'+row['id'])['item']
        self.assertIn('内部生产需求', detail['history'][0]['changes'])
        self.assertIn('阻塞原因', detail['history'][0]['changes'])

    def test_final_basis_insufficient_never_matches_done_filter(self):
        from ..workshops.models import ProductionHandoff
        data = self.demand(); data['payload']['demands'][0]['quantity'] = '5'
        data['sourceSignature'] = signature(data['payload']); dispatch(data)
        self.receive(); task = self.prepare()
        task.status = 'handed_off'; task.completed_quantity = 10; task.handed_quantity = 10; task.save()
        ProductionHandoff.objects.create(ledger=self.ledger,task=task,cycle=1,decision='accept',quantity=10,
            recipient_user_id='manager',recipient_name='manager',created_by_user_id='test')
        row = self.query()['items'][0]
        self.assertEqual(row['completionBasis'], 'pending')
        self.assertIsNone(row['producedQuantity'])
        self.assertEqual(self.query(executionState='done')['total'], 0)

    def test_multiple_batches_sum_six_digit_outputs_not_duplicate_handoffs(self):
        from ..workshops.models import ProductionHandoff
        self.data['lines'][0]['quantity'] = '4.000001'
        dispatch(self.demand()); self.receive(); first = self.prepare()
        data = deepcopy(self.data)
        data.update(operationId=str(uuid4()), dispatchId=str(uuid4()), sheetId=str(uuid4()))
        data['header']['number'] = 'X-SECOND-BATCH'
        data['lines'][0].update(sheetLineId=str(uuid4()), sourceKey='production:'+str(uuid4()), quantity='5.999999')
        from ..task_handoff.ingress import dispatch as receive_sheet
        receive_sheet(data)
        line = ReceivedProductionLine.objects.get(payload__quantity='5.999999')
        self.api('post',f'received-task-sheets/lines/{line.pk}/prepare',{'operationId':str(uuid4()),'expectedVersion':1,
            'steps':[{'processCode':'wood'}],'materials':[]})
        for task in WorkshopTask.objects.all():
            task.status='handed_off'; task.cycle=2; task.completed_quantity=task.quantity; task.handed_quantity=task.quantity; task.save()
            for cycle in (1, 2):
                ProductionHandoff.objects.create(ledger=self.ledger,task=task,cycle=cycle,decision='accept',quantity=task.quantity,
                    recipient_user_id='manager',recipient_name='manager',created_by_user_id='test')
        row = self.query()['items'][0]
        self.assertEqual(row['producedQuantity'], '10.000000')
        self.assertEqual(row['issueState'], 'full')
        self.assertEqual(self.query(executionState='done')['total'], 1)
        self.assertEqual(WorkshopTask.objects.count(), 2)

    def test_draft_only_changes_planning_and_scope_does_not_change_global_load(self):
        from ..workshops.aps.models import APSPlan, APSPlanItem
        dispatch(self.demand()); self.receive(); task=self.prepare()
        plan = APSPlan.objects.create(name='总任务隔离草案', start=self.due, end=self.due, created_by_user_id='manager')
        APSPlanItem.objects.create(plan=plan, task=task, start=self.due, end=self.due, created_by_user_id='manager')
        row = self.query(planId=str(plan.pk))['items'][0]
        self.assertEqual(row['scheduleState'], 'full')
        self.assertEqual(row['producedQuantity'], '0.000000')
        self.assertEqual(self.query()['items'][0]['scheduleState'], 'none')
        scoped = self.api('post','workshops/aps/gantt/query',{'start':self.due,'end':self.due,'planId':str(plan.pk),'masterTaskId':row['id']})
        self.assertEqual(scoped['total'], 1)
        self.assertEqual(WorkshopTask.objects.count(), 1)

    def test_master_scope_keeps_other_tasks_in_shared_capacity(self):
        from copy import copy
        from ..workshops.process_models import WorkshopExecutionStep
        from ..workshops.aps.models import APSResource
        from ..workshops.aps.queries import CODES
        dispatch(self.demand()); self.receive(); first=self.prepare()
        first.plan_details.update(plannedStart=self.due,plannedEnd=self.due);first.save()
        second=copy(first);second.pk=uuid4();second.route_segment=1;second.save(force_insert=True)
        WorkshopExecutionStep.objects.filter(task=first).update(unit_hours=1)
        step=copy(first.execution_steps.get());step.pk=uuid4();step.task=second;step.save(force_insert=True)
        for code,name in CODES.items():
            APSResource.objects.update_or_create(code=code,defaults={'name':name,'staff':10,'daily_hours':8,
                'weekdays':list(range(7)),'confirmed':True,'created_by_user_id':'test'})
        row=self.query()['items'][0]
        data=self.api('post','workshops/aps/capacity/query',{'start':self.due,'end':self.due,'masterTaskId':row['id']})
        wood=next(item for item in data['items'] if item['workshop']=='wood')
        self.assertEqual(wood['used'],'20.000000')
        self.assertEqual(wood['selected'],'10.000000')


from django.test import TransactionTestCase


class MasterConcurrencyTests(ReceivedSheetFixture, TransactionTestCase):
    demand = MasterTests.demand

    def race(self, payloads):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import close_old_connections
        if connection.vendor != 'postgresql': self.skipTest('PostgreSQL concurrency')
        barrier = Barrier(len(payloads))
        def receive_one(payload):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return dispatch(payload)
            except DomainError as exc: return exc.code
            finally: close_old_connections()
        with ThreadPoolExecutor(len(payloads)) as executor: return list(executor.map(receive_one, payloads))

    def test_concurrent_duplicate_receipt_is_single_master(self):
        payload=self.demand()
        result=self.race([deepcopy(payload),deepcopy(payload)])
        self.assertEqual(result[0],result[1])
        self.assertEqual(ProductionMasterTask.objects.count(),1)
        self.assertFalse(WorkshopTask.objects.exists())

    def test_out_of_order_versions_keep_newest(self):
        old=self.demand();new=self.demand(2,productDueDate=None)
        result=self.race([old,new])
        self.assertTrue(all(isinstance(row,dict) for row in result))
        self.assertEqual(ProductionMasterTask.objects.get().source_version,2)
