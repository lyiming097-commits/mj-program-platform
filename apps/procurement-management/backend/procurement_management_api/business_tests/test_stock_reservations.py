from decimal import Decimal
from unittest.mock import patch
from django.utils import timezone
from django.test import TransactionTestCase
from .base import ProcurementTests, ProcurementMixin


class ProcurementReservationTests(ProcurementTests):
    def test_warehouse_available_fact_is_authoritative_and_not_subtracted_twice(self):
        from ..inventory.models import WarehouseInventoryFact
        from ..inventory.queries import available
        fact = WarehouseInventoryFact.objects.create(company_external_id='1', company_name='验收公司',
            warehouse_external_id='1', warehouse_name='验收仓库', material_external_id='1',
            item=self.item, item_code=self.item.code, item_name=self.item.name, unit='件',
            qualified_on_hand='10', reserved_quantity='1', business_reserved_quantity='7',
            available_quantity='2', allocatable=True, content_signature='test', as_of=timezone.now(),
            created_by_user_id='test')
        self.assertEqual(available(fact), Decimal('2'))


class PersistentReservationTests(ProcurementMixin, TransactionTestCase):
    def test_unknown_prepare_conflict_stays_recoverable_but_atomic_rejection_is_terminal(self):
        from uuid import uuid4
        from ..tasks.models import ProcurementTask
        from ..warehouse_sync.reservations.coordinator import prepare_and_apply
        from ..warehouse_sync.reservations.models import WarehouseReservationCommand
        from ..shared.errors import DomainError
        class Warehouse:
            def command(self, action, payload, operator):
                raise DomainError('原命令须核对', code=code, status=409)
        for code, expected in [('IDEMPOTENCY_CONFLICT', 'preparing'), ('BINDING_CHANGED', 'failed')]:
            task = ProcurementTask.objects.get(pk=self.received_task()['id'])
            key = str(uuid4())
            with self.subTest(code=code), self.assertRaises(DomainError):
                prepare_and_apply(self.ctx('buyer'), task,
                    {'key':key, 'ledgerId':str(self.ledger.pk), 'companyId':'17', 'owners':[]},
                    operation='test', data={}, local_apply=lambda command: {}, client=Warehouse())
            self.assertEqual(WarehouseReservationCommand.objects.get(pk=key).status, expected)

    def test_stock_confirmation_requires_a_reviewed_live_preview(self):
        from uuid import uuid4
        task = self.received_task()
        response = self.api('post', f"tasks/{task['id']}/flow/preparation", {
            'operationId': str(uuid4()), 'expectedVersion': task['version'], 'productId': task['products'][0]['id'],
            'action': 'stock', 'quantity': '8', 'registeredDate': self.due, 'handlerUserId': 'buyer'}, user='buyer', status=409)
        self.assertEqual(response['code'], 'LIVE_INVENTORY_REQUIRED')

    def test_stock_confirmation_replays_and_exposes_real_reservation_facts(self):
        from uuid import uuid4
        task = self.received_task()
        self.default_warehouse.set_stock(self.item, '10')
        preview = self.api('post', f"tasks/{task['id']}/stock-reservation-preview", {
            'expectedVersion': task['version'], 'productId': task['products'][0]['id']}, user='buyer')['item']
        body = {'operationId': str(uuid4()), 'expectedVersion': task['version'], 'productId': task['products'][0]['id'],
            'action': 'stock', 'quantity': '8', 'registeredDate': self.due, 'handlerUserId': 'buyer', 'completed': True,
            'inventorySignature': preview['inventorySignature'], 'warehouseIds': preview['warehouseIds']}
        class Warehouse:
            def command(self, action, payload, operator):
                self_outer.assertFalse(__import__('django.db', fromlist=['connection']).connection.in_atomic_block)
                return {'key': payload['key'], 'status': 'prepared' if action == 'prepare' else 'confirmed', 'owners': [
                    {**owner, 'id': '501', 'ledgerId': payload['ledgerId'], 'companyId': payload['companyId'], 'version': '1',
                     'status': 'prepared' if action == 'prepare' else 'active', 'requestedQuantity': '8.000000',
                     'reservedQuantity': '8.000000', 'consumedQuantity': '0.000000', 'releasedQuantity': '0.000000',
                     'inTransitQuantity': '0.000000', 'factRevision': '1', 'documents': [], 'allocations': [
                         {'kind': 'outbound', 'heldQuantity': '8.000000', 'consumedQuantity': '0.000000'}]}
                    for owner in payload['owners']]}
        self_outer = self
        with patch('procurement_management_api.warehouse_sync.reservations.coordinator.ReservationClient', return_value=Warehouse()):
            first = self.api('post', f"tasks/{task['id']}/flow/preparation", body, user='buyer')['item']
            second = self.api('post', f"tasks/{task['id']}/flow/preparation", body, user='buyer')['item']
        self.assertEqual(first, second)
        self.assertEqual(first['reservationStatus'], 'confirmed')
        flow = self.api('get', f"tasks/{task['id']}/execution-detail", user='buyer')['item']['taskFlow']
        self.assertEqual(flow['warehouseReservations'][0]['reservedQuantity'], '8.000000')
        self.assertEqual(flow['warehouseReservations'][0]['consumedQuantity'], '0.000000')
        self.assertEqual(flow['products'][0]['preparationPercent'], 80)
        self.assertEqual(next(row for row in flow['nodes'] if row['id'] == 'purchase')['percent'], 80)

    def test_existing_worker_recovers_staged_commands_without_creating_a_new_reservation(self):
        from uuid import uuid4
        from ..warehouse_sync.runner import tick
        from ..warehouse_sync.reservations.models import WarehouseReservationCommand
        task = self.received_task()
        key = uuid4()
        row = WarehouseReservationCommand.objects.create(id=key, ledger=self.ledger, task_id=task['id'],
            signature='test', operation='test', payload={'key': str(key)}, operator={}, status='staged',
            local_result={'saved': True}, created_by_user_id='buyer')
        class Warehouse:
            def command(self, action, payload, operator):
                self_outer.assertEqual((action, payload['key']), ('confirm', str(key)))
                return {'key': str(key), 'status': 'confirmed', 'owners': []}
        self_outer = self
        tick(reservation_client=Warehouse())
        row.refresh_from_db()
        self.assertEqual(row.status, 'confirmed')

    def test_confirm_timeout_keeps_a_durable_staged_command_and_retries_same_key(self):
        from uuid import uuid4
        from ..tasks.models import ProcurementTask
        from ..warehouse_sync.reservations.coordinator import prepare_and_apply, recover
        from ..warehouse_sync.reservations.models import WarehouseReservationCommand
        from ..shared.errors import DomainError
        task = ProcurementTask.objects.get(pk=self.received_task()['id'])
        key = str(uuid4())
        payload = {'key': key, 'ledgerId': str(self.ledger.pk), 'companyId': '1',
            'scopeSignature': 'binding-v1', 'owners': []}
        class Warehouse:
            def __init__(self):
                self.calls, self.fail = [], True
            def command(self, action, body, operator):
                self_outer.assertFalse(__import__('django.db', fromlist=['connection']).connection.in_atomic_block)
                self.calls.append((action, body['key']))
                if action == 'confirm' and self.fail:
                    raise DomainError('响应丢失', code='WAREHOUSE_UNAVAILABLE', status=503)
                return {'key': body['key'], 'status': 'prepared' if action == 'prepare' else 'confirmed', 'owners': []}
        self_outer, client = self, Warehouse()
        result = prepare_and_apply(self.ctx('buyer'), task, payload, operation='test', data={},
            local_apply=lambda command: {'saved': True}, client=client)
        self.assertEqual(result['reservationStatus'], 'staged')
        self.assertEqual(WarehouseReservationCommand.objects.get(pk=key).status, 'staged')
        client.fail = False
        recover(key, client=client)
        self.assertEqual(WarehouseReservationCommand.objects.get(pk=key).status, 'confirmed')
        self.assertEqual(client.calls, [('prepare', key), ('confirm', key), ('confirm', key)])
