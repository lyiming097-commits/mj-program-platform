"""Material receipts survive incremental BOM confirmations and later previews."""
from decimal import Decimal
from uuid import uuid4

from django.utils import timezone

from .base import ProcurementTests
from ..bom.disposition_services import disposition_source
from ..bom.models import BomRun, BomRunLine, MaterialDisposition
from ..catalogs.models import Item
from ..production.models import ProductionOrder, ProductionLine
from ..purchases.models import PurchaseOrder, PurchaseOrderLine
from ..tasks.flow_preparation import preparation_ratio, preparation_summary
from ..tasks.models import TaskProduct
from ..warehouse.models import WarehouseFeedback
from ..workshops.models import Workshop, WorkshopTask


class PreparationProgressTests(ProcurementTests):
    def setUp(self):
        super().setUp()
        task = self.received_task()
        self.product = TaskProduct.objects.get(task_id=task['id'])
        self.product.supply = 'make'
        self.product.save(update_fields=['supply'])
        self.material = Item.objects.create(code='PART-A', name='部件A', unit='件',
                                            kind='part', default_supply='buy', created_by_user_id='manager')

    def run_bom(self, number, *, confirmed=True, quantity='10', path='1', split_key='', item=None):
        run = BomRun.objects.create(ledger=self.ledger, task_product=self.product,
            run_no=number, split_key=split_key, product_quantity='10', source_signature='test',
            confirmed_at=timezone.now() if confirmed else None, created_by_user_id='manager')
        return BomRunLine.objects.create(ledger=self.ledger, run=run, line_no=1,
            source_level_path=path, item=item or self.material,
            item_code=(item or self.material).code, item_name='部件A', unit=(item or self.material).unit,
            quantity=quantity, source_type='buy', suggested_action='purchase', created_by_user_id='manager')

    def purchase_receipt(self, line, *, quantity='10', posted='4', returned='0', extra='0', status='ordered'):
        disposition, _ = MaterialDisposition.objects.get_or_create(
            source_key=disposition_source(line), action='purchase',
            defaults={'ledger': self.ledger, 'bom_run_line': line,
                      'quantity': Decimal(quantity)-Decimal(extra), 'extra_stock_quantity': extra,
                      'created_by_user_id': 'manager'})
        order = PurchaseOrder.objects.create(ledger=self.ledger, number=str(uuid4()),
            status=status, buyer_user_id='buyer', created_by_user_id='manager')
        purchase = PurchaseOrderLine.objects.create(ledger=self.ledger, order=order,
            disposition=disposition, line_no=1, item=line.item, item_code=line.item_code,
            item_name=line.item_name, unit=line.unit, quantity=quantity,
            extra_stock_quantity=extra, created_by_user_id='manager')
        WarehouseFeedback.objects.create(ledger=self.ledger, order_line=purchase,
            source_app='warehouse-management', external_id=str(purchase.pk), source_revision=1,
            received_quantity=posted, inspected_quantity=posted,
            qualified_quantity=Decimal(posted)-Decimal(returned), status='partial', as_of=timezone.now(),
            source_snapshot={'postedQuantity': posted, 'returnedPostedQuantity': returned}, created_by_user_id='manager')
        return purchase

    def production(self, line, *, quantity='10', extra='0'):
        disposition = MaterialDisposition.objects.create(ledger=self.ledger,
            source_key=disposition_source(line), bom_run_line=line, action='production',
            quantity=Decimal(quantity)-Decimal(extra), extra_stock_quantity=extra,
            created_by_user_id='manager')
        order = ProductionOrder.objects.create(ledger=self.ledger, disposition=disposition,
            task=self.product.task, number=str(uuid4()), created_by_user_id='manager')
        return ProductionLine.objects.create(ledger=self.ledger, order=order, item=line.item,
            item_code=line.item_code, item_name=line.item_name, unit=line.unit,
            quantity=quantity, created_by_user_id='manager')

    def issue_production(self, line, *, quantity=None, segment=0, predecessor=None):
        workshop, _ = Workshop.objects.get_or_create(ledger=self.ledger, code='sheet',
            defaults={'name': '钣金车间', 'created_by_user_id': 'manager'})
        line.order.status, line.order.progress_authority = 'issued', 'local'
        line.order.save(update_fields=['status', 'progress_authority'])
        return WorkshopTask.objects.create(ledger=self.ledger, workshop=workshop,
            procurement_task=self.product.task, production_line=line,
            item_name=line.item_name, item_code=line.item_code, unit=line.unit,
            quantity=quantity or line.quantity, issued_at=timezone.now(),
            scheduling_mode='operation', route_segment=segment, predecessor=predecessor,
            created_by_user_id='manager')

    def test_issued_production_increases_progress_without_claiming_materials_are_ready(self):
        line = self.production(self.run_bom(1))
        self.assertEqual(preparation_summary(self.product)['progressRatio'], 0,
                         '只登记生产草稿不计进度')
        self.assertEqual(preparation_summary(self.product)['plannedKitRatio'], 0)
        self.issue_production(line, quantity='4')
        self.assertEqual(preparation_summary(self.product),
                         {'kitRatio': Decimal(0), 'progressRatio': Decimal('0.4'),
                          'plannedKitRatio': Decimal('0.4')})

    def test_production_route_segments_do_not_duplicate_issued_quantity_or_handoffs(self):
        line = self.production(self.run_bom(1))
        first = self.issue_production(line)
        last = self.issue_production(line, segment=1, predecessor=first)
        # An untouched tail segment is still issued; a finished head is not
        # additional output on top of the same issued ten parts.
        first.status, first.completed_quantity, first.handed_quantity = 'handed_off', 10, 10
        first.save(update_fields=['status', 'completed_quantity', 'handed_quantity'])
        self.assertEqual(preparation_summary(self.product),
                         {'kitRatio': 0, 'progressRatio': 1, 'plannedKitRatio': 1})
        last.completed_quantity, last.handed_quantity = 4, 4
        last.save(update_fields=['completed_quantity', 'handed_quantity'])
        self.assertEqual(preparation_summary(self.product),
                         {'kitRatio': Decimal('0.4'), 'progressRatio': 1, 'plannedKitRatio': 1})

    def test_cancelled_production_and_cancelled_workshop_tasks_do_not_count(self):
        line = self.production(self.run_bom(1))
        task = self.issue_production(line)
        task.status = 'cancelled'
        task.save(update_fields=['status'])
        self.assertEqual(preparation_summary(self.product)['progressRatio'], 0)
        self.assertEqual(preparation_summary(self.product)['plannedKitRatio'], 0)
        self.issue_production(line, segment=1)
        self.assertEqual(preparation_summary(self.product)['progressRatio'], 1)
        self.assertEqual(preparation_summary(self.product)['plannedKitRatio'], 1)
        line.order.status = 'cancelled'
        line.order.save(update_fields=['status'])
        self.assertEqual(preparation_summary(self.product)['progressRatio'], 0)
        self.assertEqual(preparation_summary(self.product)['plannedKitRatio'], 0)

    def test_issued_quantity_uses_current_confirmed_demand_and_excludes_extra_stock(self):
        line = self.production(self.run_bom(1), quantity='20', extra='10')
        self.issue_production(line)
        self.run_bom(2, quantity='20')
        self.run_bom(3, quantity='100', confirmed=False)
        self.assertEqual(preparation_summary(self.product),
                         {'kitRatio': 0, 'progressRatio': Decimal('0.5'), 'plannedKitRatio': Decimal('0.5')})

    def test_production_and_purchase_share_material_progress_but_not_a_complete_kit(self):
        first = self.run_bom(1)
        second = BomRunLine.objects.create(ledger=self.ledger, run=first.run, line_no=2,
            source_level_path='2', item=self.material, item_code=self.material.code,
            item_name='另一位置的部件', unit='件', quantity='10', source_type='buy',
            suggested_action='purchase', created_by_user_id='manager')
        self.issue_production(self.production(first), quantity='4')
        self.purchase_receipt(second, posted='10')
        self.assertEqual(preparation_summary(self.product),
                         {'kitRatio': 0, 'progressRatio': Decimal('0.7'), 'plannedKitRatio': Decimal('0.4')})

    def test_uncovered_material_keeps_planned_kit_at_zero_despite_issued_work(self):
        first = self.run_bom(1)
        self.issue_production(self.production(first))
        BomRunLine.objects.create(ledger=self.ledger, run=first.run, line_no=2,
            source_level_path='2', item=self.material, item_code=self.material.code,
            item_name='尚未备料的另一部件', unit='件', quantity='10', source_type='buy',
            suggested_action='purchase', created_by_user_id='manager')
        self.assertEqual(preparation_summary(self.product),
                         {'kitRatio': 0, 'progressRatio': Decimal('0.5'), 'plannedKitRatio': 0})

    def test_planned_kit_does_not_release_assembly_without_handoffs(self):
        from ..assembly.kitting import ready_quantity
        from ..assembly.models import AssemblyTarget
        line = self.production(self.run_bom(1))
        workshop = self.issue_production(line)
        target, _ = AssemblyTarget.objects.get_or_create(
            task_product=self.product, split_key='', defaults={
                'ledger': self.ledger, 'name': self.product.item_name, 'unit': self.product.unit,
                'required_quantity': self.product.quantity, 'created_by_user_id': 'manager'})
        self.assertEqual(preparation_summary(self.product)['plannedKitRatio'], 1)
        quantity, reasons = ready_quantity(target)
        self.assertEqual(quantity, 0)
        self.assertTrue(reasons)
        workshop.completed_quantity, workshop.handed_quantity = 4, 4
        workshop.save(update_fields=['completed_quantity', 'handed_quantity'])
        self.assertEqual(ready_quantity(target)[0], 4, '装配仍只按实际交接量放行')
        self.assertEqual(preparation_summary(self.product)['plannedKitRatio'], 1)
        self.assertEqual(preparation_summary(self.product)['kitRatio'], Decimal('0.4'))

    def test_planned_kit_stays_unknown_without_a_confirmed_bom(self):
        self.run_bom(1, confirmed=False)
        self.assertEqual(preparation_summary(self.product),
                         {'kitRatio': 0, 'progressRatio': 0, 'plannedKitRatio': 0})

    def test_split_targets_project_independent_planned_and_actual_kit_percentages(self):
        from ..assembly.models import AssemblyTarget
        for split in ('left', 'right'):
            AssemblyTarget.objects.create(ledger=self.ledger, task_product=self.product,
                split_key=split, name=split, item_code=self.product.item_code,
                unit=self.product.unit, required_quantity='10', created_by_user_id='manager')
        self.issue_production(self.production(self.run_bom(1, split_key='left')))
        self.purchase_receipt(self.run_bom(2, split_key='right'), posted='4')
        flow = self.api('get', f'tasks/{self.product.task_id}/execution-detail')['item']['taskFlow']
        product = flow['products'][0]
        children = {row['key']: row for row in product['executionTargets']}
        self.assertEqual(children['left']['plannedKitPercent'], 100)
        self.assertEqual(children['left']['preparationPercent'], 0)
        self.assertEqual(children['right']['plannedKitPercent'], 40)
        self.assertEqual(children['right']['preparationPercent'], 40)
        self.assertEqual(product['plannedKitPercent'], 70)
        self.assertEqual(product['preparationPercent'], 20)
        node = next(row for row in flow['nodes'] if row['id'] == 'purchase')
        self.assertEqual(node['plannedKitPercent'], 70)
        self.assertEqual(node['percent'], 70)
        self.assertEqual(node['actualKitPercent'], 20)

    def test_issued_production_finishes_preparation_after_reload_without_completing_assembly(self):
        self.issue_production(self.production(self.run_bom(1)))
        self.run_bom(2)
        flow = self.api('get', f'tasks/{self.product.task_id}/execution-detail')['item']['taskFlow']
        self.assertEqual(flow['products'][0]['materialProgressPercent'], 100)
        self.assertEqual(flow['products'][0]['plannedKitPercent'], 100)
        self.assertEqual(flow['products'][0]['preparationPercent'], 0)
        node = next(node for node in flow['nodes'] if node['id'] == 'purchase')
        self.assertEqual(node['materialProgressPercent'], 100)
        self.assertEqual(node['plannedKitPercent'], 100)
        self.assertEqual(node['percent'], 100)
        self.assertEqual(node['actualKitPercent'], 0)
        self.assertEqual(node['status'], 'completed')
        self.assertEqual(next(row for row in flow['nodes'] if row['id'] == 'assembly')['percent'], 0)
        self.assertEqual(self.api('post', 'workbench/query',
            {'mode': 'workflow', 'workflowTab': 'purchase'})['total'], 0)
        self.assertEqual(self.api('post', 'workbench/query',
            {'mode': 'workflow', 'workflowTab': 'assembly'})['total'], 1)

    def test_preparation_timing_closes_on_issue_and_reopens_on_cancellation(self):
        from ..settings.models import ProcurementNodePlan
        from ..tasks.flow_timing import sync_task
        workshop = self.issue_production(self.production(self.run_bom(1)))
        sync_task(self.ctx(), self.product.task, at=workshop.issued_at)
        plan = ProcurementNodePlan.objects.get(object_type='procurementtask',
            object_id=self.product.task_id, node_key='purchase')
        deadline = plan.due_date
        self.assertEqual(plan.completed_at, workshop.issued_at)
        self.assertEqual(preparation_ratio(self.product), 0)
        self.assertIsNone(ProcurementNodePlan.objects.get(object_type='procurementtask',
            object_id=self.product.task_id, node_key='assembly').completed_at)
        flow = self.api('get', f'tasks/{self.product.task_id}/execution-detail')['item']['taskFlow']
        node = next(row for row in flow['nodes'] if row['id'] == 'purchase')
        self.assertEqual(node['axisTimingLabel'], '已完成')
        self.assertNotEqual(node['axisScheduleDelta'], '完成日期缺失')
        workshop.status = 'cancelled'
        workshop.save(update_fields=['status'])
        sync_task(self.ctx(), self.product.task)
        plan.refresh_from_db()
        self.assertIsNone(plan.completed_at)
        self.assertEqual(plan.due_date, deadline)

    def test_incremental_confirmation_keeps_receipts_attached_to_older_run(self):
        previous = self.run_bom(1)
        self.purchase_receipt(previous)
        self.run_bom(2)
        self.assertEqual(preparation_ratio(self.product), Decimal('0.4'))

    def test_unconfirmed_preview_does_not_reset_existing_readiness(self):
        previous = self.run_bom(1)
        self.purchase_receipt(previous)
        self.run_bom(2, confirmed=False)
        self.assertEqual(preparation_ratio(self.product), Decimal('0.4'))

    def test_partial_material_arrival_is_visible_without_claiming_a_complete_kit(self):
        first = self.run_bom(1)
        self.purchase_receipt(first, posted='10')
        second = BomRunLine.objects.create(ledger=self.ledger, run=first.run, line_no=2,
            source_level_path='2', item=self.material, item_code=self.material.code,
            item_name='另一位置的同款部件', unit='件', quantity='10', source_type='buy',
            suggested_action='purchase', created_by_user_id='manager')
        result = preparation_summary(self.product)
        self.assertEqual(result['kitRatio'], 0)
        self.assertEqual(result['progressRatio'], Decimal('0.5'))
        self.assertEqual(result['plannedKitRatio'], 0)
        self.purchase_receipt(second, posted='10')
        self.assertEqual(preparation_ratio(self.product), 1)

    def test_changed_demand_uses_current_quantity_and_multiple_orders_are_capped(self):
        first = self.run_bom(1)
        self.purchase_receipt(first, posted='10')
        self.purchase_receipt(first, posted='10')
        self.run_bom(2, quantity='20')
        self.assertEqual(preparation_ratio(self.product), Decimal('0.5'), '同一分流额度不能重复兑现')

    def test_returns_and_cancelled_orders_reduce_only_effective_receipts(self):
        first = self.run_bom(1)
        self.purchase_receipt(first, posted='4', returned='1')
        self.purchase_receipt(first, posted='10', status='cancelled')
        self.run_bom(2)
        self.assertEqual(preparation_ratio(self.product), Decimal('0.3'))

    def test_extra_stock_is_not_assigned_to_the_sales_task(self):
        first = self.run_bom(1, quantity='20')
        self.purchase_receipt(first, quantity='20', posted='20', extra='10')
        self.run_bom(2, quantity='20')
        self.assertEqual(preparation_ratio(self.product), Decimal('0.5'))

    def test_different_bom_path_catalog_identity_unit_and_split_are_isolated(self):
        for variant in ['path', 'item', 'unit', 'split']:
            with self.subTest(variant=variant):
                BomRunLine.objects.filter(run__task_product=self.product).delete()
                BomRun.objects.filter(task_product=self.product).delete()
                first = self.run_bom(1)
                purchase = self.purchase_receipt(first, posted='10')
                changes = {'path': 'different'} if variant == 'path' else {}
                if variant in {'item', 'unit'}:
                    changes['item'] = Item.objects.create(code='PART-'+variant,
                        name='不同物料身份', unit='套' if variant == 'unit' else '件',
                        kind='part', default_supply='buy', created_by_user_id='manager')
                if variant == 'split':
                    first.run.split_key = 'child'
                    first.run.save(update_fields=['split_key'])
                    # Rebuild after changing the test source's identity.
                    purchase.disposition.source_key = disposition_source(first)
                    purchase.disposition.save(update_fields=['source_key'])
                self.run_bom(2, **changes)
                self.assertEqual(preparation_ratio(self.product), 0)
                # Dependencies protect execution history; remove only this test's
                # fixture graph before the next isolated identity case.
                WarehouseFeedback.objects.all().delete()
                PurchaseOrderLine.objects.all().delete()
                PurchaseOrder.objects.all().delete()
                MaterialDisposition.objects.all().delete()

    def test_detail_separates_material_arrival_from_kit_completion(self):
        first = self.run_bom(1)
        self.purchase_receipt(first, posted='10')
        current = self.run_bom(2)
        BomRunLine.objects.create(ledger=self.ledger, run=current.run, line_no=2,
            source_level_path='2', item=self.material, item_code=self.material.code,
            item_name='另一位置的同款部件', unit='件', quantity='10', source_type='buy',
            suggested_action='purchase', created_by_user_id='manager')
        flow = self.api('get', f'tasks/{self.product.task_id}/execution-detail')['item']['taskFlow']
        self.assertEqual(flow['products'][0]['materialProgressPercent'], 50)
        self.assertEqual(flow['products'][0]['preparationPercent'], 0)
        self.assertEqual(flow['products'][0]['plannedKitPercent'], 0)
        node = next(node for node in flow['nodes'] if node['id'] == 'purchase')
        self.assertEqual(node['materialProgressPercent'], 50)
        self.assertEqual(node['percent'], 0)
        self.assertEqual(node['plannedKitPercent'], 0)
        self.assertNotEqual(node['status'], 'completed')

    def test_external_production_completion_survives_incremental_confirmation(self):
        from ..production.models import ProductionOrder, ProductionLine
        first = self.run_bom(1)
        disposition = MaterialDisposition.objects.create(ledger=self.ledger,
            source_key=disposition_source(first), bom_run_line=first, action='production',
            quantity='10', created_by_user_id='manager')
        order = ProductionOrder.objects.create(ledger=self.ledger, disposition=disposition,
            task=self.product.task, number=str(uuid4()), created_by_user_id='manager')
        ProductionLine.objects.create(ledger=self.ledger, order=order, item=self.material,
            item_name=self.material.name, unit='件', quantity='10', completed_quantity='4',
            created_by_user_id='manager')
        self.run_bom(2)
        self.assertEqual(preparation_ratio(self.product), Decimal('0.4'))
        order.status = 'cancelled'
        order.save(update_fields=['status'])
        self.assertEqual(preparation_ratio(self.product), 0)

    def test_workbench_keeps_confirmed_readiness_across_runs_and_later_preview(self):
        first = self.run_bom(1)
        self.purchase_receipt(first, posted='10')
        current = self.run_bom(2)
        other = BomRunLine.objects.create(ledger=self.ledger, run=current.run, line_no=2,
            source_level_path='2', item=self.material, item_code=self.material.code,
            item_name='另一位置', unit='件', quantity=10, source_type='buy',
            suggested_action='purchase', created_by_user_id='manager')
        def count(tab):
            return self.api('post', 'workbench/query', {'mode': 'workflow', 'workflowTab': tab})['total']
        self.assertEqual(count('purchase'), 1, '平均到料不能代替齐套')
        self.purchase_receipt(other, posted='10')
        self.run_bom(3, confirmed=False)
        self.assertEqual(count('purchase'), 0, '历史轮次的真实回执仍应计入已确认需求')
        self.assertEqual(count('assembly'), 1, '自制产品齐套后仍需装配，不能按实时档案外购属性直接进入检验')
        self.assertEqual(count('quality'), 0)
