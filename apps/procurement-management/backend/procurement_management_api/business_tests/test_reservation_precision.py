from uuid import uuid4
from decimal import Decimal
from django.test import TransactionTestCase
from .base import ProcurementMixin


class ReservationPrecisionTests(ProcurementMixin, TransactionTestCase):
    def test_stock_registration_keeps_six_decimal_quantity_after_refresh(self):
        task = self.received_task()
        self.default_warehouse.set_stock(self.item, '1')
        preview = self.api('post', f"tasks/{task['id']}/stock-reservation-preview", {
            'expectedVersion': task['version'], 'productId': task['products'][0]['id']}, user='buyer')['item']
        saved = self.api('post', f"tasks/{task['id']}/flow/preparation", {
            'operationId':str(uuid4()), 'expectedVersion':task['version'], 'productId':task['products'][0]['id'],
            'inventorySignature': preview['inventorySignature'], 'warehouseIds': preview['warehouseIds'],
            'action':'stock', 'quantity':'0.000001', 'registeredDate':self.due, 'handlerUserId':'buyer'}, user='buyer')['item']
        self.assertEqual(Decimal(saved['quantity']), Decimal('0.000001'))
        flow = self.api('get', f"tasks/{task['id']}/execution-detail", user='buyer')['item']['taskFlow']
        self.assertEqual(Decimal(flow['preparations'][0]['quantity']), Decimal('0.000001'))
        self.assertEqual(Decimal(flow['products'][0]['remainingQuantity']), Decimal('9.999999'))
