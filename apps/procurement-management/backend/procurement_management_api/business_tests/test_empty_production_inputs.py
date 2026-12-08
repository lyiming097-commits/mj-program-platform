"""A confirmed self-made leaf may execute without invented raw-material facts."""
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from .base import ProcurementTests
from .legacy_workshops import historical_order
from . import test_assembly as assembly_fixtures
from . import test_production_feeding as feeding_fixtures
from .test_workshops import WorkshopFixtures
from ..bom.models import BomRun, BomRunLine
from ..warehouse_sync.reservations.models import WarehouseReservationOwner
from ..workshops.feeding_models import ProductionFeedingPlan, ProductionFeedingPublication
from ..workshops.material_readiness import readiness
from ..workshops.models import WorkshopTask


class EmptyProductionInputsTests(WorkshopFixtures, ProcurementTests):
    issue_body = feeding_fixtures.ProductionFeedingTests.issue_body
    material = feeding_fixtures.ProductionFeedingTests.material
    draft = assembly_fixtures.AssemblyTests.draft
    dispatch = assembly_fixtures.AssemblyTests.dispatch

    def setUp(self):
        super().setUp()
        self.setup_workshops()

    def unrelated_input(self, order, product):
        selection = self.material(order, product)
        # This is an assembly input beside the self-made object, not its raw input.
        BomRunLine.objects.filter(pk=selection['runLineId']).update(parent_line=None)
        owner = WarehouseReservationOwner.objects.get(pk=selection['ownerId'])
        owner.facts['allocations'][0]['heldQuantity'] = '0'
        owner.save(update_fields=['facts'])
        return owner

    def issued(self, order, codes=('sheet_cut', 'sheet_weld', 'wood')):
        response = self.issue_via_sheet(order.pk, self.issue_body(order, codes))['item']
        return [WorkshopTask.objects.get(pk=pk) for pk in response['taskIds']]

    def assert_no_feeding(self):
        self.assertFalse(ProductionFeedingPlan.objects.exists())
        self.assertFalse(ProductionFeedingPublication.objects.exists())

    def report_all(self, task):
        for index in range(len(task.operations)):
            self.task_command(task, 'reports', operationIndex=index, workerUserId='production')

    def test_empty_inputs_allow_issue_and_replay_without_material_records(self):
        order, _ = self.source()
        detail = self.api('get', f'production-tasks/{order.pk}')['item']
        self.assertEqual(detail['materialAvailability'], {'canIssue': True, 'reasons': [], 'materials': []})
        self.assertEqual(detail['feedingCandidates'], [])
        data = self.issue_body(order)
        result = self.issue_via_sheet(order.pk, data)['item']
        self.assertEqual(self.issue_via_sheet(order.pk, data)['item'], result)
        task = WorkshopTask.objects.get(pk=result['taskIds'][0])
        state = self.api('get', f'workshops/tasks/{task.pk}')['item']['materialReadiness']
        self.assertFalse(state['required'])
        self.assertEqual(state['state'], 'not_required')
        self.assertEqual(Decimal(state['readyQuantity']), task.quantity)
        self.assert_no_feeding()
        self.assertFalse(WarehouseReservationOwner.objects.exists())

    def test_unrelated_material_does_not_block_operations_or_handoff(self):
        order, product = self.source()
        owner = self.unrelated_input(order, product)
        original_facts = owner.facts.copy()
        tasks = self.issued(order)
        self.assertEqual(len(tasks), 2)
        first, successor = tasks
        # Empty material requirements still respect operation and predecessor limits.
        self.api('post', f'workshops/tasks/{first.pk}/reports',
            self.cmd(first, operationIndex=1, quantity='1', workerUserId='production'), status=409)
        self.api('post', f'workshops/tasks/{successor.pk}/reports',
            self.cmd(successor, operationIndex=0, quantity='1', workerUserId='production'), status=409)
        self.report_all(first)
        self.api('post', f'workshops/tasks/{successor.pk}/reports',
            self.cmd(successor, operationIndex=0, quantity='1', workerUserId='production'), status=409)
        self.task_command(first, 'handoffs', decision='accept', recipientUserId='production')
        self.report_all(successor)
        self.task_command(successor, 'handoffs', decision='accept', recipientUserId='production')
        self.assertEqual(successor.handed_quantity, Decimal(10))
        self.assertEqual(successor.status, 'handed_off')
        owner.refresh_from_db()
        self.assertEqual(owner.facts, original_facts)
        self.assert_no_feeding()

    def test_historical_leaf_can_report_without_rebuilding_its_task(self):
        order, product = self.source()
        self.unrelated_input(order, product)
        result = historical_order(order, product, ['sheet'])
        task = WorkshopTask.objects.get(pk=result['taskIds'][0])
        self.assertEqual(readiness(task)['state'], 'not_required')
        self.report_all(task)
        self.task_command(task, 'handoffs', decision='accept', recipientUserId='production')
        self.assertEqual(task.handed_quantity, 10)
        self.assert_no_feeding()

    def invalidate_source(self, order, mode):
        source = order.disposition.bom_run_line
        run = source.run
        if mode == 'unconfirmed':
            run.confirmed_at = None
            run.save(update_fields=['confirmed_at'])
        elif mode == 'missing_bom':
            run.missing_bom = True
            run.save(update_fields=['missing_bom'])
        elif mode == 'missing_source':
            BomRun.objects.create(ledger=self.ledger, task_product=run.task_product, run_no=2,
                source_signature='new', product_quantity=10, confirmed_at=timezone.now(), created_by_user_id='manager')
        else:
            source.source_type = 'buy'
            source.save(update_fields=['source_type'])

    def test_invalid_execution_basis_still_blocks_issue(self):
        for mode in ('unconfirmed', 'missing_bom', 'missing_source', 'not_self_made'):
            with self.subTest(mode=mode):
                order, _ = self.source()
                data = self.issue_body(order)
                self.invalidate_source(order, mode)
                result = self.issue_via_sheet(order.pk, data, status=409)
                self.assertEqual(result['code'], 'PRODUCTION_MATERIALS_NOT_READY')
                self.assertFalse(WorkshopTask.objects.filter(production_line__order=order).exists())

    def test_invalid_execution_basis_still_blocks_historical_reporting(self):
        for mode in ('unconfirmed', 'missing_bom', 'missing_source', 'not_self_made'):
            with self.subTest(mode=mode):
                order, product = self.source()
                result = historical_order(order, product, ['sheet'])
                task = WorkshopTask.objects.get(pk=result['taskIds'][0])
                self.invalidate_source(order, mode)
                response = self.api('post', f'workshops/tasks/{task.pk}/reports',
                    self.cmd(task, operationIndex=0, quantity='1', workerUserId='production'), status=409)
                self.assertEqual(response['code'], 'MATERIAL_NOT_READY')
                self.assertFalse(task.reports.exists())

    def test_invalid_source_quantity_cannot_be_persisted(self):
        order, _ = self.source()
        for quantity in (0, -1):
            with self.subTest(quantity=quantity), self.assertRaises(IntegrityError), transaction.atomic():
                BomRunLine.objects.filter(pk=order.disposition.bom_run_line_id).update(quantity=quantity)

    def test_existing_feeding_remains_enforced_when_new_bom_has_no_inputs(self):
        order, product = self.source()
        selection = self.material(order, product)
        result = self.issue_via_sheet(order.pk,
            self.issue_body(order, feedingPlan=[selection]))['item']
        task = WorkshopTask.objects.get(pk=result['taskIds'][0])
        original = order.disposition.bom_run_line
        run = BomRun.objects.create(ledger=self.ledger, task_product=product, run_no=2,
            source_signature='empty-inputs', product_quantity=10, confirmed_at=timezone.now(), created_by_user_id='manager')
        BomRunLine.objects.create(ledger=self.ledger, run=run, line_no=1, item=original.item,
            item_name=original.item_name, unit=original.unit, quantity=10, source_type='make', created_by_user_id='manager')
        response = self.api('post', f'workshops/tasks/{task.pk}/reports',
            self.cmd(task, operationIndex=0, quantity='1', workerUserId='production'), status=409)
        self.assertEqual(response['code'], 'MATERIAL_NOT_READY')
        self.assertEqual(ProductionFeedingPlan.objects.count(), 1)

    def test_assembly_waits_for_real_completion_and_handoff(self):
        order, product = self.source()
        part = self.issued(order, ('wood',))[0]
        sheet = self.draft(product)
        self.assertFalse(sheet['materialAvailability']['canIssue'])
        self.assertEqual(self.dispatch(sheet, status=409)['code'], 'ASSEMBLY_MATERIALS_NOT_READY')
        self.report_all(part)
        self.assertEqual(self.dispatch(sheet, status=409)['code'], 'ASSEMBLY_MATERIALS_NOT_READY')
        self.assertFalse(WorkshopTask.objects.filter(assembly_line__isnull=False).exists())
        self.task_command(part, 'handoffs', decision='accept', recipientUserId='production')
        self.dispatch(sheet)
        assembly = WorkshopTask.objects.get(assembly_line__sheet_id=sheet['id'])
        self.assertEqual(assembly.completed_quantity, 0)
        self.assertEqual(assembly.handed_quantity, 0)
        self.assert_no_feeding()
