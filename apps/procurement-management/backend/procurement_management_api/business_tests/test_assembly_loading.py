"""Assembly compilation reads stay independent of material-status calculation."""
from decimal import Decimal
from datetime import timedelta
from unittest.mock import patch

from django.db import connection
from django.test.utils import CaptureQueriesContext

from .base import ProcurementTests
from .test_production_contract_coverage import CoverageFixtures
from ..assembly.models import AssemblyTarget
from ..assembly.kitting import ready_quantity
from ..assembly.materials import arrival_preview
from ..assembly.read_model import candidates
from ..bom.models import BomRunLine
from ..production.read_scope import production_read_scope
from ..purchases.models import PurchaseOrder
from ..tasks.models import TaskProduct


class AssemblyLoadingTests(CoverageFixtures, ProcurementTests):
    def inputs(self, count=1):
        order, product = self.source()
        for source in product.source_allocations.all():
            source.document.kind = 'sales'
            source.document.save(update_fields=['kind'])
        run = order.disposition.bom_run_line.run
        lines = [BomRunLine.objects.create(ledger=self.ledger, run=run, line_no=i+2,
            source_level_path=f'input.{i}', item=self.item, item_code=self.item.code,
            item_name=f'装配直接用料 {i}', unit='件', quantity=8, source_type='buy', created_by_user_id='manager')
            for i in range(count)]
        return product, run, lines

    def basic(self, product, extra='', **kwargs):
        return self.api('get', f'assembly/targets?taskId={product.task_id}&includeMaterialStatus=false{extra}', **kwargs)

    def status(self, product, extra='', **kwargs):
        return self.api('get', f'assembly/targets/status?taskId={product.task_id}&taskProductId={product.pk}{extra}', **kwargs)

    def test_light_read_never_computes_material_status_or_creates_targets(self):
        product, _, _ = self.inputs()
        before = AssemblyTarget.objects.count()
        with (patch('procurement_management_api.assembly.kitting.ready_quantity', side_effect=AssertionError('heavy kit')),
              patch('procurement_management_api.assembly.materials.arrival_preview', side_effect=AssertionError('heavy arrival'))):
            row = self.basic(product)['items'][0]
        self.assertEqual(row['id'], str(product.pk))
        target = row['targets'][0]
        self.assertIsNone(target['readyQuantity'])
        self.assertEqual(target['materialStatus'], 'not_loaded')
        self.assertEqual(Decimal(target['available']), 10)
        self.assertEqual(AssemblyTarget.objects.count(), before)
        self.api('get', 'assembly/targets?includeMaterialStatus=false', status=400)

    def test_status_matches_original_calculation_without_writes_or_inventory_http(self):
        product, _, lines = self.inputs(4)
        for line in lines:
            self.contract(line, '8')
        target = AssemblyTarget(task_product=product, split_key='', required_quantity=product.quantity, unit=product.unit)
        expected_ready, expected_reasons = ready_quantity(target)
        expected_arrival = arrival_preview(target, product.quantity)
        with patch('procurement_management_api.warehouse_sync.live_inventory.read_inventory', side_effect=AssertionError('warehouse HTTP')):
            actual = self.status(product)['item']
            legacy = self.api('get', f'assembly/targets?taskId={product.task_id}')['items'][0]['targets'][0]
        self.assertEqual(actual['materialStatus'], 'complete')
        self.assertEqual(actual['readyQuantity'], str(expected_ready))
        self.assertEqual(actual['readyReasons'], expected_reasons)
        self.assertEqual({k: legacy[k] for k in expected_arrival}, expected_arrival)
        for key in ('arrivalDate', 'arrivalState'):
            self.assertEqual(actual[key], expected_arrival[key])
        self.assertEqual(actual['bomRunId'], str(lines[0].run_id))
        self.assertIn('computedAt', actual)
        self.assertFalse(AssemblyTarget.objects.exists())

    def test_candidates_filter_before_stable_pagination_and_project_only_current_page(self):
        product, _, _ = self.inputs()
        for i in range(2, 8):
            TaskProduct.objects.create(ledger=self.ledger, task=product.task, line_no=i, item=self.item,
                item_name=f'产品 {i}', unit='件', quantity=10, supply='buy' if i % 2 == 0 else 'make', created_by_user_id='manager')
        first = self.basic(product, '&pageSize=2&page=1')
        second = self.basic(product, '&pageSize=2&page=2')
        self.assertEqual(first['total'], 4)
        ids = [row['id'] for row in first['items'] + second['items']]
        self.assertEqual(len(set(ids)), 4)
        self.assertEqual(ids, list(map(str, TaskProduct.objects.filter(task=product.task, supply='make').order_by('line_no', 'id').values_list('pk', flat=True))))
        self.assertEqual(ids, [row['id'] for row in self.basic(product, '&pageSize=100')['items']])
        with patch('procurement_management_api.assembly.read_model.project', wraps=__import__(
                'procurement_management_api.assembly.read_model', fromlist=['project']).project) as project:
            self.basic(product, '&pageSize=2&page=2')
        self.assertEqual(project.call_count, 2)

    def test_status_requires_same_authorized_order_product_and_split(self):
        product, _, _ = self.inputs()
        other, _, _ = self.inputs()
        self.api('get', f'assembly/targets/status?taskId={other.task_id}&taskProductId={product.pk}', status=404)
        self.status(product, '&ledgerId='+str(self.other.pk), status=404)
        self.status(product, '&splitKey=missing', status=404)
        self.assertEqual(self.basic(product, user='outsider')['items'], [])
        self.status(product, user='outsider', status=404)
        self.basic(product, user='buyer', actor='manager', system_admin=True)

    def test_missing_bom_is_explicit_unknown_and_never_zero(self):
        product, run, _ = self.inputs()
        run.confirmed_at = None
        run.save(update_fields=['confirmed_at'])
        item = self.status(product)['item']
        self.assertEqual(item['materialStatus'], 'unavailable')
        self.assertIsNone(item['readyQuantity'])
        self.assertIsNone(item['bomRunId'])
        self.assertEqual(item['arrivalState'], 'unknown')
        self.assertEqual(self.basic(product)['total'], 1)

    def test_material_count_does_not_add_queries_or_repeat_contract_reads(self):
        product, run, lines = self.inputs(5)
        purchase, _, _ = self.contract(lines[0], '8')
        with CaptureQueriesContext(connection) as first:
            self.status(product)
        for i in range(5, 47):
            BomRunLine.objects.create(ledger=self.ledger, run=run, line_no=i+2, source_level_path=f'input.{i}',
                item=self.item, item_code=self.item.code, item_name=f'装配直接用料 {i}', unit='件', quantity=8,
                source_type='buy', created_by_user_id='manager')
        with CaptureQueriesContext(connection) as second:
            self.status(product)
        self.assertLessEqual(len(second), len(first)+2, (len(first), len(second)))
        allocations = [q['sql'] for q in second if 'FROM "purchase_allocations"' in q['sql'] and 'INNER JOIN "material_dispositions"' in q['sql']]
        self.assertEqual(len(allocations), 1)
        self.assertNotIn('bom_source_snapshot', allocations[0].split(' FROM ')[0])
    def test_material_cache_does_not_survive_a_request(self):
        product, _, lines = self.inputs()
        purchase, _, _ = self.contract(lines[0], '8')
        before = self.status(product)['item']
        PurchaseOrder.objects.filter(pk=purchase.pk).update(status='cancelled')
        after = self.status(product)['item']
        self.assertIsNotNone(before['arrivalDate'])
        self.assertIsNone(after['arrivalDate'])

    def test_batched_contracts_keep_path_history_feedback_and_forecast_semantics(self):
        from django.utils import timezone
        from ..purchases.models import ArrivalFollowup
        from ..warehouse.models import WarehouseFeedback
        from ..workshops.contract_coverage import contract_sources
        from ..bom.models import BomRun
        product, run, lines = self.inputs(3)
        purchases = [self.contract(line, '8') for line in lines]
        order, purchase, allocation = purchases[0]
        WarehouseFeedback.objects.create(ledger=self.ledger, order_line=purchase,
            source_app='warehouse-management', external_id='read-fixture', source_revision=1,
            received_quantity=3, inspected_quantity=3, qualified_quantity=2, abnormal_quantity=1,
            status='partial', as_of=timezone.now(), created_by_user_id='test')
        ArrivalFollowup.objects.create(ledger=self.ledger, order=order, order_line=purchase,
            expected_arrival_date=timezone.localdate()+timedelta(days=9), created_by_user_id='test')
        # An equivalent historical BOM path may supply this version; an unrelated
        # path of the same item may not. Preserve exact contract evidence.
        historical = BomRun.objects.create(ledger=self.ledger, task_product=product, run_no=2,
            source_signature='historical-equivalent', product_quantity=run.product_quantity,
            confirmed_at=timezone.now(), created_by_user_id='test')
        old_line = BomRunLine.objects.create(ledger=self.ledger, run=historical, line_no=2,
            source_level_path=lines[0].source_level_path, item=self.item, item_code=self.item.code,
            item_name=lines[0].item_name, unit='件', quantity=8, source_type='buy', created_by_user_id='test')
        for line in [*lines, old_line]:
            expected = contract_sources(line)
            with production_read_scope():
                actual = contract_sources(line)
            self.assertEqual(actual, expected)
        with production_read_scope():
            result = contract_sources(lines[0])
            self.assertEqual(result[0]['receivedQuantity'], '3.000000')
            self.assertEqual(Decimal(result[0]['quantity']), 5)
            self.assertEqual(result[0]['followupId'], str(ArrivalFollowup.objects.get().pk))
        order.note = '合同内容已变化，旧签名不再有效'
        order.save(update_fields=['note'])
        with production_read_scope():
            self.assertEqual(contract_sources(lines[0]), [])

    def test_no_eligible_candidates_keeps_legacy_empty_response(self):
        product, _, _ = self.inputs()
        TaskProduct.objects.filter(pk=product.pk).update(supply='buy')
        self.assertEqual(self.basic(product)['items'], [])
        self.assertEqual(self.api('get', f'assembly/targets?taskId={product.task_id}')['items'], [])
        self.status(product, status=404)

    def test_prepared_quota_matches_fresh_facts_for_partial_claims_and_manual_completion(self):
        from ..assembly.models import AssemblySheet, AssemblySheetLine
        from ..assembly.services import totals
        product, _, _ = self.inputs()
        target = AssemblyTarget.objects.create(ledger=self.ledger, task_product=product, name='目标', unit='件',
            required_quantity=10, completed_before_first_issue=1, manual_completed_quantity=2, created_by_user_id='manager')
        sheet = AssemblySheet.objects.create(ledger=self.ledger, task=product.task, number='ASSEMBLY-QUOTA',
            document_date=self.due, task_type='standard', created_by_user_id='manager')
        line = AssemblySheetLine.objects.create(ledger=self.ledger, sheet=sheet, target=target, quantity=3, due_date=self.due, created_by_user_id='manager')
        # Issued legacy sheets retain the same quota after batching.
        sheet.status = 'issued'; sheet.save(update_fields=['status'])
        expected = totals(AssemblyTarget.objects.get(pk=target.pk))
        with production_read_scope():
            prepared = candidates(TaskProduct.objects.filter(pk=product.pk))[0]._read_candidate_targets[0]
            self.assertEqual(totals(prepared), expected)
        self.assertEqual(Decimal(expected['available']), 6)
