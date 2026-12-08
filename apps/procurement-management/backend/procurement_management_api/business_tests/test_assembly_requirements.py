"""Finished goods bypass assembly without creating production or warehouse facts."""
from decimal import Decimal
from uuid import uuid4

from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from ..assembly.models import AssemblyTarget
from ..settings.models import ProcurementNodePlan
from ..tasks.flow_progress import product_completion, task_completion
from ..tasks.models import TaskProduct, TaskPreparationRegistration
from ..warehouse.models import WarehouseFeedback


class AssemblyRequirementTests(WorkshopFixtures, ProcurementTests):
    def product(self, *, supply='make'):
        task = self.received_task()
        product = TaskProduct.objects.get(task_id=task['id'])
        product.supply = supply
        product.save(update_fields=['supply'])
        return task, product

    def flow(self, task):
        return self.api('get', f"tasks/{task['id']}/execution-detail")['item']['taskFlow']

    def inbound(self, task, quantity='10', *, split_key=''):
        row = self.legacy_stock_registration(task, quantity, split_key=split_key)
        row.details = {'stockPurpose': 'finished-inbound'}
        row.save(update_fields=['details'])
        return row

    def draft(self, task, product, quantity='1', *, status=200):
        from ..workshops.models import Workshop
        group = Workshop.objects.get(ledger=self.ledger, code='assembly').resources.first()
        current = self.task(task['id'])
        return self.api('post', 'assembly/sheets', {
            'operationId': str(uuid4()), 'expectedVersion': current['version'],
            'taskId': task['id'], 'documentDate': self.due, 'taskType': 'standard',
            'purposes': ['订单生产'], 'contractName': product.task.title, 'orderNumber': product.task.number,
            'groupId': str(group.pk), 'leaderUserId': 'production', 'compilerUserId': 'manager',
            'lines': [{'taskProductId': str(product.pk), 'quantity': quantity, 'dueDate': self.due}],
        }, status=status)

    def test_finished_inbound_skips_assembly_before_any_warehouse_receipt(self):
        task, product = self.product()
        self.inbound(task)
        flow = self.flow(task)
        node = next(row for row in flow['nodes'] if row['id'] == 'assembly')
        self.assertEqual(node['status'], 'skipped')
        self.assertEqual(node['percent'], 0, '跳过不能伪装成实际装配完成')
        self.assertFalse(node['capabilities']['canEdit'])
        self.assertIsNone(node['date'])
        self.assertEqual(node['axisTimingLabel'], '已跳过')
        requirement = flow['products'][0]['assemblyRequirement']
        self.assertTrue(requirement['skipped'])
        self.assertEqual(Decimal(requirement['requiredQuantity']), 0)
        self.assertEqual(Decimal(requirement['skippedQuantity']), 10)
        self.assertEqual(product_completion(product)['ratios']['assembly'], 1)
        self.assertFalse(WarehouseFeedback.objects.exists())
        for key in ('purchase', 'quality', 'warehouse', 'shipping'):
            self.assertEqual(product_completion(product)['ratios'][key], 0)

    def test_finished_purchase_skips_assembly_while_still_waiting_for_arrival(self):
        task, product = self.product(supply='buy')
        current = self.task(task['id'])
        self.api('post', f"tasks/{task['id']}/flow/preparation", {
            'operationId': str(uuid4()), 'expectedVersion': current['version'],
            'productId': str(product.pk), 'action': 'finished', 'quantity': '10',
            'registeredDate': self.due, 'handlerUserId': 'buyer',
            'supplierProfileId': str(self.profile.pk), 'requiredDate': self.due,
        }, user='buyer')
        flow = self.flow(task)
        self.assertTrue(flow['products'][0]['assemblyRequirement']['skipped'])
        self.assertEqual(flow['products'][0]['preparationPercent'], 0)
        self.assertEqual(flow['products'][0]['assemblyPercent'], 0)
        self.assertEqual(self.api('get', f"assembly/targets?taskId={product.task_id}")['items'], [])

    def test_material_and_production_paths_do_not_follow_live_item_supply(self):
        # The shared archive item is buy, but this task has a frozen make identity.
        for action in ('parts', 'production'):
            with self.subTest(action=action):
                task, product = self.product()
                TaskPreparationRegistration.objects.create(ledger=self.ledger, task=product.task,
                    task_product=product, action=action, quantity=10, registered_date=self.due,
                    handler_user_id='buyer', created_by_user_id='buyer')
                completion = product_completion(product)
                self.assertTrue(completion['assembly']['required'])
                self.assertEqual(completion['ratios']['assembly'], 0)
                self.assertEqual(next(row for row in self.flow(task)['nodes'] if row['id'] == 'assembly')['status'], 'pending')

    def test_historical_material_path_overrides_a_buy_default_consistently(self):
        self.setup_workshops()
        task, product = self.product(supply='buy')
        TaskPreparationRegistration.objects.create(ledger=self.ledger, task=product.task,
            task_product=product, action='parts', quantity=10, registered_date=self.due,
            handler_user_id='buyer', created_by_user_id='buyer')
        self.assertTrue(self.flow(task)['products'][0]['assemblyRequirement']['required'])
        self.assertEqual(len(self.api('get', f'assembly/targets?taskId={product.task_id}')['items']), 1)
        self.draft(task, product)

    def test_partial_finished_quantity_only_excludes_its_own_quantity(self):
        self.setup_workshops()
        task, product = self.product()
        self.inbound(task, '4')
        AssemblyTarget.objects.create(ledger=self.ledger, task_product=product,
            name=product.item_name, unit=product.unit, required_quantity=10,
            completed_before_first_issue=3, created_by_user_id='test')
        flow = self.flow(task)
        requirement = flow['products'][0]['assemblyRequirement']
        self.assertTrue(requirement['required'])
        self.assertEqual(Decimal(requirement['requiredQuantity']), 6)
        self.assertEqual(Decimal(requirement['completedQuantity']), 3)
        self.assertEqual(flow['products'][0]['assemblyPercent'], 50)
        self.assertEqual(product_completion(product)['ratios']['assembly'], Decimal('0.5'))
        self.assertEqual(Decimal(flow['assemblyExecutions'][0]['quantity']), 6)
        self.assertEqual(Decimal(flow['assemblyExecutions'][0]['remainingQuantity']), 3)
        target = self.api('get', f'assembly/targets?taskId={product.task_id}')['items'][0]['targets'][0]
        self.assertEqual(Decimal(target['requiredQuantity']), 6)
        self.assertEqual(Decimal(target['available']), 3)
        self.assertEqual(self.draft(task, product, '4', status=409)['code'], 'ASSEMBLY_QUOTA_EXCEEDED')
        self.draft(task, product, '3')

    def test_mixed_order_progress_excludes_products_that_need_no_assembly(self):
        task, product = self.product()
        bought = TaskProduct.objects.create(ledger=self.ledger, task=product.task, line_no=2,
            item=self.item, item_code=self.item.code, item_name='直接交付成品', unit='件',
            quantity=10, supply='buy', created_by_user_id='test')
        completion = task_completion(product.task)
        self.assertEqual(completion['assembly'], 0, '无需装配的产品不能把其他产品进度抬高至50%')
        flow = self.flow(task)
        self.assertTrue(next(row for row in flow['products'] if row['id'] == str(bought.pk))['assemblyRequirement']['skipped'])
        self.assertNotEqual(next(row for row in flow['nodes'] if row['id'] == 'assembly')['status'], 'skipped')

    def test_split_targets_keep_independent_assembly_paths(self):
        task, product = self.product()
        for key in ('finished', 'parts'):
            AssemblyTarget.objects.create(ledger=self.ledger, task_product=product,
                split_key=key, name=key, item_code=product.item_code, unit='件', required_quantity=10,
                source_snapshot={'category': 'part'}, created_by_user_id='test')
        self.inbound(task, split_key='finished')
        targets = self.flow(task)['products'][0]['executionTargets']
        by_key = {row['key']: row for row in targets}
        self.assertTrue(by_key['finished']['assemblyRequirement']['skipped'])
        self.assertTrue(by_key['parts']['assemblyRequirement']['required'])
        self.assertEqual(product_completion(product)['ratios']['assembly'], 0)

    def test_skipped_product_cannot_create_assembly_sheet(self):
        self.setup_workshops()
        task, product = self.product()
        self.inbound(task)
        result = self.draft(task, product, status=409)
        self.assertEqual(result['code'], 'ASSEMBLY_NOT_REQUIRED')
        self.assertFalse(product.assembly_targets.exists())

    def test_issued_assembly_retains_its_scope_and_is_not_hidden(self):
        self.setup_workshops()
        order, product = self.source()
        task = self.task(str(product.task_id))
        order.lines.update(completed_quantity=10)
        sheet = self.draft(task, product, '4')['item']
        self.api('post', f"production-task-sheets/assembly/{sheet['id']}/dispatch", {
            'operationId': str(uuid4()), 'expectedVersion': sheet['version'],
        })
        self.inbound(task)
        requirement = self.flow(task)['products'][0]['assemblyRequirement']
        self.assertTrue(requirement['required'])
        self.assertEqual(Decimal(requirement['requiredQuantity']), 4)
        targets = self.api('get', f'assembly/targets?taskId={product.task_id}')['items'][0]['targets']
        self.assertEqual(Decimal(targets[0]['requiredQuantity']), 4)
        self.assertEqual(Decimal(targets[0]['available']), 0)
        self.assertEqual(self.draft(task, product, status=409)['code'], 'ASSEMBLY_QUOTA_EXCEEDED')

    def test_finished_purchase_registration_and_allocation_are_not_double_counted(self):
        from ..purchases.models import PurchaseAllocation, PurchaseOrder, PurchaseOrderLine
        task, product = self.product()
        order = PurchaseOrder.objects.create(ledger=self.ledger, number=str(uuid4()),
            status='ordered', buyer_user_id='buyer', created_by_user_id='test')
        line = PurchaseOrderLine.objects.create(ledger=self.ledger, order=order, line_no=1,
            item=product.item, item_code=product.item_code, item_name=product.item_name,
            unit=product.unit, quantity=4, created_by_user_id='test')
        PurchaseAllocation.objects.create(ledger=self.ledger, order=order, order_line=line,
            task=product.task, task_product=product, quantity=4, created_by_user_id='test')
        registration = TaskPreparationRegistration.objects.create(ledger=self.ledger,
            task=product.task, task_product=product, action='finished', quantity=4,
            registered_date=self.due, handler_user_id='buyer', created_by_user_id='test')
        for refs in ([], [{'type': 'purchase', 'id': str(order.pk)}],
                     [{'type': 'purchase', 'id': str(order.pk), 'lineId': str(line.pk)}]):
            with self.subTest(refs=refs):
                registration.execution_refs = refs
                registration.save(update_fields=['execution_refs'])
                requirement = self.flow(task)['products'][0]['assemblyRequirement']
                self.assertEqual(Decimal(requirement['requiredQuantity']), 6)
        order.status = 'cancelled'
        order.save(update_fields=['status'])
        self.assertEqual(Decimal(self.flow(task)['products'][0]['assemblyRequirement']['requiredQuantity']), 10)

    def test_finished_inbound_ready_for_warehouse_never_enters_assembly_category(self):
        from django.utils import timezone
        task, product = self.product()
        self.inbound(task)
        WarehouseFeedback.objects.create(ledger=self.ledger, task_product=product,
            kind='finished_receipt', source_app='warehouse-management', external_id=str(uuid4()),
            source_revision=1, received_quantity=10, qualified_quantity=10,
            inspection_required=True, inspected_quantity=10, status='completed',
            as_of=timezone.now(), source_snapshot={'postedQuantity': '0'}, created_by_user_id='test')
        def query(tab):
            return self.api('post', 'workbench/query', {'mode': 'workflow', 'workflowTab': tab})
        self.assertEqual(query('assembly')['total'], 0)
        self.assertEqual(query('warehouse')['total'], 1)
        self.assertEqual(query('warehouse')['items'][0]['operations'], ['查看入库'])
        self.assertEqual(query('warehouse')['items'][0]['executionPercent'], 33)
        row = self.api('post', 'workbench/query', {})['items'][0]
        self.assertEqual(row['assemblyProgress'], '无需装配')

    def test_skipping_does_not_write_a_fake_assembly_start_or_completion(self):
        task, product = self.product()
        self.inbound(task)
        from ..tasks.flow_timing import sync_task
        from ..access.queries import context
        from .base import PREFIX
        request = self.factory.get(PREFIX + 'tasks')
        request.auth_user_id = request.auth_actor_user_id = 'manager'
        sync_task(context(request), product.task)
        plan = ProcurementNodePlan.objects.filter(object_id=product.task_id, node_key='assembly').first()
        self.assertIsNotNone(plan)
        self.assertIsNone(plan.started_at)
        self.assertIsNone(plan.completed_at)
