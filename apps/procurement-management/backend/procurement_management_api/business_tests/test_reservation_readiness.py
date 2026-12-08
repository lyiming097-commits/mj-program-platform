"""Confirmed warehouse stock is ready before issue; local plans are not."""
from decimal import Decimal
from uuid import uuid4

from django.utils import timezone

from .base import ProcurementTests
from ..bom.disposition_services import disposition_source
from ..bom.models import BomRun, BomRunLine, MaterialDisposition
from ..catalogs.models import Item
from ..inventory.models import InventoryReservation, InventorySnapshot
from ..purchases.models import PurchaseOrder, PurchaseOrderLine
from ..tasks.flow_preparation import preparation_ratio, preparation_summary
from ..tasks.models import TaskProduct
from ..warehouse.models import WarehouseFeedback
from ..warehouse_sync.reservations.models import WarehouseReservationOwner
from ..warehouse_sync.reservations.projection import disposition_consumed


class ReservationReadinessTests(ProcurementTests):
    def setUp(self):
        super().setUp()
        self.product = TaskProduct.objects.get(task_id=self.received_task()['id'])
        self.material = Item.objects.create(code='RESERVED-PART', name='预留部件', unit='件',
            kind='part', default_supply='buy', created_by_user_id='manager')

    def bom(self, number=1, *, path='1', confirmed=True):
        run = BomRun.objects.create(ledger=self.ledger, task_product=self.product,
            run_no=number, product_quantity='10', source_signature='test',
            confirmed_at=timezone.now() if confirmed else None, created_by_user_id='manager')
        return BomRunLine.objects.create(ledger=self.ledger, run=run, line_no=1,
            source_level_path=path, item=self.material, item_code=self.material.code,
            item_name=self.material.name, unit='件', quantity='10', source_type='buy',
            suggested_action='reserve', created_by_user_id='manager')

    def reserve(self, line):
        return MaterialDisposition.objects.create(ledger=self.ledger, bom_run_line=line,
            source_key=disposition_source(line), action='reserve', quantity='10',
            created_by_user_id='manager')

    def owner(self, disposition=None, *, key=None, held='10', consumed='0', released='0',
              status='active', allocations=None, split_key=''):
        key = key or 'bom:' + disposition.source_key
        facts = {'status': status, 'requestedQuantity': '10', 'reservedQuantity': held,
            'consumedQuantity': consumed, 'releasedQuantity': released,
            'allocations': allocations if allocations is not None else [
                {'kind': 'outbound', 'heldQuantity': held, 'consumedQuantity': consumed}]}
        return WarehouseReservationOwner.objects.create(ledger=self.ledger,
            task=self.product.task, product=self.product, owner_key=key, split_key=split_key,
            source_signature='test', remote_id=str(uuid4()), remote_version=1,
            status=status, facts=facts, created_by_user_id='manager')

    def test_confirmed_bom_stock_is_ready_before_issue_in_task_detail(self):
        self.owner(self.reserve(self.bom()))
        self.assertEqual(preparation_ratio(self.product), 1)
        flow = self.api('get', f'tasks/{self.product.task_id}/execution-detail')['item']['taskFlow']
        self.assertEqual(flow['products'][0]['preparationPercent'], 100)
        self.assertEqual(flow['products'][0]['materialProgressPercent'], 100)
        node = next(row for row in flow['nodes'] if row['id'] == 'purchase')
        self.assertEqual(node['percent'], 100)
        self.assertEqual(node['status'], 'completed')
        self.assertEqual(flow['warehouseReservations'][0]['consumedQuantity'], '0')

    def test_partial_formal_reservation_only_counts_its_actual_quantity(self):
        self.owner(self.reserve(self.bom()), held='4')
        self.assertEqual(preparation_summary(self.product),
            {'kitRatio': Decimal('0.4'), 'progressRatio': Decimal('0.4'), 'plannedKitRatio': Decimal('0.4')})

    def test_stock_reservation_and_purchased_receipt_jointly_complete_the_kit(self):
        line = self.bom()
        reserved = self.reserve(line)
        reserved.quantity = Decimal('6')
        reserved.save(update_fields=['quantity'])
        self.owner(reserved, held='6')
        self.assertEqual(preparation_ratio(self.product), Decimal('0.6'))
        purchased = MaterialDisposition.objects.create(ledger=self.ledger, bom_run_line=line,
            source_key=disposition_source(line), action='purchase', quantity='4', created_by_user_id='manager')
        order = PurchaseOrder.objects.create(ledger=self.ledger, number=str(uuid4()),
            status='ordered', buyer_user_id='buyer', created_by_user_id='manager')
        purchase = PurchaseOrderLine.objects.create(ledger=self.ledger, order=order,
            disposition=purchased, line_no=1, item=self.material, item_code=self.material.code,
            item_name=self.material.name, unit='件', quantity='4', created_by_user_id='manager')
        WarehouseFeedback.objects.create(ledger=self.ledger, order_line=purchase,
            source_app='warehouse-management', external_id=str(purchase.pk), source_revision=1,
            received_quantity='4', inspected_quantity='4', qualified_quantity='4',
            status='completed', as_of=timezone.now(), created_by_user_id='manager')
        self.assertEqual(preparation_ratio(self.product), 1)

    def test_ready_stock_is_capped_at_the_confirmed_bom_demand(self):
        self.owner(self.reserve(self.bom()), held='15', consumed='5')
        self.assertEqual(preparation_ratio(self.product), 1)

    def test_issue_preserves_readiness_without_counting_stock_twice(self):
        disposition = self.reserve(self.bom())
        owner = self.owner(disposition)
        for held, consumed in [('10', '0'), ('6', '4'), ('0', '10')]:
            with self.subTest(held=held, consumed=consumed):
                owner.facts.update(reservedQuantity=held, consumedQuantity=consumed,
                    allocations=[{'kind': 'outbound', 'heldQuantity': held, 'consumedQuantity': consumed}])
                owner.save(update_fields=['facts'])
                self.assertEqual(preparation_ratio(self.product), 1)
                self.assertEqual(disposition_consumed(disposition), Decimal(consumed))

    def test_unconfirmed_and_released_reservations_do_not_supply_ready_stock(self):
        disposition = self.reserve(self.bom())
        owner = self.owner(disposition, status='prepared')
        for status in ['pending', 'prepared', 'cancelled', 'replaced', 'pending-disposal']:
            with self.subTest(status=status):
                owner.status = status
                owner.save(update_fields=['status'])
                self.assertEqual(preparation_ratio(self.product), 0)

    def test_cancel_keeps_issued_stock_but_removes_remaining_readiness(self):
        owner = self.owner(self.reserve(self.bom()), held='6', consumed='4')
        self.assertEqual(preparation_ratio(self.product), 1)
        for status in ['pending-disposal', 'cancelled']:
            with self.subTest(status=status):
                owner.status = status
                owner.facts['releasedQuantity'] = '6'
                owner.save(update_fields=['status', 'facts'])
                self.assertEqual(preparation_ratio(self.product), Decimal('0.4'))

    def test_confirmed_finished_stock_is_ready_without_issue(self):
        self.owner(key='stock:' + str(uuid4()), held='8')
        self.assertEqual(preparation_ratio(self.product), Decimal('0.8'))

    def test_transfer_stock_waits_for_destination_outbound_reservation(self):
        owner = self.owner(self.reserve(self.bom()), allocations=[
            {'kind': 'transfer', 'heldQuantity': '10', 'consumedQuantity': '0'}])
        self.assertEqual(preparation_ratio(self.product), 0)
        owner.facts.update(reservedQuantity='0', inTransitQuantity='10', allocations=[
            {'kind': 'transfer', 'heldQuantity': '0', 'consumedQuantity': '10'}])
        owner.save(update_fields=['facts'])
        self.assertEqual(preparation_ratio(self.product), 0)
        owner.facts.update(reservedQuantity='10', inTransitQuantity='0', allocations=[
            {'kind': 'transfer', 'heldQuantity': '0', 'consumedQuantity': '10'},
            {'kind': 'outbound', 'heldQuantity': '10', 'consumedQuantity': '0'}])
        owner.save(update_fields=['facts'])
        self.assertEqual(preparation_ratio(self.product), 1)

    def test_bom_preview_and_incremental_confirmation_retain_matching_reservation(self):
        self.owner(self.reserve(self.bom()))
        self.bom(2, confirmed=False)
        self.assertEqual(preparation_ratio(self.product), 1)
        self.bom(3)
        self.assertEqual(preparation_ratio(self.product), 1)
        self.bom(4, path='different')
        self.assertEqual(preparation_ratio(self.product), 0)

    def test_other_execution_target_does_not_supply_current_material(self):
        self.owner(self.reserve(self.bom()), split_key='other-target')
        self.assertEqual(preparation_ratio(self.product), 0)

    def test_local_plan_does_not_count_until_actual_legacy_consumption(self):
        disposition = self.reserve(self.bom())
        stock = InventorySnapshot.objects.create(ledger=self.ledger, item=self.material,
            source_app='warehouse-management', warehouse_external_id='test', warehouse_name='测试仓库',
            source_revision=1, qualified_on_hand='10', as_of=timezone.now(), created_by_user_id='manager')
        plan = InventoryReservation.objects.create(ledger=self.ledger, disposition=disposition,
            inventory_snapshot=stock, quantity='10', status='planned', created_by_user_id='manager')
        self.assertEqual(preparation_ratio(self.product), 0)
        plan.status = 'consumed'
        plan.save(update_fields=['status'])
        self.assertEqual(preparation_ratio(self.product), 1)
