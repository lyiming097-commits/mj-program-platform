"""Unstored finished goods are registered without reserving existing stock."""
from decimal import Decimal
from unittest.mock import Mock, patch
from uuid import uuid4

from ..purchases.models import PurchaseOrder
from ..shared.errors import DomainError
from ..tasks.models import TaskFlowCommand, TaskNodeRecord, TaskPreparationRegistration
from ..warehouse.finished_inbounds.models import FinishedInboundDispatch
from ..warehouse_sync.reservations.history.collect import collect
from ..warehouse_sync.reservations.models import WarehouseReservationCommand, WarehouseReservationOwner
from .base import ProcurementTests


class FinishedInboundEntryTests(ProcurementTests):
    def setUp(self):
        super().setUp()
        self.task_data = self.received_task()
        self.path = f"tasks/{self.task_data['id']}/flow/finished-inbound"
        self.default_warehouse.set_stock(self.item, '0')
        self.warehouse_client = Mock()
        self.warehouse_client.options.return_value = {'companyId': '17', 'companyName': '测试主体',
            'warehouses': [{'id': '12', 'name': '成品仓库'}]}
        client_patch = patch('procurement_management_api.warehouse.finished_inbounds.services.FinishedInboundClient',
                             return_value=self.warehouse_client)
        client_patch.start()
        self.addCleanup(client_patch.stop)

    def body(self, **changes):
        return {
            'operationId': str(uuid4()),
            'expectedVersion': self.task(self.task_data['id'])['version'],
            'productId': self.task_data['products'][0]['id'],
            'action': 'stock', 'quantity': '4.000001',
            'registeredDate': self.due, 'handlerUserId': 'buyer',
            'note': '已有实物成品，尚未入库', 'warehouseId': '12',
            'unitCost': '2.5000', 'zeroCostConfirmed': False, **changes,
        }

    def save(self, body=None, **options):
        return self.api('post', self.path, body or self.body(), user='buyer', **options)

    def test_zero_stock_registration_never_reads_or_reserves_stock_and_keeps_zero_progress(self):
        with patch('procurement_management_api.warehouse_sync.client.WarehouseClient.page',
                   side_effect=AssertionError('成品入库登记不读取已有库存')):
            saved = self.save()['item']
        row = TaskPreparationRegistration.objects.get(pk=saved['id'])
        self.assertEqual(row.quantity, Decimal('4.000001'))
        self.assertEqual(row.details['stockPurpose'], 'finished-inbound')
        self.assertFalse(row.details['completed'])
        self.assertIn('成品入库', row.node_record.note)
        self.assertFalse(WarehouseReservationCommand.objects.exists())
        self.assertFalse(WarehouseReservationOwner.objects.exists())
        self.assertFalse(PurchaseOrder.objects.exists())
        dispatch = FinishedInboundDispatch.objects.get(registration=row)
        self.assertEqual(dispatch.status, 'queued')
        self.assertEqual(dispatch.payload['warehouseId'], '12')
        self.assertEqual(dispatch.payload['unitCost'], '2.5000')
        self.assertEqual(saved['warehouseDispatch']['id'], str(dispatch.pk))
        flow = self.api('get', f"tasks/{self.task_data['id']}/execution-detail")['item']['taskFlow']
        self.assertEqual(flow['products'][0]['preparationPercent'], 0)
        self.assertEqual(flow['products'][0]['remainingQuantity'], '5.999999')
        plans, conflicts = collect([self.ledger.pk])
        self.assertEqual(plans, [], '待入库登记不能被历史库存核对转换为预留')
        self.assertEqual(conflicts, [])

    def test_replay_quota_and_version_protect_registration(self):
        body = self.body()
        saved = self.save(body)['item']
        self.assertEqual(self.save({**body, 'unitCost': '2.50000000'})['item'], saved)
        self.warehouse_client.options.reset_mock()
        self.assertEqual(self.save(body)['item'], saved)
        self.warehouse_client.options.assert_not_called()
        self.assertEqual(TaskPreparationRegistration.objects.count(), 1)
        self.assertEqual(FinishedInboundDispatch.objects.count(), 1)
        self.assertEqual(self.save({**body, 'quantity': '5'}, status=409)['code'], 'IDEMPOTENCY_CONFLICT')
        self.save({**body, 'operationId': str(uuid4())}, status=409)
        self.assertEqual(self.save(self.body(quantity='6'), status=409)['code'], 'PREPARATION_QUOTA_EXCEEDED')
        self.save(self.body(quantity='5.999999'))
        self.assertEqual(sum(TaskPreparationRegistration.objects.values_list('quantity', flat=True)), Decimal('10'))

    def test_unauthorized_or_invalid_input_creates_nothing(self):
        body = self.body()
        self.api('post', self.path, body, user='outsider', status=404)
        for changes in ({'action': 'finished'}, {'reserveQuantity': '1'}, {'handlerUserId': 'unknown'},
                        {'quantity': '0'}, {'quantity': '0.0000001'}):
            with self.subTest(changes=changes):
                self.save({**body, **changes}, status=400)
        self.assertFalse(TaskPreparationRegistration.objects.exists())
        self.assertFalse(WarehouseReservationCommand.objects.exists())

    def test_registration_failure_rolls_back_task_record_and_command(self):
        initial_version = self.task(self.task_data['id'])['version']
        with patch('procurement_management_api.tasks.flow_services.log', side_effect=RuntimeError('rollback')):
            with self.assertRaises(RuntimeError):
                self.save()
        self.assertEqual(self.task(self.task_data['id'])['version'], initial_version)
        self.assertFalse(TaskPreparationRegistration.objects.exists())
        self.assertFalse(TaskNodeRecord.objects.filter(kind='preparation').exists())
        self.assertFalse(TaskFlowCommand.objects.exists())
        self.assertFalse(FinishedInboundDispatch.objects.exists())

    def test_new_registration_automatically_uses_existing_dispatch_and_keeps_progress_zero(self):
        self.save()
        dispatch = FinishedInboundDispatch.objects.get()
        self.assertEqual(dispatch.payload['quantity'], '4.000001')
        self.assertEqual(dispatch.status, 'queued')
        self.assertFalse(WarehouseReservationCommand.objects.exists())
        flow = self.api('get', f"tasks/{self.task_data['id']}/execution-detail")['item']['taskFlow']
        self.assertEqual(flow['products'][0]['preparationPercent'], 0)

    def test_six_place_cost_is_pushed_to_warehouse_and_replays_without_rounding(self):
        body = self.body(unitCost='2.50000100')
        saved = self.save(body)['item']
        dispatch = FinishedInboundDispatch.objects.get()
        self.assertEqual(dispatch.payload['unitCost'], '2.500001')
        self.assertEqual(self.save({**body, 'unitCost': '2.500001'})['item'], saved)
        self.assertEqual(self.save({**body, 'unitCost': '2.500002'}, status=409)['code'],
                         'IDEMPOTENCY_CONFLICT')
        self.assertEqual(FinishedInboundDispatch.objects.count(), 1)

    def test_target_options_require_task_write_permission(self):
        path = f"tasks/{self.task_data['id']}/finished-inbound-options"
        self.assertEqual(self.api('get', path, user='buyer')['item'], self.warehouse_client.options.return_value)
        self.api('get', path, user='buyer2')
        self.warehouse_client.options.reset_mock()
        self.api('get', path, user='outsider', status=404)
        self.warehouse_client.options.assert_not_called()

    def test_missing_invalid_cost_and_warehouse_never_leave_an_unqueued_registration(self):
        for changes, status in (({'unitCost': ''}, 400), ({'unitCost': '-1'}, 400),
                ({'unitCost': '1.0000001'}, 400), ({'unitCost': '0'}, 400),
                ({'warehouseId': ''}, 400), ({'warehouseId': '99'}, 409)):
            with self.subTest(changes=changes):
                self.save(self.body(**changes), status=status)
        body = self.body()
        del body['unitCost']
        self.save(body, status=400)
        self.assertFalse(TaskPreparationRegistration.objects.exists())
        self.assertFalse(FinishedInboundDispatch.objects.exists())
        self.save(self.body(unitCost='0.00000000', zeroCostConfirmed=True))

    def test_unavailable_target_options_creates_no_partial_registration(self):
        self.warehouse_client.options.side_effect = DomainError('仓储目标范围暂不可用', status=503)
        self.save(status=503)
        self.assertFalse(TaskPreparationRegistration.objects.exists())
        self.assertFalse(TaskFlowCommand.objects.exists())
        self.assertFalse(FinishedInboundDispatch.objects.exists())

    def test_warehouse_failure_keeps_the_saved_registration_and_original_request(self):
        from ..warehouse.finished_inbounds.worker import execute
        body = self.body()
        saved = self.save(body)['item']
        dispatch = FinishedInboundDispatch.objects.get()
        transport = Mock()
        transport.status.side_effect = DomainError('仓储暂不可用', status=503)
        execute(dispatch.pk, client=transport)
        dispatch.refresh_from_db()
        self.assertEqual(dispatch.status, 'retry_wait')
        self.assertEqual(dispatch.registration_id, TaskPreparationRegistration.objects.get().pk)
        self.warehouse_client.options.side_effect = DomainError('仓储仍然离线', status=503)
        self.assertEqual(self.save(body)['item'], saved)
        self.assertEqual(FinishedInboundDispatch.objects.count(), 1)

    def test_enqueue_failure_rolls_back_registration_and_task_version(self):
        version = self.task(self.task_data['id'])['version']
        with patch('procurement_management_api.warehouse.finished_inbounds.services.log', side_effect=RuntimeError('queue failed')):
            with self.assertRaises(RuntimeError):
                self.save()
        self.assertEqual(self.task(self.task_data['id'])['version'], version)
        self.assertFalse(TaskPreparationRegistration.objects.exists())
        self.assertFalse(FinishedInboundDispatch.objects.exists())

