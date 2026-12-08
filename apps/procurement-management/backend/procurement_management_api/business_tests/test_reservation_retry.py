from uuid import uuid4
from unittest.mock import patch

from django.test import TransactionTestCase

from .base import ProcurementMixin
from ..shared.errors import DomainError
from ..tasks.models import ProcurementTask
from ..warehouse_sync.reservations import state
from ..warehouse_sync.reservations.coordinator import prepare_and_apply
from ..warehouse_sync.reservations.models import WarehouseReservationCommand


class ReservationRetryTests(ProcurementMixin, TransactionTestCase):
    def stock_request(self):
        task = self.received_task()
        self.default_warehouse.set_stock(self.item, '10')
        preview = self.api('post', f"tasks/{task['id']}/stock-reservation-preview", {
            'expectedVersion': task['version'], 'productId': task['products'][0]['id']}, user='buyer')['item']
        return task, {'operationId': str(uuid4()), 'expectedVersion': task['version'],
            'productId': task['products'][0]['id'], 'action': 'stock', 'quantity': '8',
            'registeredDate': self.due, 'handlerUserId': 'buyer',
            'inventorySignature': preview['inventorySignature'], 'warehouseIds': preview['warehouseIds']}

    def assert_status(self, detail, key, status):
        self.assertEqual(detail['reservationCommandId'], str(key))
        self.assertEqual(detail['reservationStatus'], status)
        self.assertEqual(detail['reservationRetryAllowed'], status in ('cancelled', 'failed'))

    def test_local_rejection_reports_cancelled_and_modified_request_requires_a_new_key(self):
        task, body = self.stock_request()
        path = f"tasks/{task['id']}/flow/preparation"
        with patch('procurement_management_api.tasks.flow_services._execute',
                side_effect=DomainError('已下发的生产单不可调整', code='EXECUTION_LOCKED', status=409)):
            error = self.api('post', path, body, user='buyer', status=409)
        self.assertEqual(error['code'], 'EXECUTION_LOCKED')
        self.assert_status(error['detail'], body['operationId'], 'cancelled')
        self.assertEqual(self.api('get', f"tasks/{task['id']}/execution-detail", user='buyer')['item']['taskFlow']['preparations'], [])
        conflict = self.api('post', path, {**body, 'quantity': '7'}, user='buyer', status=409)
        self.assertEqual(conflict['code'], 'IDEMPOTENCY_CONFLICT')
        self.assert_status(conflict['detail'], body['operationId'], 'cancelled')
        cancelled = self.api('post', path, body, user='buyer', status=409)
        self.assertEqual(cancelled['code'], 'COMMAND_CANCELLED')
        self.assert_status(cancelled['detail'], body['operationId'], 'cancelled')
        retry = {**body, 'operationId': str(uuid4()), 'quantity': '7'}
        result = self.api('post', path, retry, user='buyer')['item']
        self.assertEqual(result['reservationStatus'], 'confirmed')
        self.assertEqual(self.api('post', path, retry, user='buyer')['item'], result)
        flow = self.api('get', f"tasks/{task['id']}/execution-detail", user='buyer')['item']['taskFlow']
        self.assertEqual(len(flow['preparations']), 1)
        self.assertEqual(flow['warehouseReservations'][0]['reservedQuantity'], '7.000000')
        self.assertEqual(WarehouseReservationCommand.objects.count(), 2)

    def test_atomic_prepare_rejection_reports_failed(self):
        task, body = self.stock_request()
        with patch('procurement_management_api.warehouse_sync.reservations.client.ReservationClient.command',
                side_effect=DomainError('库存不足', code='INSUFFICIENT_STOCK', status=409)):
            error = self.api('post', f"tasks/{task['id']}/flow/preparation", body, user='buyer', status=409)
        self.assert_status(error['detail'], body['operationId'], 'failed')

    def test_failed_compensation_stays_locked_and_original_request_can_recover(self):
        task, body = self.stock_request()
        path = f"tasks/{task['id']}/flow/preparation"
        warehouse = self.reservation_warehouse.command

        def command(action, payload, operator):
            if action == 'cancel-prepared':
                raise DomainError('补偿响应丢失', code='WAREHOUSE_UNAVAILABLE', status=503)
            return warehouse(action, payload, operator)

        with patch('procurement_management_api.tasks.flow_services._execute',
                side_effect=DomainError('执行单已锁定', code='EXECUTION_LOCKED', status=409)), patch(
                'procurement_management_api.warehouse_sync.reservations.client.ReservationClient.command', side_effect=command):
            error = self.api('post', path, body, user='buyer', status=409)
        self.assert_status(error['detail'], body['operationId'], 'compensating')
        conflict = self.api('post', path, {**body, 'quantity': '7'}, user='buyer', status=409)
        self.assert_status(conflict['detail'], body['operationId'], 'compensating')
        result = self.api('post', path, body, user='buyer')['item']
        self.assertEqual(result['reservationStatus'], 'cancelled')
        self.assertEqual(WarehouseReservationCommand.objects.count(), 1)
        self.assertEqual(self.api('get', f"tasks/{task['id']}/execution-detail", user='buyer')['item']['taskFlow']['preparations'], [])

    def test_conflict_status_is_only_available_to_the_original_task_and_identity(self):
        task = ProcurementTask.objects.get(pk=self.received_task()['id'])
        ctx = self.ctx('buyer')
        key = str(uuid4())
        payload = {'key': key, 'ledgerId': str(self.ledger.pk), 'companyId': '17', 'owners': []}
        row = state.begin(ctx, task, payload, 'task-preparation', {'quantity': '8'})
        row.status = 'cancelled'
        row.save()
        other_task = ProcurementTask.objects.get(pk=self.received_task()['id'])
        for caller, target, operation in [(self.ctx('admin'), task, 'task-preparation'),
                (self.ctx('buyer', actor='admin'), task, 'task-preparation'),
                (ctx, other_task, 'task-preparation'), (ctx, task, 'bom-confirm')]:
            with self.subTest(user=caller.user_id, task=target.pk, operation=operation), self.assertRaises(DomainError) as caught:
                state.begin(caller, target, payload, operation, {'quantity': '7'})
            self.assertEqual(caught.exception.code, 'IDEMPOTENCY_CONFLICT')
            self.assertIsNone(caught.exception.detail)

    def test_conflict_after_local_commit_cannot_allow_a_fresh_command(self):
        task = ProcurementTask.objects.get(pk=self.received_task()['id'])
        key = str(uuid4())
        payload = {'key': key, 'ledgerId': str(self.ledger.pk), 'companyId': '17', 'owners': []}

        class Warehouse:
            def command(self, action, payload, operator):
                if action == 'confirm':
                    raise DomainError('响应丢失', code='WAREHOUSE_UNAVAILABLE', status=503)
                return {'status': 'prepared', 'owners': []}

        result = prepare_and_apply(self.ctx('buyer'), task, payload, operation='task-preparation',
            data={'quantity': '8'}, local_apply=lambda row: {'saved': True}, client=Warehouse())
        self.assertEqual(result['reservationStatus'], 'staged')
        with self.assertRaises(DomainError) as caught:
            state.begin(self.ctx('buyer'), task, payload, 'task-preparation', {'quantity': '7'})
        self.assert_status(caught.exception.detail, key, 'staged')
