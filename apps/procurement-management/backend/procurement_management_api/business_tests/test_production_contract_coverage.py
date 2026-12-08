"""Issue against exact ordered allocations without inventing warehouse stock."""
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

from django.utils import timezone

from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from . import test_production_feeding as feeding_fixtures
from . import test_assembly as assembly_fixtures
from ..bom.models import BomRunLine, MaterialDisposition
from ..bom.disposition_services import disposition_source
from ..purchases.models import PurchaseOrder, PurchaseOrderLine, PurchaseAllocation, PurchaseContractVersion, ArrivalFollowup
from ..purchases.queries import contract_content
from ..shared.services import signature
from ..workshops.models import WorkshopTask
from ..workshops.feeding_models import ProductionFeedingTaskLine, ProductionIssueCoverage
from ..workshops.issue_materials import availability
from ..workshops.contract_coverage import budget, execution_state as legacy_execution_state, bind_pending, preserve
from ..warehouse_sync.models import WarehouseSyncBinding, WarehouseObjectBinding
from ..warehouse_sync.reservations.models import WarehouseReservationOwner


def execution_state(task):
    from ..workshops.arrival_refresh import tick
    tick(limit=50)
    return legacy_execution_state(task)


class CoverageFixtures(WorkshopFixtures):
    material = feeding_fixtures.ProductionFeedingTests.material
    issue_body = feeding_fixtures.ProductionFeedingTests.issue_body
    draft = assembly_fixtures.AssemblyTests.draft

    def sales_source(self, *, held='0'):
        order, product = self.source()
        for source in product.source_allocations.all():
            source.document.kind = 'sales'
            source.document.save(update_fields=['kind'])
        selection = self.material(order, product, '8')
        owner = WarehouseReservationOwner.objects.get(pk=selection['ownerId'])
        if Decimal(held):
            owner.facts['reservedQuantity'] = held
            owner.facts['allocations'][0]['heldQuantity'] = held
            owner.save(update_fields=['facts'])
        else:
            owner.delete()
            selection['ownerId'] = None
        WarehouseSyncBinding.objects.update_or_create(ledger=self.ledger, defaults={
            'company_id':'1', 'warehouse_ids':['1'], 'scope_signature':'test-scope',
            'last_success_at':timezone.now(), 'created_by_user_id':'manager'})
        WarehouseObjectBinding.objects.update_or_create(ledger=self.ledger, kind='material', target_id=self.item.pk,
            defaults={'company_id':'1', 'external_id':'material-1', 'unit':'件', 'created_by_user_id':'manager'})
        selection['targetId'] = str(order.lines.get().pk)
        return order, product, BomRunLine.objects.get(pk=selection['runLineId']), selection

    def contract(self, material, quantity='8', *, days=2, status='ordered'):
        disposition, _ = MaterialDisposition.objects.get_or_create(ledger=self.ledger,
            source_key=disposition_source(material),
            action='purchase', defaults={'bom_run_line':material, 'quantity':material.quantity, 'created_by_user_id':'manager'})
        order = PurchaseOrder.objects.create(ledger=self.ledger, number=uuid4().hex,
            status=status, supplier_profile=self.profile, buyer_user_id='buyer', approver_user_id='manager',
            required_date=timezone.localdate()+timedelta(days=days),
            ordered_at=timezone.now() if status == 'ordered' else None, created_by_user_id='manager')
        line = PurchaseOrderLine.objects.create(ledger=self.ledger, order=order, line_no=1,
            disposition=disposition, item=material.item, item_code=material.item_code,
            item_name=material.item_name, model=material.model, unit=material.unit, quantity=quantity,
            required_date=order.required_date, unit_price=2, line_amount=Decimal(quantity)*2, created_by_user_id='manager')
        allocation = PurchaseAllocation.objects.create(ledger=self.ledger, order=order, order_line=line,
            task=material.run.task_product.task, task_product=material.run.task_product,
            disposition=disposition, quantity=quantity, created_by_user_id='manager')
        if status == 'draft':
            return order, line, allocation
        version = PurchaseContractVersion.objects.create(ledger=self.ledger, order=order,
            version_no=1, content_signature=signature(contract_content(order)), header_snapshot={},
            lines_snapshot=[], total_amount=0, created_by_user_id='manager')
        order.generated_contract = order.ordered_contract = version
        order.save(update_fields=['generated_contract', 'ordered_contract'])
        return order, line, allocation

    def ordered_via_api(self, material):
        purchase, _, _ = self.contract(material, status='draft')
        state = {'id':str(purchase.pk), 'version':str(purchase.row_version)}
        for action in ('generate-contract','submit','review','order'):
            payload = {'expectedVersion':state['version']}
            if action != 'generate-contract':
                payload['contractId'] = state['generatedContractId']
            if action == 'review':
                payload['decision'] = 'approve'
            state = self.api('post',f"purchases/{state['id']}/{action}",payload,
                user='manager' if action == 'review' else 'buyer')['item']
        return PurchaseOrder.objects.get(pk=state['id'])

    def legacy_issue(self, order, selection):
        """Seed pre-change issued evidence; never expose the retired gate as an API."""
        from ..purchases.material_policy import policy_transaction
        from ..workshops.process_routes import check_routes
        from ..workshops.route_execution import create_tasks
        from ..workshops.feeding_services import attach_all
        from ..workshops.contract_coverage import evaluate, freeze, validate
        from ..bom.material_requirements import production_inputs
        @policy_transaction
        def seed():
            from ..workshops.group_issue.serializers import Source
            payload=self.confirmed_body(order,selection)
            serializer=Source(data={'sourceId':str(order.pk), **{key:value for key,value in payload.items() if key!='operationId'}});serializer.is_valid(raise_exception=True)
            body=serializer.validated_data
            run,source,inputs=production_inputs(order)
            state=evaluate([(output.pk,line,line.quantity*output.quantity/source.quantity)
                for output in order.lines.all() for line in inputs])
            tasks=create_tasks(self.ctx(),order,check_routes(order,body))
            attach_all(self.ctx(),tasks,body['feedingPlan'],coverage_state=state)
            freeze(self.ctx(),state,tasks,validate(state,body))
            order.status='issued';order.progress_authority='local';order.save()
            return {'item':{'id':str(order.pk),'taskIds':[str(task.pk) for task in tasks]}}
        return seed()

    def confirmed_body(self, order, selection, **kwargs):
        from ..bom.material_requirements import production_inputs
        from ..workshops.contract_coverage import evaluate
        run,source,inputs=production_inputs(order)
        state=evaluate([(output.pk,line,line.quantity*output.quantity/source.quantity)
            for output in order.lines.all() for line in inputs])
        return self.issue_body(order, coverageSignature=state['coverageSignature'],
            arrivalDates=[{'targetId':selection['targetId'], 'arrivalDate':self.due}],
            feedingPlan=[selection], **kwargs)

    def receipt(self, purchase_line, quantity, revision=1, *, qualified=None):
        from ..warehouse.models import WarehouseFeedback
        purchase_line.warehouse_feedbacks.update(is_current=False)
        return WarehouseFeedback.objects.create(ledger=self.ledger, order_line=purchase_line,
            source_app='warehouse-management', external_id='receipt-'+str(purchase_line.pk), source_revision=revision,
            received_quantity=quantity, inspected_quantity=quantity,
            qualified_quantity=quantity if qualified is None else qualified,
            abnormal_quantity=0 if qualified is None else Decimal(quantity)-Decimal(qualified),
            status='received', as_of=timezone.now(), created_by_user_id='manager')


class HistoricalAndAssemblyCoverageTests(CoverageFixtures, ProcurementTests):
    def setUp(self):
        super().setUp()
        self.setup_workshops()










    def test_proposed_reservation_release_rejects_shortage_but_accepts_substitute(self):
        order, product, material, selection = self.sales_source(held='8')
        self.legacy_issue(order, selection)
        from ..shared.errors import DomainError
        from ..bom.disposition_services import disposition_source
        with self.assertRaises(DomainError):
            preserve(product, held_overrides={'bom:'+disposition_source(material):Decimal(0)})
        self.contract(material)
        preserve(product, held_overrides={'bom:'+disposition_source(material):Decimal(0)})

    def test_arrival_replaces_promise_without_double_counting_and_keeps_issue_snapshot(self):
        order, product, material, selection = self.sales_source()
        self.contract(material)
        self.legacy_issue(order, selection)
        feeding = ProductionFeedingTaskLine.objects.get()
        before = feeding.issue_snapshot
        from ..bom.disposition_services import disposition_source
        owner = WarehouseReservationOwner.objects.create(ledger=self.ledger, task=product.task, product=product,
            owner_key='bom:'+disposition_source(material), source_signature=material.run.source_signature,
            status='active', facts={'companyId':'1','consumedQuantity':'0','allocations':[{
                'kind':'outbound','companyId':'1','itemId':str(material.item_id),'heldQuantity':'8'}]}, created_by_user_id='manager')
        bind_pending(owner)
        feeding.refresh_from_db()
        self.assertEqual(feeding.plan.owner_id, owner.pk)
        self.assertEqual(feeding.issue_snapshot, before)
        self.assertEqual(execution_state(feeding.task)['materialIssueState'], 'reserved')

    def test_serialized_confirmed_reservation_activates_original_feeding_source(self):
        from ..warehouse_sync.reservations.models import WarehouseReservationCommand
        from ..warehouse_sync.reservations.state import remember_owners
        from ..workshops.feeding_models import ProductionFeedingPublication
        from ..workshops.feeding_feed import payload
        order, product, material, selection = self.sales_source()
        self.contract(material)
        self.legacy_issue(order, selection)
        before = payload(ProductionFeedingPublication.objects.get())
        self.assertFalse(before['active'])
        spec = {'ownerKey':'bom:'+disposition_source(material), 'taskId':str(product.task_id),
            'productId':str(product.pk), 'splitKey':'', 'sourceSignature':material.run.source_signature}
        command = WarehouseReservationCommand.objects.create(ledger=self.ledger, task=product.task,
            status='confirmed',operation='bom-confirm',signature='serialized-confirmed-owner',
            payload={'ledgerId':str(self.ledger.pk),'companyId':'1','owners':[spec]},
            operator={'userId':'manager','actorUserId':'manager'},created_by_user_id='manager')
        fact = {**spec,'ledgerId':str(self.ledger.pk),'companyId':'1','id':'1','version':'1',
            'status':'active','consumedQuantity':'0','productionConsumptions':[],
            'allocations':[{'kind':'outbound','companyId':'1','itemId':str(material.item_id),'heldQuantity':'8'}]}
        remember_owners(command,{'owners':[fact]})
        after = payload(ProductionFeedingPublication.objects.get())
        self.assertTrue(after['active'],after)
        self.assertEqual(before['id'],after['id'])
        self.assertEqual(len(after['feedingLines']),1)
        self.assertGreater(int(after['feedingRevision']),int(before['feedingRevision']))

    def test_partial_arrival_then_actual_picking_and_report(self):
        order, product, material, selection = self.sales_source()
        _, purchase_line, _ = self.contract(material)
        self.legacy_issue(order, selection)
        feeding = ProductionFeedingTaskLine.objects.get()
        self.receipt(purchase_line, '3')
        owner = WarehouseReservationOwner.objects.create(ledger=self.ledger, task=product.task, product=product,
            owner_key='bom:'+disposition_source(material), source_signature=material.run.source_signature, status='active',
            facts={'companyId':'1','consumedQuantity':'0','productionConsumptions':[], 'allocations':[{
                'kind':'outbound','companyId':'1','itemId':str(material.item_id),'heldQuantity':'3'}]}, created_by_user_id='manager')
        bind_pending(owner)
        self.assertEqual(budget(material)['debt'], 0)
        self.assertEqual(sum((Decimal(part['quantity']) for part in budget(material)['contracts']), Decimal(0)), 0)
        self.assertEqual(execution_state(feeding.task)['materialIssueState'], 'waiting')
        self.receipt(purchase_line, '8', 2)
        owner.facts.update(consumedQuantity='2', productionConsumptions=[{
            'taskId':str(feeding.task_id), 'feedingLineId':str(feeding.pk), 'consumedQuantity':'2'}])
        owner.facts['allocations'][0]['heldQuantity'] = '6'
        owner.save(update_fields=['facts'])
        self.assertEqual(budget(material)['physical'], 8)
        from ..workshops.material_readiness import readiness
        self.assertEqual(Decimal(readiness(feeding.task)['readyQuantity']), Decimal('2.5'))
        self.api('post', f'workshops/tasks/{feeding.task_id}/reports', self.cmd(feeding.task,
            operationIndex=0, quantity='2.5', workerUserId='production'))




    def test_local_return_cannot_break_coverage_and_substitute_is_frozen_atomically(self):
        from ..purchases.models import ReturnRequest
        order, _, material, selection = self.sales_source()
        purchase, line, _ = self.contract(material,'10',days=1)
        self.legacy_issue(order, selection)
        self.receipt(line,'2',qualified='0')
        body = {'expectedVersion':str(purchase.row_version),'orderLineId':str(line.pk),
            'quantity':'1','reason':'已收货不合格','issueDescription':'隔离测试'}
        error = self.api('post',f'purchases/{purchase.pk}/returns',body,status=409)
        self.assertEqual(error['code'],'PRODUCTION_COVERAGE_IN_USE')
        self.assertFalse(ReturnRequest.objects.exists())
        self.contract(material,'2',days=2)
        self.api('post',f'purchases/{purchase.pk}/returns',body)
        feeding = ProductionFeedingTaskLine.objects.get()
        self.assertEqual(feeding.coverage_revision,2)
        self.assertEqual(sorted(feeding.issue_coverages.filter(revision=2).values_list('quantity',flat=True)),[1,7])

    def test_replacement_appends_evidence_and_preserves_original_date_and_operator(self):
        order, product, material, selection = self.sales_source(held='8')
        self.legacy_issue(order, selection)
        original = ProductionFeedingTaskLine.objects.get().issue_snapshot
        self.contract(material)
        owner = WarehouseReservationOwner.objects.get(pk=selection['ownerId'])
        owner.facts['allocations'][0]['heldQuantity'] = '0'
        owner.save(update_fields=['facts'])
        from ..workshops.coverage_records import reconcile
        reconcile(self.ctx(), product, reason='test-explicit-replacement')
        line = ProductionFeedingTaskLine.objects.get()
        self.assertEqual(line.coverage_revision, 2)
        self.assertEqual(line.issue_snapshot, original)
        self.assertEqual(list(line.issue_coverages.values_list('revision', 'source_kind')), [(1,'reservation'), (2,'contract')])
        reconcile(self.ctx(), product, reason='test-retry')
        self.assertEqual(line.issue_coverages.count(), 2)

    def test_assembly_requires_real_manufactured_component_but_accepts_future_purchased_input(self):
        order, product, material, _ = self.sales_source()
        material.parent_line = None
        material.save(update_fields=['parent_line'])
        self.contract(material)
        sheet = self.draft(product, '4')
        self.assertFalse(sheet['materialAvailability']['canIssue'])
        order.lines.update(completed_quantity=10)
        sheet = self.api('get', f"assembly/sheets/{sheet['id']}")['item']
        self.assertTrue(sheet['materialAvailability']['canIssue'], sheet['materialAvailability'])
        state = sheet['materialAvailability']
        self.api('post', f"assembly/sheets/{sheet['id']}/dispatch", {'operationId':str(uuid4()),
            'expectedVersion':sheet['version'], 'routeSignature':sheet['routeSignature'],
            'coverageSignature':state['coverageSignature'], 'arrivalDates':[{'targetId':sheet['lines'][0]['id'],'arrivalDate':self.due}],
            'feedingPlan':[{**sheet['feedingCandidates'][0], 'workshopCode':'assembly', 'totalQuantity':'8'}]
        }, status=400)  # Strict selection inputs reject untrusted presentation fields.
        candidate = sheet['feedingCandidates'][0]
        selection = {key:candidate[key] for key in ('targetId','ownerId','runLineId','sourceSignature')}
        self.api('post', f"assembly/sheets/{sheet['id']}/dispatch", {'operationId':str(uuid4()),
            'expectedVersion':sheet['version'], 'routeSignature':sheet['routeSignature'],
            'coverageSignature':state['coverageSignature'], 'arrivalDates':[{'targetId':sheet['lines'][0]['id'],'arrivalDate':self.due}],
            'feedingPlan':[{**selection,'workshopCode':'assembly','totalQuantity':'8'}]})
        self.assertEqual(ProductionFeedingTaskLine.objects.get().quantity, Decimal('3.2'))


    def test_newer_equivalent_bom_binds_pending_plan_without_rewriting_issue_snapshot(self):
        order, product, material, selection = self.sales_source()
        self.contract(material)
        self.legacy_issue(order, selection)
        before = ProductionFeedingTaskLine.objects.get().issue_snapshot
        latest = feeding_fixtures.ProductionFeedingTests.recalculate(self, order, confirmed=True)
        parent = order.disposition.bom_run_line
        parent.pk, parent.run = None, latest
        parent.save()
        material.pk, material.run, material.parent_line = None, latest, parent
        material.save()
        owner = WarehouseReservationOwner.objects.create(ledger=self.ledger, task=product.task, product=product,
            owner_key='bom:'+disposition_source(material), source_signature=latest.source_signature, status='active',
            facts={'companyId':'1','consumedQuantity':'0','allocations':[{'kind':'outbound','companyId':'1',
                'itemId':str(material.item_id),'heldQuantity':'8'}]}, created_by_user_id='manager')
        bind_pending(owner)
        feeding = ProductionFeedingTaskLine.objects.get()
        self.assertEqual(feeding.plan.owner_id, owner.pk)
        self.assertEqual(feeding.issue_snapshot, before)
        self.assertEqual(execution_state(feeding.task)['materialIssueState'], 'reserved')



    def test_legacy_assembly_batch_keeps_frozen_plan_when_next_batch_uses_contract(self):
        order, product, material, selection = self.sales_source(held='8')
        material.parent_line = None
        material.save(update_fields=['parent_line'])
        order.lines.update(completed_quantity=10)
        self.contract(material)
        first = self.draft(product,'4')
        self.api('post',f"assembly/sheets/{first['id']}/dispatch",{'operationId':str(uuid4()),
            'expectedVersion':first['version'],'routeSignature':first['routeSignature'],
            'feedingPlan':[{**selection,'targetId':first['lines'][0]['id'],'workshopCode':'assembly','totalQuantity':'8'}]})
        old = ProductionFeedingTaskLine.objects.get()
        self.assertEqual(old.issue_snapshot,{})
        second = self.draft(product,'6')
        state = second['materialAvailability']
        self.api('post',f"assembly/sheets/{second['id']}/dispatch",{'operationId':str(uuid4()),
            'expectedVersion':second['version'],'routeSignature':second['routeSignature'],
            'coverageSignature':state['coverageSignature'], 'arrivalDates':[],
            'feedingPlan':[{**selection,'targetId':second['lines'][0]['id'],'workshopCode':'assembly','totalQuantity':'8'}]})
        old.refresh_from_db()
        self.assertEqual(old.issue_snapshot,{})
        self.assertEqual(old.quantity,Decimal('3.2'))
        self.assertEqual(ProductionFeedingTaskLine.objects.exclude(pk=old.pk).get().quantity,Decimal('4.8'))

    def test_signed_assembly_six_decimal_tail_preserves_total(self):
        order, product, material, selection = self.sales_source()
        material.parent_line, material.quantity = None, Decimal('.000001')
        material.save(update_fields=['parent_line','quantity'])
        order.lines.update(completed_quantity=10)
        self.contract(material, '.000001')
        for _ in range(2):
            sheet = self.draft(product, '5')
            state = sheet['materialAvailability']
            self.api('post',f"assembly/sheets/{sheet['id']}/dispatch",{
                'operationId':str(uuid4()),'expectedVersion':sheet['version'], 'routeSignature':sheet['routeSignature'],
                'coverageSignature':state['coverageSignature'],
                'arrivalDates':[{'targetId':sheet['lines'][0]['id'],'arrivalDate':self.due}],
                'feedingPlan':[{**selection,'targetId':sheet['lines'][0]['id'],'workshopCode':'assembly','totalQuantity':'.000001'}]})
        self.assertEqual(sorted(ProductionFeedingTaskLine.objects.values_list('quantity',flat=True)),[0,Decimal('.000001')])
        self.assertEqual(sum(ProductionIssueCoverage.objects.values_list('quantity',flat=True)),Decimal('.000001'))
        from ..workshops.feeding_models import ProductionFeedingPublication
        self.assertEqual(ProductionFeedingPublication.objects.count(),1)

    def test_outsourced_component_requires_actual_return_despite_purchased_material_contract(self):
        order, product, material, _ = self.sales_source()
        material.parent_line = None
        material.save(update_fields=['parent_line'])
        parent = order.disposition.bom_run_line
        parent.source_type = 'outsource'
        parent.save(update_fields=['source_type'])
        order.disposition.action = 'outsource'
        order.disposition.save(update_fields=['action'])
        order.lines.update(completed_quantity=10)
        self.contract(material)
        sheet = self.draft(product)
        self.assertFalse(sheet['materialAvailability']['canIssue'])
        self.assertTrue(any('委外' in reason for reason in sheet['materialAvailability']['reasons']))

    def test_cancelled_consumption_never_becomes_reusable_stock(self):
        order, _, material, selection = self.sales_source(held='8')
        self.legacy_issue(order, selection)
        feeding = ProductionFeedingTaskLine.objects.get()
        owner = feeding.plan.owner
        owner.facts.update(consumedQuantity='2', productionConsumptions=[{
            'taskId':str(feeding.task_id),'feedingLineId':str(feeding.pk),'consumedQuantity':'2'}])
        owner.facts['allocations'][0]['heldQuantity'] = '6'
        owner.save(update_fields=['facts'])
        WorkshopTask.objects.filter(pk=feeding.task_id).update(status='cancelled')
        state = budget(material)
        self.assertEqual((state['committed'],state['physical'],state['reserved']),(0,6,6))
        self.assertEqual(ProductionIssueCoverage.objects.count(),1)

    def test_worker_links_real_reservation_and_appends_coverage_without_changing_issue(self):
        order, product, material, selection = self.sales_source()
        _, purchase_line, _ = self.contract(material)
        self.legacy_issue(order, selection)
        before = ProductionFeedingTaskLine.objects.get().issue_snapshot
        self.receipt(purchase_line,'8')
        fact = {'id':'real-owner','version':1,'factRevision':1,'companyId':'1','taskId':str(product.task_id),
            'productId':str(product.pk),'ownerKey':'bom:'+disposition_source(material),'status':'active',
            'sourceSignature':material.run.source_signature,'consumedQuantity':'0','productionConsumptions':[],
            'allocations':[{'kind':'outbound','companyId':'1','itemId':str(material.item_id),'heldQuantity':'8'}]}
        owner = WarehouseReservationOwner.objects.create(ledger=self.ledger,task=product.task,product=product,
            owner_key=fact['ownerKey'], source_signature=fact['sourceSignature'],remote_id='real-owner',remote_version=1,
            status='active',facts={},created_by_user_id='manager')
        from ..warehouse_sync.reservations.worker import apply_facts
        apply_facts(owner.pk,fact)
        apply_facts(owner.pk,fact)
        feeding = ProductionFeedingTaskLine.objects.get()
        self.assertEqual(feeding.plan.owner_id,owner.pk)
        self.assertEqual(feeding.coverage_revision,2)
        self.assertEqual(feeding.issue_snapshot,before)
        self.assertEqual(list(feeding.issue_coverages.values_list('source_kind',flat=True)),['contract','reservation'])
        self.assertEqual(execution_state(feeding.task)['materialIssueState'],'reserved')


    def test_malformed_consumption_cannot_become_proposed_hold_capacity(self):
        _, _, material, _ = self.sales_source(held='8')
        owner = WarehouseReservationOwner.objects.get()
        owner.facts['productionConsumptions'] = [{'consumedQuantity':'not-a-quantity'}]
        owner.save(update_fields=['facts'])
        self.assertEqual(budget(material,held_override=Decimal(8))['physical'],0)
