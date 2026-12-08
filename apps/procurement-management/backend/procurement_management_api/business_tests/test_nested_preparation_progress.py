"""Nested production contributes to preparation without inventing component output."""
from decimal import Decimal

from .base import ProcurementTests
from . import test_preparation_progress as progress_fixtures
from ..bom.models import BomRunLine
from ..catalogs.models import Item
from ..tasks.flow_preparation import preparation_summary
from ..tasks.models import TaskProduct


class NestedPreparationProgressTests(ProcurementTests):
    run_bom = progress_fixtures.PreparationProgressTests.run_bom
    production = progress_fixtures.PreparationProgressTests.production
    issue_production = progress_fixtures.PreparationProgressTests.issue_production
    purchase_receipt = progress_fixtures.PreparationProgressTests.purchase_receipt

    def setUp(self):
        super().setUp()
        task = self.received_task()
        self.product = TaskProduct.objects.get(task_id=task['id'])
        self.product.supply = 'make'
        self.product.save(update_fields=['supply'])
        self.material = Item.objects.create(code='PART-A', name='部件A', unit='件',
                                            kind='part', default_supply='buy', created_by_user_id='manager')

    def line(self, run, path, *, parent=None, source_type='make', quantity='10'):
        return BomRunLine.objects.create(
            ledger=self.ledger, run=run, parent_line=parent,
            line_no=run.lines.count()+1, source_level_path=path,
            item=self.material, item_code=self.material.code, item_name=path,
            unit=self.material.unit, quantity=quantity, source_type=source_type,
            suggested_action='production' if source_type == 'make' else 'purchase',
            created_by_user_id='manager')

    def make_bom(self, number=1, **kwargs):
        parent = self.run_bom(number, **kwargs)
        parent.source_type = 'make'
        parent.save(update_fields=['source_type'])
        return parent

    def test_issuing_nested_component_increases_progress_without_readying_its_parent(self):
        parent = self.make_bom()
        child = self.line(parent.run, '1.1', parent=parent)
        self.line(parent.run, '1.2', parent=parent)
        before = preparation_summary(self.product)
        self.issue_production(self.production(child))
        after = preparation_summary(self.product)
        self.assertGreater(after['progressRatio'], before['progressRatio'],
                           '下层自制件已下发，整单备料推进不能保持不变')
        self.assertEqual(after, {'kitRatio': 0, 'progressRatio': Decimal('0.5'), 'plannedKitRatio': 0})

    def test_complete_nested_preparation_does_not_release_unfinished_component_for_assembly(self):
        from ..assembly.kitting import ready_quantity
        from ..assembly.models import AssemblyTarget
        parent = self.make_bom()
        for path in ('1.1', '1.2'):
            self.issue_production(self.production(self.line(parent.run, path, parent=parent)))
        self.assertEqual(preparation_summary(self.product),
                         {'kitRatio': 0, 'progressRatio': 1, 'plannedKitRatio': 1})
        target = AssemblyTarget.objects.create(ledger=self.ledger, task_product=self.product,
            name=self.product.item_name, unit=self.product.unit,
            required_quantity=10, created_by_user_id='manager')
        self.assertEqual(ready_quantity(target)[0], 0, '下层部件下发不能替代上层组件实际完工')

    def test_whole_component_and_child_execution_do_not_double_count_the_same_supply(self):
        parent = self.make_bom()
        first = self.line(parent.run, '1.1', parent=parent)
        self.line(parent.run, '1.2', parent=parent)
        self.issue_production(self.production(parent), quantity='4')
        self.issue_production(self.production(first), quantity='4')
        self.assertEqual(preparation_summary(self.product),
                         {'kitRatio': 0, 'progressRatio': Decimal('0.4'), 'plannedKitRatio': Decimal('0.4')})

    def test_whole_component_supply_covers_its_subtree_without_exceeding_one_hundred_percent(self):
        parent = self.make_bom()
        first = self.line(parent.run, '1.1', parent=parent)
        second = self.line(parent.run, '1.2', parent=parent)
        self.purchase_receipt(parent, posted='10')
        self.issue_production(self.production(first))
        self.issue_production(self.production(second))
        self.assertEqual(preparation_summary(self.product),
                         {'kitRatio': 1, 'progressRatio': 1, 'plannedKitRatio': 1})

    def assert_whole_supply_boundary(self, source_type):
        parent = self.run_bom(1)
        parent.source_type = source_type
        parent.save(update_fields=['source_type'])
        child = self.line(parent.run, '1.1', parent=parent)
        self.issue_production(self.production(child))
        self.assertEqual(preparation_summary(self.product),
                         {'kitRatio': 0, 'progressRatio': 0, 'plannedKitRatio': 0},
                         '整件供货的下层原料或加工不能替代整件回执')
        purchase = self.purchase_receipt(parent, posted='4')
        purchase.disposition.action = 'outsource' if source_type == 'outsource' else 'purchase'
        purchase.disposition.save(update_fields=['action'])
        self.assertEqual(preparation_summary(self.product),
                         {'kitRatio': Decimal('0.4'), 'progressRatio': Decimal('0.4'), 'plannedKitRatio': Decimal('0.4')})

    def test_purchased_component_is_not_expanded_into_raw_materials(self):
        self.assert_whole_supply_boundary('buy')

    def test_outsourced_component_is_not_expanded_into_raw_materials(self):
        self.assert_whole_supply_boundary('outsource')

    def test_nested_progress_uses_current_confirmed_quantities_across_rounds(self):
        old = self.make_bom()
        self.issue_production(self.production(self.line(old.run, '1.1', parent=old)))
        current = self.make_bom(2)
        self.line(current.run, '1.1', parent=current, quantity='20')
        preview = self.make_bom(3, confirmed=False)
        self.line(preview.run, '1.1', parent=preview, quantity='100')
        self.assertEqual(preparation_summary(self.product),
                         {'kitRatio': 0, 'progressRatio': Decimal('0.5'), 'plannedKitRatio': Decimal('0.5')})

    def test_nested_production_cancellation_removes_only_its_coverage(self):
        parent = self.make_bom()
        child = self.production(self.line(parent.run, '1.1', parent=parent))
        workshop = self.issue_production(child)
        self.assertEqual(preparation_summary(self.product)['progressRatio'], 1)
        workshop.status = 'cancelled'
        workshop.save(update_fields=['status'])
        self.assertEqual(preparation_summary(self.product)['progressRatio'], 0)
        self.issue_production(child, segment=1)
        self.assertEqual(preparation_summary(self.product)['progressRatio'], 1)
        child.order.status = 'cancelled'
        child.order.save(update_fields=['status'])
        self.assertEqual(preparation_summary(self.product)['plannedKitRatio'], 0)

    def test_extra_stock_is_not_added_to_nested_sales_demand_coverage(self):
        parent = self.make_bom()
        child = self.line(parent.run, '1.1', parent=parent, quantity='20')
        self.issue_production(self.production(child, quantity='20', extra='10'))
        self.assertEqual(preparation_summary(self.product),
                         {'kitRatio': 0, 'progressRatio': Decimal('0.5'), 'plannedKitRatio': Decimal('0.5')})

    def test_product_root_and_intermediate_make_nodes_do_not_dilute_terminal_progress(self):
        root = self.make_bom(item=self.product.item)
        parent = self.line(root.run, '1.1', parent=root)
        child = self.line(root.run, '1.1.1', parent=parent)
        self.line(root.run, '1.2', parent=root, source_type='buy')
        self.issue_production(self.production(child), quantity='4')
        self.assertEqual(preparation_summary(self.product),
                         {'kitRatio': 0, 'progressRatio': Decimal('0.2'), 'plannedKitRatio': 0})

    def test_nested_progress_is_isolated_between_split_targets(self):
        left = self.make_bom(split_key='left')
        right = self.make_bom(2, split_key='right')
        self.issue_production(self.production(self.line(left.run, '1.1', parent=left)))
        self.line(right.run, '1.1', parent=right)
        self.assertEqual(preparation_summary(self.product, 'left')['plannedKitRatio'], 1)
        self.assertEqual(preparation_summary(self.product, 'right')['progressRatio'], 0)

    def test_preloaded_progress_matches_direct_calculation_without_per_line_queries(self):
        from ..tasks.completion_read_model import prepare_bom_progress
        from ..tasks.preparation_materials import material_capacities
        parent = self.make_bom(item=self.product.item)
        for path in ('1.1', '1.2'):
            child = self.line(parent.run, path, parent=parent)
            self.issue_production(self.production(child), quantity='4')
        expected = material_capacities(self.product, '', self.product.quantity)
        prepare_bom_progress([self.product])
        self.product._read_reservation_owners = []
        with self.assertNumQueries(0):
            self.assertEqual(material_capacities(self.product, '', self.product.quantity), expected)

    def test_execution_detail_and_workbench_include_issued_nested_materials_after_reload(self):
        parent = self.make_bom()
        for path in ('1.1', '1.2'):
            self.issue_production(self.production(self.line(parent.run, path, parent=parent)))
        for _ in range(2):
            flow = self.api('get', f'tasks/{self.product.task_id}/execution-detail')['item']['taskFlow']
            product = flow['products'][0]
            node = next(row for row in flow['nodes'] if row['id'] == 'purchase')
            self.assertEqual((product['materialProgressPercent'], product['plannedKitPercent'], product['preparationPercent']),
                             (100, 100, 0))
            self.assertEqual((node['materialProgressPercent'], node['percent'], node['actualKitPercent']), (100, 100, 0))
            self.assertEqual(node['status'], 'completed')
            self.assertEqual(next(row for row in flow['nodes'] if row['id'] == 'assembly')['percent'], 0)
        self.assertEqual(self.api('post', 'workbench/query',
            {'mode': 'workflow', 'workflowTab': 'purchase'})['total'], 0)
        self.assertEqual(self.api('post', 'workbench/query',
            {'mode': 'workflow', 'workflowTab': 'assembly'})['total'], 1)
