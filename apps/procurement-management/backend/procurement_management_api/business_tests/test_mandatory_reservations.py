"""Public stock preparation always reserves, including newly created ledgers."""
from uuid import uuid4
from decimal import Decimal
from unittest.mock import patch

from django.test import TransactionTestCase

from .base import ProcurementMixin
from .parts_warehouse import PartsWarehouse
from ..catalogs.models import Ledger
from ..shared.errors import DomainError
from ..tasks.models import TaskPreparationRegistration
from ..warehouse_sync.reservations.models import WarehouseReservationCommand, WarehouseReservationOwner


class MandatoryReservationTests(ProcurementMixin, TransactionTestCase):
    def preview(self, task):
        return self.api('post', f"tasks/{task['id']}/stock-reservation-preview", {
            'expectedVersion': task['version'], 'productId': task['products'][0]['id']}, user='buyer')['item']

    def body(self, task, preview):
        return {'operationId': str(uuid4()), 'expectedVersion': task['version'],
            'productId': task['products'][0]['id'], 'action': 'stock', 'quantity': '8',
            'registeredDate': self.due, 'handlerUserId': 'buyer',
            'inventorySignature': preview['inventorySignature'], 'warehouseIds': preview['warehouseIds']}

    def save(self, task, body, *, status=200):
        return self.api('post', f"tasks/{task['id']}/flow/preparation", body, user='buyer', status=status)

    def test_existing_and_new_ledgers_reserve_without_any_configuration(self):
        initial = self.ledger
        new = Ledger.objects.create(code='NEW', name='新建账套', subject_id='19', created_by_user_id='manager')
        for ledger in [initial, self.other, new]:
            with self.subTest(ledger=ledger.code):
                self.ledger = ledger
                remote = PartsWarehouse(ledger, lambda: [self.item])
                remote.set_stock(self.item, '10')
                self.reservation_warehouse.stock = remote
                with patch('procurement_management_api.warehouse_sync.client.WarehouseClient.page', side_effect=remote.page):
                    task = self.received_task()
                    body = self.body(task, self.preview(task))
                    saved = self.save(task, body)['item']
                    self.assertEqual(saved['reservationStatus'], 'confirmed')
                    calls = len(self.reservation_warehouse.calls)
                    self.assertEqual(self.save(task, body)['item'], saved)
                    self.assertEqual(len(self.reservation_warehouse.calls), calls)
                    flow = self.api('get', f"tasks/{task['id']}/execution-detail", user='buyer')['item']['taskFlow']
                self.assertNotIn('reservationMode', flow)
                self.assertEqual(flow['products'][0]['preparationPercent'], 80)
                self.assertEqual(flow['preparations'][0]['warehouseReservationKey'], 'stock:' + body['operationId'])
                self.assertEqual(Decimal(remote.business_reserved[str(self.item.pk), '1']), Decimal(8))
                self.assertEqual(remote.stock[str(self.item.pk), '1'], '10')
        self.ledger = initial

    def test_unavailable_warehouse_preserves_original_request_without_local_only_save(self):
        task = self.received_task()
        self.default_warehouse.set_stock(self.item, '10')
        body = self.body(task, self.preview(task))
        with patch('procurement_management_api.warehouse_sync.reservations.client.ReservationClient.command',
                side_effect=DomainError('仓储暂不可用', code='WAREHOUSE_UNAVAILABLE', status=503)):
            self.assertEqual(self.save(task, body, status=503)['code'], 'WAREHOUSE_UNAVAILABLE')
        self.assertFalse(TaskPreparationRegistration.objects.exists())
        self.assertFalse(WarehouseReservationOwner.objects.exists())
        self.assertEqual(WarehouseReservationCommand.objects.get(pk=body['operationId']).status, 'preparing')
        self.assertEqual(self.save(task, body)['item']['reservationStatus'], 'confirmed')
        self.assertEqual(TaskPreparationRegistration.objects.count(), 1)

    def test_missing_binding_blocks_preparation_without_creating_a_local_plan(self):
        task = self.received_task()
        self.default_warehouse.set_stock(self.item, '10')
        body = self.body(task, self.preview(task))
        with patch('procurement_management_api.warehouse_sync.reservations.bindings.WarehouseClient.page',
                side_effect=DomainError('尚未绑定仓储公司', code='BINDING_REQUIRED', status=409)):
            self.assertEqual(self.save(task, body, status=409)['code'], 'BINDING_REQUIRED')
        self.assertFalse(TaskPreparationRegistration.objects.exists())
        self.assertFalse(WarehouseReservationCommand.objects.exists())

    def test_partial_reservation_preserves_quota_for_only_the_remaining_purchase(self):
        from ..purchases.models import PurchaseOrder
        task = self.received_task()
        self.default_warehouse.set_stock(self.item, '10')
        body = {**self.body(task, self.preview(task)), 'quantity': '4'}
        first = self.save(task, body)['item']
        self.assertEqual(self.save(task, body)['item'], first)
        current = self.task(task['id'])
        purchase = {'operationId': str(uuid4()), 'expectedVersion': current['version'],
            'productId': task['products'][0]['id'], 'action': 'finished', 'quantity': '7',
            'registeredDate': self.due, 'handlerUserId': 'buyer',
            'supplierProfileId': str(self.profile.pk), 'requiredDate': self.due, 'unitPrice': '12.5'}
        self.assertEqual(self.save(current, purchase, status=409)['code'], 'PREPARATION_QUOTA_EXCEEDED')
        self.assertFalse(PurchaseOrder.objects.exists())
        result = self.save(current, {**purchase, 'operationId': str(uuid4()), 'quantity': '6'})['item']
        order = PurchaseOrder.objects.get(pk=result['executionRefs'][0]['id'])
        self.assertEqual(order.lines.get().quantity, Decimal(6))
        flow = self.api('get', f"tasks/{task['id']}/execution-detail")['item']['taskFlow']
        self.assertEqual(flow['products'][0]['preparationPercent'], 40)
        self.assertEqual(len(flow['preparations']), 2)
