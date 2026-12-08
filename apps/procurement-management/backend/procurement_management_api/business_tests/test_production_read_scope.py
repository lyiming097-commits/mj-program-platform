from unittest.mock import patch
from uuid import uuid4

from django.db import connection
from django.test.utils import CaptureQueriesContext

from .base import ProcurementTests
from .test_production_contract_coverage import CoverageFixtures
from ..production.models import ProductionOrder, ProductionLine
from ..production.read_scope import production_read_scope
from ..bom.models import BomRunLine, MaterialDisposition
from ..workshops import contract_coverage
from ..purchases.models import PurchaseOrder


def coverage(order):
    from ..bom.material_requirements import production_inputs
    run, source, inputs = production_inputs(order)
    return contract_coverage.evaluate([(output.pk, line, line.quantity * output.quantity / source.quantity)
        for output in order.lines.all() for line in inputs])


class ProductionReadScopeTests(CoverageFixtures, ProcurementTests):
    def test_page_reuses_bom_and_coverage_without_consuming_other_orders_pools(self):
        order, product, material, selection = self.sales_source()
        self.contract(material, '100')
        root = order.disposition.bom_run_line
        for i in range(2, 9):
            source = BomRunLine.objects.create(ledger=self.ledger, run=root.run, line_no=i * 2,
                source_level_path=f'{i}', item=self.item, item_code=self.item.code,
                item_name=f'自制件 {i}', unit='件', quantity=10, source_type='make', created_by_user_id='manager')
            BomRunLine.objects.create(ledger=self.ledger, run=root.run, parent_line=source, line_no=i * 2 + 1,
                source_level_path=f'{i}.1', item=self.item, item_code=self.item.code,
                item_name=f'原料 {i}', unit='件', quantity=8, source_type='buy', created_by_user_id='manager')
            disposition = MaterialDisposition.objects.create(ledger=self.ledger, bom_run_line=source,
                source_key=str(uuid4()), action='production', quantity=10, created_by_user_id='manager')
            extra = ProductionOrder.objects.create(ledger=self.ledger, disposition=disposition, task=product.task,
                number=str(uuid4()), required_date=self.due, created_by_user_id='manager')
            ProductionLine.objects.create(ledger=self.ledger, order=extra, item=self.item,
                item_name=self.item.name, unit='件', quantity=10, created_by_user_id='manager')
        # Execution preparation was retired from the procurement list API.
        # Exercise its shared calculation directly, as assembly GET still does.
        orders = list(ProductionOrder.objects.filter(task=product.task).order_by('pk'))
        with CaptureQueriesContext(connection) as captured, production_read_scope():
            page = [coverage(row) for row in orders]
        confirmed = [q['sql'] for q in captured if 'FROM "bom_runs"' in q['sql'] and 'LIMIT 1' in q['sql']]
        self.assertEqual(len(confirmed), 1, '同产品已确认 BOM 每请求只读一次')
        self.assertNotIn('bom_source_snapshot', confirmed[0].split(' FROM ')[0])
        for order_row, row in zip(orders, page):
            self.assertEqual(row, coverage(order_row))
        line = ProductionLine.objects.get(order=order)
        # Two independent evaluations must each see the original quantity pool.
        with production_read_scope(), patch.object(contract_coverage, '_budget', wraps=contract_coverage._budget) as read:
            first = coverage(order)
            second = coverage(order)
        self.assertEqual(first, second)
        self.assertEqual(read.call_count, 1)
        self.assertEqual(first['materials'][0]['targetId'], str(line.pk))

    def test_cache_never_survives_request_or_applies_to_commands(self):
        order, product, material, _ = self.sales_source()
        purchase, purchase_line, _ = self.contract(material, '8')
        with production_read_scope():
            first = coverage(order)
        self.assertTrue(first['canIssue'])
        PurchaseOrder.objects.filter(pk=purchase.pk).update(status='cancelled')
        with production_read_scope():
            second = coverage(order)
        self.assertFalse(second['canIssue'])
        with patch.object(contract_coverage, '_budget', wraps=contract_coverage._budget) as read:
            contract_coverage.budget(material)
            contract_coverage.budget(material)
        self.assertEqual(read.call_count, 2, '写命令及其他非 GET 作用域不得复用展示缓存')
