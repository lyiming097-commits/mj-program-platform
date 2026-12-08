"""Merged component purchases must never become finished-product supply."""
from decimal import Decimal
from uuid import uuid4

from django.test import TransactionTestCase
from django.utils import timezone

from .base import ProcurementMixin, ProcurementTests
from .test_parts_planning import PartsPlanningFixtures
from ..assembly.requirements import target_requirement
from ..purchases.models import PurchaseAllocation, PurchaseOrder, PurchaseOrderLine
from ..purchases.prepurchase_models import PrePurchase
from ..tasks.completion_read_model import prepare_task_progress
from ..tasks.flow_preparation import preparation_summary
from ..tasks.models import TaskProduct
from ..warehouse.models import WarehouseFeedback


class ComponentPurchaseScopeTests(PartsPlanningFixtures, ProcurementMixin, TransactionTestCase):
    def register(self, *, extra='0'):
        task = self.received_task()
        run = self.preview(task)
        self.save(task, run, data=self.payload(task, run, extra=extra, supplier=False))
        return PrePurchase.objects.get(task_id=task['id'])

    def make(self, sources):
        data = {'ledgerId': str(self.ledger.pk), 'operationId': str(uuid4()),
            'supplierProfileId': str(self.profile.pk), 'buyerUserId': 'buyer', 'items': [
                {'prePurchaseId': str(row.pk), 'expectedVersion': row.row_version,
                 'quantity': str(row.task_quantity + row.extra_quantity),
                 'unitPrice': '3.5', 'requiredDate': self.due} for row in sources]}
        preview = self.api('post', 'purchases/making/preview', data, user='buyer')['item']
        self.api('post', 'purchases/making/confirm',
                 {**data, 'previewSignature': preview['signature']}, user='buyer')
        return PurchaseOrder.objects.get()

    def assert_scope(self, source, *, kit):
        product = TaskProduct.objects.get(pk=source.task_product_id)
        before = target_requirement(product)
        self.assertTrue(before['required'])
        self.assertEqual(before['requiredQuantity'], Decimal(10))
        self.assertEqual(before['skippedQuantity'], 0)
        self.assertEqual(preparation_summary(product)['kitRatio'], Decimal(kit))
        prepared = prepare_task_progress(product.task)[0]
        self.assertEqual(target_requirement(prepared), before,
                         'Direct and batched reads must agree about component sources')
        self.assertEqual(preparation_summary(prepared)['kitRatio'], Decimal(kit))
        path = f'tasks/{product.task_id}/execution-detail'
        full = self.api('get', path)['item']['taskFlow']
        scoped = self.api('get', path, {'projection': 'preparation',
            'productId': str(product.pk), 'splitKey': ''})['item']['taskFlow']
        for flow in (full, scoped):
            requirement = flow['products'][0]['assemblyRequirement']
            self.assertTrue(requirement['required'])
            self.assertEqual(Decimal(requirement['requiredQuantity']), Decimal(10))
            node = next(row for row in flow['nodes'] if row['id'] == 'assembly')
            self.assertEqual(node['status'], 'pending')
            self.assertEqual(node['percent'], 0)

    def test_multi_order_component_merge_and_extra_stock_do_not_skip_assembly(self):
        a, b = self.register(extra='2'), self.register(extra='2')
        order = self.make([a, b])
        self.assertEqual(order.lines.count(), 1)
        self.assertIsNone(order.lines.get().disposition_id)
        self.assertTrue(all(row.disposition_id and row.pre_purchase_id
                            for row in order.allocations.all()))
        for source in (a, b):
            self.assert_scope(source, kit='0')
        rows = self.api('post', 'workbench/query', {})['items']
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row['assemblyProgress'] != '无需装配' for row in rows))

    def test_component_receipts_count_once_as_materials_and_keep_assembly_required(self):
        a, b = self.register(), self.register()
        order = self.make([a, b])
        # Frozen dates tie, so force the documented registration-time order.
        a_alloc = order.allocations.get(pre_purchase=a)
        b_alloc = order.allocations.get(pre_purchase=b)
        self.assertLess(a_alloc.source_registered_at, b_alloc.source_registered_at)
        WarehouseFeedback.objects.create(ledger=self.ledger, order_line=order.lines.get(),
            kind='purchase_receipt', source_revision=1, received_quantity=12,
            inspected_quantity=12, qualified_quantity=12, abnormal_quantity=0,
            as_of=timezone.now(), created_by_user_id='test')
        self.assert_scope(a, kit='1')
        self.assert_scope(b, kit='.2')


class FinishedPurchaseScopeTests(ProcurementTests):
    def setUp(self):
        super().setUp()
        task = self.received_task()
        self.product = TaskProduct.objects.get(task_id=task['id'])
        self.product.supply = 'make'
        self.product.save(update_fields=['supply'])

    def allocation(self, quantity, *, extra='0', status='draft', kind='purchase'):
        product = self.product
        order = PurchaseOrder.objects.create(ledger=self.ledger, number=str(uuid4()),
            status=status, kind=kind, created_by_user_id='test')
        line = PurchaseOrderLine.objects.create(ledger=self.ledger, order=order,
            line_no=1, item=product.item, item_code=product.item_code,
            item_name=product.item_name, unit=product.unit,
            quantity=Decimal(quantity) + Decimal(extra), extra_stock_quantity=extra,
            created_by_user_id='test')
        if Decimal(quantity):
            PurchaseAllocation.objects.create(ledger=self.ledger, task=product.task,
                task_product=product, order=order, order_line=line, quantity=quantity,
                created_by_user_id='test')
        if Decimal(extra):
            PurchaseAllocation.objects.create(ledger=self.ledger, task=product.task,
                task_product=product, order=order, order_line=line, quantity=extra,
                allocation_kind='extra_stock', created_by_user_id='test')
        return line

    def assert_required(self, quantity):
        direct = target_requirement(self.product)
        self.assertEqual(direct['requiredQuantity'], Decimal(quantity))
        prepared = prepare_task_progress(self.product.task)[0]
        self.assertEqual(target_requirement(prepared), direct)

    def test_extra_stock_does_not_replace_the_orders_assembly_demand(self):
        self.allocation('4', extra='6')
        self.assert_required('6')

    def test_only_extra_stock_leaves_the_full_assembly_demand(self):
        self.allocation('0', extra='10')
        self.assert_required('10')

    def test_full_finished_purchase_still_skips_assembly(self):
        self.allocation('10')
        self.assert_required('0')
        self.assertTrue(target_requirement(self.product)['skipped'])

    def test_cancelled_merged_and_outsourcing_do_not_count_as_finished_goods(self):
        self.allocation('10', status='cancelled')
        self.allocation('10', status='merged')
        self.allocation('10', kind='outsource')
        self.assert_required('10')

    def test_extra_stock_receipts_do_not_inflate_task_kit_progress(self):
        line = self.allocation('4', extra='6', status='ordered')
        WarehouseFeedback.objects.create(ledger=self.ledger, order_line=line,
            kind='purchase_receipt', source_revision=1, received_quantity=10,
            inspected_quantity=10, qualified_quantity=10, abnormal_quantity=0,
            as_of=timezone.now(), created_by_user_id='test')
        self.assertEqual(preparation_summary(self.product)['kitRatio'], Decimal('.4'))
        from ..tasks.direct_purchase_progress import product_facts
        self.assertEqual(product_facts(self.product)['postedQuantity'], Decimal(4))
        prepared = prepare_task_progress(self.product.task)[0]
        self.assertEqual(preparation_summary(prepared)['kitRatio'], Decimal('.4'))
        self.assertEqual(product_facts(prepared)['postedQuantity'], Decimal(4))

    def test_cancelled_receipts_are_excluded_from_direct_and_batched_readiness(self):
        line = self.allocation('10', status='cancelled')
        WarehouseFeedback.objects.create(ledger=self.ledger, order_line=line,
            kind='purchase_receipt', source_revision=1, received_quantity=10,
            inspected_quantity=10, qualified_quantity=10, abnormal_quantity=0,
            as_of=timezone.now(), created_by_user_id='test')
        self.assertEqual(preparation_summary(self.product)['kitRatio'], 0)
        prepared = prepare_task_progress(self.product.task)[0]
        self.assertEqual(preparation_summary(prepared)['kitRatio'], 0)
