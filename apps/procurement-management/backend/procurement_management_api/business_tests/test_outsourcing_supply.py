"""Customer-supplied outsourcing shares demand with stock, not with its inputs."""
from decimal import Decimal
from uuid import uuid4
from unittest import skipUnless
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import connection, connections, close_old_connections, transaction
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from .base import ProcurementMixin
from .test_parts_planning import PartsPlanningFixtures
from ..bom.disposition_services import disposition_source
from ..bom.models import BomRun, MaterialDisposition
from ..bom.product_archive_client import ProductArchiveSnapshot
from ..catalogs.models import Item
from ..inventory.models import InventoryReservation
from ..purchases.models import PurchaseOrder, PurchaseOrderLine
from ..tasks.models import TaskProduct
from ..tasks.flow_preparation import preparation_summary
from ..warehouse.models import WarehouseFeedback
from ..warehouse_sync.reservations.models import WarehouseReservationOwner


class OutsourcingFixtures(PartsPlanningFixtures):
    def setUp(self):
        super().setUp()
        self.raw = Item.objects.create(code='RAW', name='委外原料', unit='件', kind='part',
            default_supply='buy', created_by_user_id='test')
        self.tree[0]['supplyType'] = '委外'
        self.tree[0]['children'] = [{**self.tree[0], 'id': 9002, 'materialId': 102,
            'materialCode': self.raw.code, 'materialName': self.raw.name,
            'supplyType': '外购', 'quantity': '2', 'extendedQuantity': '2', 'children': []}]
        self.remote.items = lambda: [self.item, self.raw]
        self.patch('procurement_management_api.bom.product_archive_client.ProductArchiveClient.get_materials',
            side_effect=lambda params: ProductArchiveSnapshot({'ok': True, 'items': [{
                'id': index, 'updatedAt': timezone.now().isoformat(), 'materialCode': item.code,
                'materialName': item.name, 'materialSpec': '', 'unit': item.unit, 'materialCategory': '原材料',
                'supplyType': '委外' if item == self.item else '外购', 'deleted': False,
            } for index, item in [(101, self.item), (102, self.raw)]
                if str(index) in str(params.get('materialIds', '101,102')).split(',')], 'nextCursor': None,
                'syncUntil': timezone.now().isoformat()}, 'fresh'))

    def scoped_preview(self, task, scope='production'):
        return self.api('post', 'bom-runs', {'taskProductId': task['products'][0]['id'],
            'expectedVersion': task['version'], 'liveInventory': True,
            'planningQuantity': '10', 'planningScope': scope}, user='buyer', status=201)['item']

    def production_payload(self, task, run, *, extra='0'):
        line = next(row for row in run['lines'] if row['sourceType'] == 'outsource')
        return {**self.payload(task, run), 'action': 'production', 'preOutsource': True, 'items': [{
            'runLineId': line['id'], 'action': 'outsource', 'quantity': '10',
            'extraStockQuantity': extra, 'supplierProfileId': str(self.profile.pk),
            'requiredDate': self.due, 'unitPrice': '3.5'}]}

class OutsourcingSupplyTests(OutsourcingFixtures, ProcurementMixin, TransactionTestCase):
    def test_parts_preview_exposes_component_demand_and_frozen_usage(self):
        task = self.received_task()
        for supply in ('自制', '委外'):
            with self.subTest(supply=supply):
                self.tree[0]['supplyType'] = supply
                run = self.api('post', 'bom-runs', {
                    'taskProductId': task['products'][0]['id'], 'expectedVersion': task['version'],
                    'liveInventory': True, 'planningQuantity': '5', 'planningScope': 'parts',
                    'projection': 'workbench',
                }, user='buyer', status=201)['item']
                parent, child = run['lines']
                self.assertEqual(child['parentLineId'], parent['id'])
                self.assertEqual(child['bomUnitUsage'], '2')
                self.assertEqual(Decimal(run['inventory']['demands'][parent['id']]), Decimal(5))
                self.assertEqual(Decimal(run['inventory']['demands'][child['id']]), Decimal(10))
                self.assertNotIn('bomSourceSnapshot', run)
                self.assertNotIn('sourceSnapshot', child)

    def save(self, task, run, *, status=200, data=None, **kwargs):
        """Supply regressions model existing legacy contracts explicitly.

        The current registration API first creates the intent. These fixtures
        then turn it into historical direct contract facts, so legacy receipt
        and stock tests never call a removed direct-creation business path.
        New command/constraint coverage lives in test_preoutsource.
        """
        from ..purchases.prepurchase_models import PrePurchase
        from ..purchases.models import PurchaseAllocation
        from ..shared.services import number
        result=super().save(task,run,status=status,data=data,**kwargs)
        if status != 200:
            return result
        with transaction.atomic():
            for intent in PrePurchase.objects.filter(task_id=task['id'],status='active'):
                if not intent.task_quantity+intent.extra_quantity:
                    continue
                order=PurchaseOrder.objects.create(ledger=intent.ledger,number=number('WW' if intent.kind=='outsource' else 'CGDD'),kind=intent.kind,
                    document_origin='legacy',supplier_profile=self.profile,buyer_user_id='buyer',
                    required_date=self.due,created_by_user_id='buyer')
                line=PurchaseOrderLine.objects.create(ledger=self.ledger,order=order,line_no=1,
                    item=intent.item,disposition=intent.disposition,item_code=intent.item.code,
                    item_name=intent.item.name,unit=intent.item.unit,quantity=intent.task_quantity+intent.extra_quantity,
                    extra_stock_quantity=intent.extra_quantity,unit_price=Decimal('3.5'),
                    line_amount=(intent.task_quantity+intent.extra_quantity)*Decimal('3.5'),created_by_user_id='buyer')
                if intent.task_quantity:
                    PurchaseAllocation.objects.create(ledger=self.ledger,order=order,order_line=line,
                        task=intent.task,task_product=intent.task_product,disposition=intent.disposition,
                        allocation_kind='task',quantity=intent.task_quantity,created_by_user_id='buyer')
                if intent.extra_quantity:
                    PurchaseAllocation.objects.create(ledger=self.ledger,order=order,order_line=line,
                        task=intent.task,task_product=intent.task_product,disposition=intent.disposition,
                        allocation_kind='extra_stock',quantity=intent.extra_quantity,created_by_user_id='buyer')
                intent.delete()
        return result

    def test_outsource_registration_uses_registrant_instead_of_product_fallback(self):
        task = self.task(self.demand()['taskIds'][0])
        task = self.api('post', f"tasks/{task['id']}/review", {
            'expectedVersion': task['version'], 'sourceSignature': task['sourceSignature'], 'decision': 'approve',
            'assignments': [{'productId': row['id'], 'purchaserUserId': 'buyer'} for row in task['products']],
        })['item']
        task = self.api('post', f"tasks/{task['id']}/receive", {
            'expectedVersion': task['version'], 'sourceSignature': task['sourceSignature'],
        }, user='buyer')['item']
        run = self.scoped_preview(task)
        self.save(task, run, data=self.production_payload(task, run))
        order = PurchaseOrder.objects.get()
        self.assertEqual((order.kind, order.buyer_user_id, order.created_by_user_id), ('outsource', 'buyer', 'buyer'))

    def test_outsource_and_historical_child_reservation_can_coexist(self):
        task = self.received_task()
        run = self.scoped_preview(task)
        raw = BomRun.objects.get(pk=run['id']).lines.get(source_type='buy')
        old = MaterialDisposition.objects.create(ledger=self.ledger, bom_run_line=raw,
            source_key=disposition_source(raw), action='reserve', quantity=20,
            created_by_user_id='test')
        # Refresh so the declaration includes the historical child plan.
        run = self.scoped_preview(task)
        self.save(task, run, data=self.production_payload(task, run))
        self.assertEqual(PurchaseOrderLine.objects.get().quantity, 10)
        old.refresh_from_db()
        self.assertEqual(old.quantity, 20)

    def assert_stock_coverage(self, stock, expected):
        task = self.received_task()
        self.remote.set_stock(self.item, stock)
        run = self.scoped_preview(task)
        parent = next(row for row in run['inventory']['rows'] if row['itemId'] == str(self.item.pk))
        self.assertEqual(Decimal(parent['suggestedOutsourceQuantity']), expected)
        raw = next(row for row in run['inventory']['rows'] if row['itemId'] == str(self.raw.pk))
        self.assertEqual(Decimal(raw['quantity']), expected * 2)
        payload = self.production_payload(task, run)
        if not expected:
            payload['items'][0].update(supplierProfileId=None, requiredDate=None)
        self.save(task, run, data=payload)
        self.assertEqual(sum(PurchaseOrderLine.objects.values_list('quantity', flat=True)), expected)
        plan = self.scoped_preview(self.task(task['id']), 'parts')
        raw = next(row for row in plan['inventory']['rows'] if row['itemId'] == str(self.raw.pk))
        self.assertEqual(Decimal(raw['quantity']), expected * 2)

    def test_zero_stock_requires_all_processing_and_materials(self):
        self.assert_stock_coverage('0', 10)

    def test_legacy_child_source_key_is_preserved_when_parent_contract_is_created(self):
        task = self.received_task()
        run = self.scoped_preview(task)
        raw = BomRun.objects.get(pk=run['id']).lines.get(source_type='buy')
        old = MaterialDisposition.objects.create(ledger=self.ledger, bom_run_line=raw,
            source_key='legacy-child-reservation', action='reserve', quantity=20, created_by_user_id='test')
        run = self.scoped_preview(task)
        self.save(task, run, data=self.production_payload(task, run))
        old.refresh_from_db()
        self.assertEqual(old.quantity, 20)
        self.assertEqual(old.source_key, 'legacy-child-reservation')

    @override_settings(PRE_PURCHASE_REQUIRE_REGISTRATION=False)
    def test_whole_purchase_still_blocks_legacy_child_reservation(self):
        task = self.received_task()
        self.tree[0]['supplyType'] = '外购'
        run = self.scoped_preview(task, 'parts')
        model = BomRun.objects.get(pk=run['id'])
        raw = model.lines.get(item=self.raw)
        old = MaterialDisposition.objects.create(ledger=self.ledger, bom_run_line=raw,
            source_key='legacy-child-reservation', action='reserve', quantity=20, created_by_user_id='test')
        parent = next(row for row in run['lines'] if row['itemCode'] == self.item.code)
        result = self.api('post', f'bom-runs/{run["id"]}/confirm', {
            'expectedVersion': run['version'], 'items': [{
                'runLineId': parent['id'], 'action': 'purchase', 'quantity': '10'}]}, user='buyer', status=400)
        self.assertIn('整件采购', result['error'])
        old.refresh_from_db()
        self.assertEqual(old.quantity, 20)
        self.assertFalse(PurchaseOrder.objects.exists())

    def test_partial_stock_reduces_processing_and_materials(self):
        self.assert_stock_coverage('4', 6)

    def test_full_stock_requires_no_contract_or_materials(self):
        self.assert_stock_coverage('10', 0)

    def test_existing_contract_is_not_recreated_or_counted_again_after_receipt(self):
        task = self.received_task()
        run = self.scoped_preview(task)
        self.save(task, run, data=self.production_payload(task, run))
        run = self.scoped_preview(self.task(task['id']))
        row = next(row for row in run['inventory']['rows'] if row['itemId'] == str(self.item.pk))
        self.assertEqual(Decimal(row['committedQuantity']), 10)
        self.assertEqual(Decimal(row['suggestedOutsourceQuantity']), 0)
        line = PurchaseOrderLine.objects.get()
        self.receive(line, 4)
        run = self.scoped_preview(self.task(task['id']))
        row = next(row for row in run['inventory']['rows'] if row['itemId'] == str(self.item.pk))
        self.assertEqual(Decimal(row['committedQuantity']), 10)
        self.assertEqual(Decimal(row['suggestedOutsourceQuantity']), 0)

    def receive(self, line, amount):
        return WarehouseFeedback.objects.create(ledger=self.ledger, order_line=line,
            source_app='warehouse-management', external_id=str(uuid4()), source_revision=1,
            received_quantity=amount, inspected_quantity=amount, qualified_quantity=amount,
            status='received', as_of=timezone.now(), created_by_user_id='test')

    def test_cancelled_contract_retains_received_quantity_and_only_replaces_unexecuted_gap(self):
        task = self.received_task()
        run = self.scoped_preview(task)
        self.save(task, run, data=self.production_payload(task, run))
        old = PurchaseOrderLine.objects.get()
        self.receive(old, 4)
        PurchaseOrder.objects.update(status='cancelled')
        task = self.task(task['id'])
        run = self.scoped_preview(task)
        row = next(row for row in run['inventory']['rows'] if row['itemId'] == str(self.item.pk))
        self.assertEqual(Decimal(row['committedQuantity']), 4)
        self.assertEqual(Decimal(row['suggestedOutsourceQuantity']), 6)
        self.save(task, run, data=self.production_payload(task, run))
        old.order.refresh_from_db()
        self.assertEqual(old.order.status, 'cancelled')
        self.assertEqual(PurchaseOrderLine.objects.exclude(order__status='cancelled').get().quantity, 6)

    def consume_reservation(self, item, amount):
        owner = WarehouseReservationOwner.objects.get(product_id=self.current_product, owner_key__startswith='bom:')
        fact = owner.facts
        fact['consumedQuantity'] = str(amount)
        fact['allocations'][0]['consumedQuantity'] = str(amount)
        fact['allocations'][0]['heldQuantity'] = str(Decimal(fact['requestedQuantity'])-Decimal(amount))
        self.reservation_warehouse.replace(fact)
        self.remote.stock[str(item.pk), '1'] = str(Decimal(self.remote.stock[str(item.pk), '1'])-Decimal(amount))
        owner.facts = fact
        owner.save(update_fields=['facts'])
        return owner

    def test_consumed_child_is_preserved_while_parent_outsourcing_is_created(self):
        task = self.received_task()
        product = self.prepare_raw(task)
        self.current_product = product.pk
        owner = self.consume_reservation(self.raw, 20)
        before = owner.facts.copy()
        task = self.task(task['id'])
        run = self.scoped_preview(task)
        self.save(task, run, data=self.production_payload(task, run))
        owner.refresh_from_db()
        self.assertEqual(owner.facts, before)
        self.assertEqual(PurchaseOrderLine.objects.get().quantity, 10)

    def test_consumed_parent_stock_remains_covered_without_re_reserving_or_releasing_it(self):
        task = self.received_task()
        self.remote.set_stock(self.item, '4')
        run = self.scoped_preview(task)
        self.save(task, run, data=self.production_payload(task, run))
        self.current_product = task['products'][0]['id']
        owner = self.consume_reservation(self.item, 4)
        before = owner.facts.copy()
        task = self.task(task['id'])
        run = self.scoped_preview(task, 'parts')
        data = self.payload(task, run)
        data['items'] = [row for row in data['items'] if row['runLineId'] ==
            next(line['id'] for line in run['lines'] if line['sourceType'] == 'buy')]
        data['items'][0]['quantity'] = '12'
        self.save(task, run, data=data)
        owner.refresh_from_db()
        self.assertEqual(owner.facts, before)
        self.assertEqual(sorted(PurchaseOrderLine.objects.values_list('quantity', flat=True)), [6, 12])

    def test_stock_change_rejects_without_creating_contract(self):
        task = self.received_task()
        self.remote.set_stock(self.item, '4')
        run = self.scoped_preview(task)
        self.remote.advance()
        self.remote.set_stock(self.item, '3')
        result = self.save(task, run, data=self.production_payload(task, run), status=409)
        self.assertEqual(result['code'], 'WAREHOUSE_STOCK_CHANGED')
        self.assertFalse(PurchaseOrder.objects.exists())
        self.assertFalse(InventoryReservation.objects.exists())

    @skipUnless(connection.vendor == 'postgresql', 'Requires isolated PostgreSQL')
    def test_concurrent_outsourcing_cannot_reserve_the_same_stock_twice(self):
        from ..shared.errors import DomainError
        from ..tasks.flow_inputs import PreparationInput
        from ..tasks.flow_services import execute
        self.remote.set_stock(self.item, '8')
        tasks = [self.received_task(), self.received_task()]
        requests = []
        for task in tasks:
            run = self.scoped_preview(task)
            parser = PreparationInput(data=self.production_payload(task, run))
            parser.is_valid(raise_exception=True)
            requests.append((task['id'], parser.validated_data))
        barrier = Barrier(2)
        def save(request):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                execute(self.ctx('buyer'), request[0], 'preparation', request[1])
                return 'ok'
            except DomainError as error:
                return error.code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(save, requests))
        self.assertEqual(outcomes.count('ok'), 1)
        self.assertTrue(set(outcomes) - {'ok'} <= {'WAREHOUSE_STOCK_CHANGED', 'INSUFFICIENT_STOCK'})
        self.assertEqual(sum(InventoryReservation.objects.filter(status='planned').values_list('quantity', flat=True)), 8)
        from ..purchases.prepurchase_models import PrePurchase
        self.assertEqual(PrePurchase.objects.get().task_quantity, 2)
        self.assertFalse(PurchaseOrder.objects.exists())

    def test_contract_failure_rolls_back_stock_and_compensates_prepared_reservation(self):
        from ..shared.errors import DomainError
        self.remote.set_stock(self.item, '4')
        task = self.received_task()
        run = self.scoped_preview(task)
        self.patch('procurement_management_api.purchases.prepurchase_registration.register',
            side_effect=DomainError('模拟合同写入失败', code='TEST_LOCAL_FAILURE', status=409))
        self.save(task, run, data=self.production_payload(task, run), status=409)
        self.assertFalse(PurchaseOrder.objects.exists())
        self.assertFalse(MaterialDisposition.objects.exists())
        self.assertFalse(InventoryReservation.objects.exists())
        self.assertEqual(self.reservation_warehouse.calls[-1][0], 'cancel-prepared')

    def test_parts_form_includes_raw_materials_and_reserves_covering_parent(self):
        task = self.received_task()
        self.remote.set_stock(self.item, '4')
        self.remote.set_stock(self.raw, '12')
        run = self.scoped_preview(task, 'parts')
        raw = next(row for row in run['lines'] if row['sourceType'] == 'buy')
        self.assertTrue(raw['purchaseMaterial'])
        data = self.payload(task, run, supplier=False)
        data['items'] = [row for row in data['items'] if row['runLineId'] == raw['id']]
        data['items'][0]['quantity'] = '12'
        self.save(task, run, data=data)
        self.assertFalse(PurchaseOrder.objects.exists())
        self.assertEqual(sorted(InventoryReservation.objects.filter(status='planned').values_list('quantity', flat=True)),
            [Decimal(4), Decimal(12)])

    def test_duplicate_commands_are_idempotent_and_new_commands_do_not_recreate_contract(self):
        task = self.received_task()
        run = self.scoped_preview(task)
        data = self.production_payload(task, run)
        first = self.save(task, run, data=data)
        self.assertEqual(self.save(task, run, data=data), first)
        task = self.task(task['id'])
        run = self.scoped_preview(task)
        result = self.save(task, run, data=self.production_payload(task, run), status=409)
        self.assertEqual(result['code'], 'PREPARATION_UNCHANGED')
        self.assertEqual(PurchaseOrder.objects.count(), 1)

    def test_overallocated_historical_child_blocks_stock_reduction_without_releasing_it(self):
        task = self.received_task()
        run = self.scoped_preview(task)
        raw = BomRun.objects.get(pk=run['id']).lines.get(source_type='buy')
        old = MaterialDisposition.objects.create(ledger=self.ledger, bom_run_line=raw,
            source_key=disposition_source(raw), action='reserve', quantity=20,
            created_by_user_id='test')
        self.remote.set_stock(self.item, '4')
        self.remote.advance()
        run = self.scoped_preview(task)
        result = self.save(task, run, data=self.production_payload(task, run), status=409)
        self.assertEqual(result['code'], 'MATERIAL_PLAN_EXCEEDED')
        self.assertIn('RAW', result['error'])
        self.assertIn('12', result['error'])
        old.refresh_from_db()
        self.assertEqual(old.quantity, 20)
        self.assertFalse(PurchaseOrder.objects.exists())

    def test_extra_stock_requires_extra_processing_and_its_own_inputs(self):
        task = self.received_task()
        self.remote.set_stock(self.item, '10')
        run = self.scoped_preview(task)
        self.save(task, run, data=self.production_payload(task, run, extra='2'))
        line = PurchaseOrderLine.objects.get()
        self.assertEqual((line.quantity, line.extra_stock_quantity), (2, 2))
        run = self.scoped_preview(self.task(task['id']), 'parts')
        raw = next(row for row in run['inventory']['rows'] if row['itemId'] == str(self.raw.pk))
        self.assertEqual(Decimal(raw['quantity']), 4)

    def test_repeated_outsourced_material_positions_share_one_stock_budget(self):
        from copy import deepcopy
        second = deepcopy(self.tree[0])
        second['id'], second['children'][0]['id'] = 9003, 9004
        self.tree.append(second)
        task = self.received_task()
        self.remote.set_stock(self.item, '15')
        run = self.scoped_preview(task)
        data = self.production_payload(task, run)
        template = data['items'][0]
        data['items'] = [{**template, 'runLineId': line['id']} for line in run['lines'] if line['sourceType'] == 'outsource']
        self.save(task, run, data=data)
        self.assertEqual(PurchaseOrderLine.objects.get().quantity, 5)
        self.assertEqual(sum(InventoryReservation.objects.filter(status='planned').values_list('quantity', flat=True)), 15)
        run = self.scoped_preview(self.task(task['id']), 'parts')
        self.assertEqual(sum(Decimal(row['quantity']) for row in run['inventory']['rows'] if row['itemId'] == str(self.raw.pk)), 10)

    def test_extra_stock_only_does_not_increase_sales_preparation(self):
        task = self.received_task()
        run = self.scoped_preview(task)
        self.save(task, run, data=self.production_payload(task, run, extra='2'))
        line = PurchaseOrderLine.objects.get()
        line.allocations.filter(allocation_kind='task').delete()
        line.quantity, line.extra_stock_quantity = 2, 2
        line.save(update_fields=['quantity', 'extra_stock_quantity'])
        self.receive(line, 2)
        self.assertEqual(preparation_summary(TaskProduct.objects.get(pk=task['products'][0]['id']))['kitRatio'], 0)

    def test_historical_child_production_cannot_hide_net_demand_excess(self):
        from ..production.models import ProductionOrder, ProductionLine
        task = self.received_task()
        self.tree[0]['children'][0]['supplyType'] = '自制'
        run = self.scoped_preview(task)
        raw = BomRun.objects.get(pk=run['id']).lines.get(item=self.raw)
        disposition = MaterialDisposition.objects.create(ledger=self.ledger, bom_run_line=raw,
            source_key=disposition_source(raw), action='production', quantity=20, created_by_user_id='test')
        order = ProductionOrder.objects.create(ledger=self.ledger, number='CHILD-PRODUCTION', disposition=disposition,
            task_id=task['id'], created_by_user_id='test')
        ProductionLine.objects.create(ledger=self.ledger, order=order, item=self.raw, item_code='RAW',
            item_name=self.raw.name, unit='件', quantity=20, created_by_user_id='test')
        self.remote.set_stock(self.item, '4')
        run = self.scoped_preview(task)
        result = self.save(task, run, data=self.production_payload(task, run), status=409)
        self.assertEqual(result['code'], 'MATERIAL_PLAN_EXCEEDED')
        self.assertIn('12', result['error'])
        order.refresh_from_db()
        self.assertEqual(order.status, 'draft')

    def test_existing_partial_contract_is_preserved_when_creating_only_the_gap(self):
        task = self.received_task()
        run = self.scoped_preview(task)
        self.save(task, run, data=self.production_payload(task, run))
        old = PurchaseOrderLine.objects.get()
        old.quantity = 4
        old.save(update_fields=['quantity'])
        old.allocations.update(quantity=4)
        run = self.scoped_preview(self.task(task['id']))
        row = next(row for row in run['inventory']['rows'] if row['itemId'] == str(self.item.pk))
        self.assertEqual(Decimal(row['suggestedOutsourceQuantity']), 6)
        self.save(self.task(task['id']), run, data=self.production_payload(self.task(task['id']), run))
        old.refresh_from_db()
        self.assertEqual(old.quantity, 4)
        self.assertEqual(sorted(PurchaseOrderLine.objects.values_list('quantity', flat=True)), [4, 6])

    def test_cancelled_contract_frees_its_unexecuted_demand(self):
        task = self.received_task()
        run = self.scoped_preview(task)
        self.save(task, run, data=self.production_payload(task, run))
        PurchaseOrder.objects.update(status='cancelled')
        task = self.task(task['id'])
        run = self.scoped_preview(task)
        row = next(row for row in run['inventory']['rows'] if row['itemId'] == str(self.item.pk))
        self.assertEqual(Decimal(row['committedQuantity']), 0)
        self.assertEqual(Decimal(row['suggestedOutsourceQuantity']), 10)
        self.save(task, run, data=self.production_payload(task, run))
        self.assertEqual(PurchaseOrder.objects.exclude(status='cancelled').count(), 1)

    def prepare_raw(self, task):
        self.remote.set_stock(self.raw, '20')
        self.remote.advance()
        run = self.scoped_preview(task, 'parts')
        data = self.payload(task, run, supplier=False)
        raw_ids = {row['id'] for row in run['lines'] if row['sourceType'] == 'buy'}
        data['items'] = [row for row in data['items'] if row['runLineId'] in raw_ids]
        self.save(task, run, data=data)
        return TaskProduct.objects.get(pk=task['products'][0]['id'])

    def test_raw_ready_and_ordered_contract_complete_preparation_but_not_assembly(self):
        task = self.received_task()
        product = self.prepare_raw(task)
        self.assertEqual(preparation_summary(product)['plannedKitRatio'], 0)
        task = self.task(task['id'])
        run = self.scoped_preview(task)
        self.save(task, run, data=self.production_payload(task, run))
        self.assertEqual(preparation_summary(product)['plannedKitRatio'], 0, '草稿合同不能代表已下单')
        PurchaseOrder.objects.update(status='approved')
        self.assertEqual(preparation_summary(product)['plannedKitRatio'], 0)
        PurchaseOrder.objects.update(status='ordered', ordered_at=timezone.now())
        expected = {'kitRatio': 0, 'progressRatio': 1, 'plannedKitRatio': 1}
        self.assertEqual(preparation_summary(product), expected)
        from ..tasks.completion_read_model import prepare_completion
        task_model = product.task
        prepare_completion([task_model])
        self.assertEqual(preparation_summary(task_model.products.all()[0]), expected)
        flow = self.api('get', f'tasks/{task["id"]}/execution-detail')['item']['taskFlow']
        self.assertEqual(flow['products'][0]['plannedKitPercent'], 100)
        self.assertEqual(flow['products'][0]['preparationPercent'], 0)
        self.receive(PurchaseOrderLine.objects.get(), 4)
        self.assertEqual(preparation_summary(product), {'kitRatio': Decimal('.4'), 'progressRatio': 1, 'plannedKitRatio': 1})
        self.assertEqual(preparation_summary(product)['kitRatio'], Decimal('.4'))
        from ..tasks.completion_read_model import prepare_bom_progress
        from ..tasks.preparation_materials import material_capacities
        prepare_bom_progress([product])
        product._read_reservation_owners = list(WarehouseReservationOwner.objects.filter(product=product))
        with self.assertNumQueries(0):
            self.assertEqual(material_capacities(product, '', product.quantity), (4, 10, 10))

    def test_ordered_contract_without_inputs_or_missing_bom_does_not_complete_preparation(self):
        task = self.received_task()
        run = self.scoped_preview(task)
        self.save(task, run, data=self.production_payload(task, run))
        PurchaseOrder.objects.update(status='ordered', ordered_at=timezone.now())
        product = TaskProduct.objects.get(pk=task['products'][0]['id'])
        self.assertEqual(preparation_summary(product)['plannedKitRatio'], 0)
        self.tree[0]['children'] = []
        run = self.scoped_preview(self.task(task['id']))
        self.assertTrue(run['lines'][0]['outsourcingInputsMissing'])
        self.assertEqual(preparation_summary(product)['plannedKitRatio'], 0)

    @override_settings(PRE_PURCHASE_REQUIRE_REGISTRATION=False)
    def test_full_component_stock_does_not_allow_repeated_child_materials(self):
        task = self.received_task()
        self.tree[0]['supplyType'] = '外购'
        run = self.scoped_preview(task, 'parts')
        self.assertFalse(next(row for row in run['lines'] if row['itemCode'] == self.raw.code)['purchaseMaterial'])
        data = {'expectedVersion': run['version'], 'items': [
            {'runLineId': row['id'], 'action': 'purchase', 'quantity': row['quantity']} for row in run['lines']]}
        result = self.api('post', f'bom-runs/{run["id"]}/confirm', data, user='buyer', status=400)
        self.assertIn('整件采购', result['error'])

    def legacy_arrival_hold(self, line, quantity):
        disposition = MaterialDisposition.objects.create(ledger=self.ledger, bom_run_line=line,
            source_key=disposition_source(line), action='reserve', quantity=quantity, created_by_user_id='test')
        WarehouseReservationOwner.objects.create(ledger=self.ledger, task=line.run.task_product.task,
            product=line.run.task_product, owner_key='bom:' + disposition.source_key, status='active',
            facts={'requestedQuantity': str(quantity), 'consumedQuantity': '0', 'allocations': [
                {'kind': 'outbound', 'heldQuantity': str(quantity)}]}, created_by_user_id='test')

    def test_returned_processing_and_its_arrival_hold_count_once(self):
        task = self.received_task()
        run = self.scoped_preview(task)
        self.save(task, run, data=self.production_payload(task, run))
        order_line = PurchaseOrderLine.objects.get()
        self.receive(order_line, 4)
        self.legacy_arrival_hold(order_line.disposition.bom_run_line, 4)
        product = TaskProduct.objects.get(pk=task['products'][0]['id'])
        self.assertEqual(preparation_summary(product)['kitRatio'], Decimal('.4'))

    def test_direct_input_arrival_and_hold_do_not_double_planned_processing(self):
        task = self.received_task()
        self.remote.set_stock(self.item, '4')
        run = self.scoped_preview(task)
        self.save(task, run, data=self.production_payload(task, run))
        task = self.task(task['id'])
        run = self.scoped_preview(task, 'parts')
        raw = next(line for line in run['lines'] if line['sourceType'] == 'buy')
        data = self.payload(task, run)
        data['items'] = [row for row in data['items'] if row['runLineId'] == raw['id']]
        data['items'][0]['quantity'] = '12'
        self.save(task, run, data=data)
        raw_line = PurchaseOrderLine.objects.get(item=self.raw)
        self.receive(raw_line, 4)
        self.legacy_arrival_hold(raw_line.disposition.bom_run_line, 4)
        PurchaseOrder.objects.update(status='ordered', ordered_at=timezone.now())
        product = TaskProduct.objects.get(pk=task['products'][0]['id'])
        self.assertEqual(preparation_summary(product)['plannedKitRatio'], Decimal('.6'))
        from ..bom.material_requirements import planned_quantities
        from ..bom.supply_rules import validate_effective_demand
        model = BomRun.objects.get(pk=run['id'])
        lines = {str(line.pk): line for line in model.lines.select_related('run__task_product__task')}
        validate_effective_demand(model, lines, [], planned_quantities(model))

    def test_extra_processing_expands_lower_self_made_quantity_above_sales_bom(self):
        self.tree[0]['children'][0]['supplyType'] = '自制'
        task = self.received_task()
        run = self.scoped_preview(task)
        self.save(task, run, data=self.production_payload(task, run, extra='2'))
        task = self.task(task['id'])
        run = self.scoped_preview(task)
        child = next(line for line in run['lines'] if line['sourceType'] == 'make')
        data = self.production_payload(task, run)
        data['items'] = [{'runLineId': child['id'], 'action': 'production', 'quantity': '24'}]
        self.save(task, run, data=data)
        from ..production.models import ProductionLine
        self.assertEqual(ProductionLine.objects.get(item=self.raw).quantity, 24)
