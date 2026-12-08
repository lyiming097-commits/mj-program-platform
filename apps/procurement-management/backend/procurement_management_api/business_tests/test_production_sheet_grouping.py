"""Grouping and entry scopes never merge or mutate production facts."""
from types import SimpleNamespace
from uuid import uuid4
from django.db import connection
from django.test.utils import CaptureQueriesContext
from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from . import test_preissue_production_sheets as fixtures
from .legacy_workshops import historical_order
from ..production.models import ProductionLine
from ..production.models import ProductionOrder
from ..bom.models import BomRun, BomRunLine, MaterialDisposition
from ..tasks.models import TaskProduct
from ..workshops.models import ProductionAllocation, WorkshopTask
from ..workshops.production_sheets import queries
from ..workshops.production_sheets.source_context import source_context


class ProductionSheetGroupingTests(WorkshopFixtures, ProcurementTests):
    payload = fixtures.PreissueProductionSheetTests.payload
    candidate_path = fixtures.PreissueProductionSheetTests.candidate_path

    def setUp(self):
        super().setUp()
        self.setup_workshops()
        self.production, self.product = self.source()
        self.order = self.product.task
        self.line = self.production.lines.get()

    def second_line(self):
        return ProductionLine.objects.create(ledger=self.ledger, order=self.production, line_no=2,
            item=self.item, item_code=self.item.code, item_name=self.item.name, unit='件',
            quantity='3.123456', created_by_user_id='manager')

    def listing(self, ids):
        return f'workshops/production-sheets?ledgerId={self.ledger.pk}&taskId={self.order.pk}&workshop=sheet&productionLineIds={ids}'

    def test_scoped_candidates_keep_exact_ids_and_return_product_context(self):
        other = self.second_line()
        result = self.api('get', self.candidate_path(productionLineIds=str(other.pk)))['item']
        self.assertEqual([row['productionLineId'] for row in result['lines']], [str(other.pk)])
        context = result['lines'][0]
        self.assertEqual(context['sourceProducts'][0]['id'], str(self.product.pk))
        self.assertEqual(context['productionOrderId'], str(self.production.pk))
        self.assertEqual(context['productionStatus'], 'draft')
        self.assertEqual(context['processName'], '工艺未确定')
        self.assertIn('customer', result)
        self.assertIn('deliveryDate', result)
        self.assertEqual(len(self.api('get', self.candidate_path(productionLineIds=f'{self.line.pk},{other.pk}'))['item']['lines']), 2)
        self.assertEqual(self.api('get', self.candidate_path(productionLineIds=str(uuid4())))['item']['lines'], [])
        self.api('get', self.candidate_path(productionLineIds='invalid'), status=400)
        self.api('get', self.candidate_path(productionLineIds=''), status=400)
        self.api('get', self.listing('invalid'), status=400)
        self.api('get', self.candidate_path(ledgerId=self.other.pk, productionLineIds=str(other.pk)), status=404)

    def test_scoped_sheets_keep_all_saved_lines_and_update_without_loss(self):
        other = self.second_line()
        lines = [{'productionLineId': str(row.pk), 'dueDate': self.due} for row in (self.line, other)]
        full = self.api('post', 'workshops/production-sheets', self.payload(lines=lines))['item']
        unrelated = self.api('post', 'workshops/production-sheets', self.payload(lines=lines[1:]))['item']
        recent = self.api('post', 'workshops/production-sheets', self.payload(lines=lines[:1]))['item']
        result = self.api('get', self.listing(self.line.pk))['items']
        self.assertEqual([row['id'] for row in result], [recent['id'], full['id']])
        self.assertNotIn(unrelated['id'], [row['id'] for row in result])
        self.assertEqual(len(result[1]['lines']), 2)
        edited = self.api('post', f"workshops/production-sheets/{full['id']}",
            self.payload(lines=lines, expectedVersion=full['version'], notes='保留其他部件'))['item']
        self.assertEqual([row['productionLineId'] for row in edited['lines']], [str(self.line.pk), str(other.pk)])
        self.assertEqual(self.api('get', self.listing(uuid4()))['items'], [])

    def test_same_component_under_two_products_keeps_exact_bom_product_identity(self):
        product = TaskProduct.objects.create(ledger=self.ledger, task=self.order, line_no=2,
            item=self.item, item_code=self.item.code, item_name='另一销售产品', unit='套',
            quantity=5, created_by_user_id='manager')
        run = BomRun.objects.create(ledger=self.ledger, task_product=product, run_no=1,
            source_signature='second-product', product_quantity=5, created_by_user_id='manager')
        bom = BomRunLine.objects.create(ledger=self.ledger, run=run, line_no=1, item=self.item,
            item_code=self.item.code, item_name=self.item.name, unit='件', quantity=3,
            source_level_path='1.2', source_type='make', suggested_action='production', created_by_user_id='manager')
        disposition = MaterialDisposition.objects.create(ledger=self.ledger, bom_run_line=bom,
            source_key=str(uuid4()), action='production', quantity=3, created_by_user_id='manager')
        order = ProductionOrder.objects.create(ledger=self.ledger, task=self.order, disposition=disposition,
            number='SC-SECOND', required_date=self.due, created_by_user_id='manager')
        second = ProductionLine.objects.create(ledger=self.ledger, order=order, item=self.item,
            item_code=self.item.code, item_name=self.item.name, unit='件', quantity=3, created_by_user_id='manager')
        rows = {row['productionLineId']: row for row in queries.candidates(self.order, 'sheet')}
        self.assertEqual(rows[str(self.line.pk)]['sourceProducts'][0]['id'], str(self.product.pk))
        self.assertEqual(rows[str(second.pk)]['sourceProducts'][0]['id'], str(product.pk))
        self.assertEqual(rows[str(second.pk)]['levelPath'], '1.2')
        self.assertEqual(rows[str(second.pk)]['sourceProducts'][0]['quantity'], '5.000000')

    def test_bulk_context_does_not_add_queries_per_line_and_never_counts_process_segments_twice(self):
        historical_order(self.production, self.product, ['sheet'])
        execution = WorkshopTask.objects.get(production_line=self.line)
        WorkshopTask.objects.create(ledger=self.ledger, workshop=execution.workshop, procurement_task=self.order,
            production_line=self.line, item_name=self.item.name, unit='件', quantity=10,
            issued_at=execution.issued_at, scheduling_mode='operation', route_segment=1, created_by_user_id='manager')
        with CaptureQueriesContext(connection) as first:
            rows = queries.candidates(self.order, 'sheet')
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['quantity'], '10.000000')
        for index in range(2, 8):
            line = ProductionLine.objects.create(ledger=self.ledger, order=self.production, line_no=index,
                item_name='另一部件', unit='件', quantity=1, created_by_user_id='manager')
            WorkshopTask.objects.create(ledger=self.ledger, workshop=execution.workshop, procurement_task=self.order,
                production_line=line, item_name='另一部件', unit='件', quantity=1, issued_at=execution.issued_at,
                scheduling_mode='operation', created_by_user_id='manager')
        with CaptureQueriesContext(connection) as many:
            rows = queries.candidates(self.order, 'sheet')
        self.assertEqual(len(rows), 7)
        self.assertEqual(len(first), len(many))
        self.assertEqual(queries.candidates(self.order, 'wood'), [])

    def test_legacy_missing_bom_link_uses_only_real_allocations_or_unlinked_group(self):
        historical_order(self.production, self.product, ['sheet'])
        execution = WorkshopTask.objects.get(production_line=self.line)
        second_product = TaskProduct.objects.create(ledger=self.ledger, task=self.order, line_no=2,
            item_name='第二产品', unit='套', quantity=3, created_by_user_id='manager')
        ProductionAllocation.objects.create(ledger=self.ledger, workshop_task=execution,
            task_product=second_product, quantity=3, created_by_user_id='manager')
        # Represent a legacy source with no BOM relationship without damaging the test database.
        line = SimpleNamespace(pk=self.line.pk, ledger_id=self.ledger.pk,
            order=SimpleNamespace(pk=self.production.pk, task_id=self.order.pk, disposition_id=None, status='issued'))
        line.sheet_executions = list(WorkshopTask.objects.filter(pk=execution.pk).select_related('workshop').prefetch_related('allocations__task_product'))
        self.assertEqual(len(source_context(line, 'sheet')['sourceProducts']), 2)
        self.assertEqual(source_context(line, 'wood')['sourceProducts'], [])
        line.sheet_executions = []
        self.assertEqual(source_context(line, 'sheet')['sourceProducts'], [])
