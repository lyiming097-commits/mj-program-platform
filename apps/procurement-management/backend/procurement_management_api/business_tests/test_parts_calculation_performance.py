"""Large BOM regression: query payload, query growth and locked final validation."""
import json
from decimal import Decimal
from time import monotonic
from unittest.mock import patch

from django.db import connection
from django.test.utils import CaptureQueriesContext

from .base import ProcurementTests
from .test_parts_planning import PartsPlanningFixtures
from ..bom.models import BomRun
from ..inventory.models import WarehouseInventoryFact
from ..purchases.models import PurchaseOrderLine
from ..purchases.prepurchase_models import PrePurchase
from ..tasks.parts_planning import inventory_plan
from ..tasks import outsourcing_confirmation
from ..warehouse_sync.live_inventory import read_inventory, apply_inventory_read


class PartsCalculationPerformanceTests(PartsPlanningFixtures, ProcurementTests):
    def large_bom(self):
        # Comparable to the observed 240-node BOM / ~446KB source snapshot. One
        # outsourced component also exercises the two allocation projections.
        template = {**self.tree[0], 'materialSpec': '测试长规格' * 100}
        self.tree = [{**template, 'id': 9001 + index,
            'supplyType': '委外' if index == 0 else '外购'} for index in range(240)]
        task = self.received_task()
        started = monotonic()
        with CaptureQueriesContext(connection) as queries:
            result = self.preview(task)
        print(json.dumps({'parts_perf': 'preview_240', 'seconds': round(monotonic()-started, 4),
                          'queries': len(queries)}))
        self.assertEqual(len(result['lines']), 240)
        self.assertGreater(len(json.dumps(BomRun.objects.get(pk=result['id']).bom_source_snapshot).encode()), 400000)
        self.assertLess(len(queries), 160, '生成 BOM 不应逐节点读取库存或写入单独明细')
        return task, result

    def read_basis(self, model):
        read = read_inventory(model.ledger_id, [self.item.pk])
        apply_inventory_read(read)
        return read

    def test_240_node_inventory_has_bounded_queries_and_no_repeated_bom_snapshot(self):
        _, result = self.large_bom()
        model = BomRun.objects.get(pk=result['id'])
        read = self.read_basis(model)
        started = monotonic()
        with CaptureQueriesContext(connection) as queries:
            inventory = inventory_plan(model, model.product_quantity, read)
        print(json.dumps({'parts_perf': 'inventory_240', 'seconds': round(monotonic()-started, 4),
                          'queries': len(queries)}))
        self.assertEqual(len(inventory['rows']), 240)
        self.assertLess(len(queries), 30, '查询数量不能按 240 条物料逐条增长')
        self.assertFalse(any('bom_source_snapshot' in row['sql'] for row in queries),
                         '库存计划仅读取 BOM 明细，不应为每条明细重复传输整份来源快照')

    def test_single_part_save_rechecks_locked_facts_and_stays_bounded_on_large_bom(self):
        task, result = self.large_bom()
        data = self.payload(task, result)
        data['items'] = data['items'][1:2]
        with patch.object(outsourcing_confirmation, 'confirmation_items',
                          wraps=outsourcing_confirmation.confirmation_items) as confirm, \
                CaptureQueriesContext(connection) as queries:
            started = monotonic()
            saved = self.save(task, result, data=data)
        print(json.dumps({'parts_perf': 'save_one_of_240', 'seconds': round(monotonic()-started, 4),
                          'queries': len(queries)}))
        self.assertEqual(PrePurchase.objects.get().task_quantity, Decimal(10))
        self.assertFalse(PurchaseOrderLine.objects.exists())
        self.assertEqual([call.kwargs.get('lock', True) for call in confirm.call_args_list], [False, True],
                         '事务外只准备计划，事务内必须重新校验；不能复用旧的库存结论')
        self.assertLess(len(queries), 350, '只保存一个物料时不应逐物料查询整份 BOM')
        self.assertLess(sum('FROM "material_dispositions"' in row['sql'] for row in queries), 20,
                        '提交后的任务进度投影也必须批量读取执行记录')
        self.assertFalse(any('FROM "material_dispositions"' in row['sql'] and
                             'bom_source_snapshot' in row['sql'] for row in queries),
                         '历史执行记录不能为每条物料重复读取整份来源 BOM')
        self.assertEqual(self.save(task, result, data=data), saved)
        self.assertEqual(PrePurchase.objects.count(), 1)

    def test_stock_facts_are_reloaded_between_calculations(self):
        task, result = self.large_bom()
        model = BomRun.objects.get(pk=result['id'])
        read = self.read_basis(model)
        first = inventory_plan(model, model.product_quantity, read)
        fact = WarehouseInventoryFact.objects.get(item=self.item)
        fact.available_quantity = Decimal(7)
        fact.qualified_on_hand = Decimal(7)
        fact.save(update_fields=['available_quantity', 'qualified_on_hand'])
        second = inventory_plan(model, model.product_quantity, read)
        self.assertNotEqual(first['signature'], second['signature'])
        self.assertEqual(Decimal(second['rows'][0]['freeQuantity']), Decimal(7))

    def test_bom_bulk_save_preserves_parent_links_across_batches(self):
        template = {**self.tree[0], 'children': []}
        children = [{**template, 'id': 10000 + index} for index in range(1001)]
        self.tree = [{**template, 'id': 9999, 'supplyType': '自制', 'children': children}]
        task = self.received_task()
        result = self.preview(task)
        run = BomRun.objects.get(pk=result['id'])
        lines = list(run.lines.order_by('line_no'))
        self.assertEqual(len(lines), 1002)
        self.assertIsNone(lines[0].parent_line_id)
        self.assertTrue(all(line.parent_line_id == lines[0].pk for line in lines[1:]))
        self.assertEqual([line.source_level_path for line in lines[1:]],
                         [f'1.{index}' for index in range(1, 1002)])
        self.assertTrue(all(line.quantity == lines[0].quantity for line in lines[1:]))
        self.assertTrue(all(line.created_at and line.updated_at and line.row_version == 1 for line in lines))
