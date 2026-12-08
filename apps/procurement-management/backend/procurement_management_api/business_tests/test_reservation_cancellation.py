"""Public task commands keep cancellation durable when its response is lost."""
from uuid import uuid4
from unittest.mock import patch
from django.test import TransactionTestCase
from .base import ProcurementMixin
from ..shared.errors import DomainError


class ReservationCancellationTests(ProcurementMixin, TransactionTestCase):
    def test_cancel_timeout_freezes_edits_and_retries_original_command(self):
        from ..warehouse_sync.reservations.models import WarehouseReservationCommand
        from ..warehouse_sync.reservations.worker import tick
        task = self.received_task()
        self.default_warehouse.set_stock(self.item, '10')
        preview = self.api('post', f"tasks/{task['id']}/stock-reservation-preview", {
            'expectedVersion': task['version'], 'productId': task['products'][0]['id']}, user='buyer')['item']
        class Warehouse:
            facts_row = None
            fail = True
            cancel_keys = []
            def command(self, action, payload, operator):
                if action == 'prepare':
                    self.facts_row = {**payload['owners'][0], 'id': '501', 'ledgerId': payload['ledgerId'],
                        'companyId': payload['companyId'], 'scopeSignature': payload['scopeSignature'], 'version': '1',
                        'status': 'prepared', 'requestedQuantity': '8.000000', 'reservedQuantity': '8.000000',
                        'consumedQuantity': '0.000000', 'releasedQuantity': '0.000000', 'inTransitQuantity': '0.000000',
                        'factRevision': '1', 'allocations': [], 'documents': []}
                if action == 'cancel':
                    self.cancel_keys.append(payload['key'])
                    if self.fail:
                        raise DomainError('取消响应未知', code='WAREHOUSE_UNAVAILABLE', status=503)
                    self.facts_row = {**self.facts_row, 'status':'cancelled', 'reservedQuantity':'0.000000',
                        'releasedQuantity':'8.000000', 'factRevision':'2'}
                elif action == 'confirm':
                    self.facts_row['status'] = 'active'
                return {'key':payload['key'], 'status':'prepared' if action == 'prepare' else 'confirmed', 'owners':[self.facts_row]}
            def facts(self, *args, **kwargs):
                return [self.facts_row]
        client, key = Warehouse(), str(uuid4())
        with patch('procurement_management_api.warehouse_sync.reservations.coordinator.ReservationClient', return_value=client):
            saved = self.api('post', f"tasks/{task['id']}/flow/preparation", {
                'operationId':str(uuid4()), 'expectedVersion':task['version'], 'productId':task['products'][0]['id'],
                'action':'stock', 'quantity':'8', 'registeredDate':self.due, 'handlerUserId':'buyer',
                'warehouseIds':preview['warehouseIds'], 'inventorySignature':preview['inventorySignature']}, user='buyer')['item']
        body = {'operationId':key, 'expectedVersion':saved['taskVersion'], 'companyId':preview['companyId'], 'ledgerId':str(self.ledger.pk),
            'owners':[{'ownerKey':client.facts_row['ownerKey'], 'version':'1'}], 'reason':'取消未领用需求'}
        with patch('procurement_management_api.warehouse_sync.reservations.client.ReservationClient.command', side_effect=client.command):
            pending = self.api('post', f"tasks/{task['id']}/stock-reservations/cancel", body, user='buyer')['item']
        self.assertEqual(pending['reservationStatus'], 'preparing')
        client.fail = False
        from datetime import timedelta
        from django.utils import timezone
        retry_at = timezone.now()+timedelta(seconds=31)
        with patch('django.utils.timezone.now', return_value=retry_at):
            tick(client=client)
        command = WarehouseReservationCommand.objects.get(pk=key)
        self.assertEqual(command.status, 'confirmed', command.error)
        self.assertEqual(client.cancel_keys, [key, key])
        flow = self.api('get', f"tasks/{task['id']}/execution-detail", user='buyer')['item']['taskFlow']
        self.assertEqual(flow['warehouseReservations'][0]['releasedQuantity'], '8.000000')
        self.assertEqual(flow['warehouseReservations'][0]['reservedQuantity'], '0.000000')
        from decimal import Decimal
        self.assertEqual(Decimal(flow['products'][0]['remainingQuantity']), Decimal('10'))

