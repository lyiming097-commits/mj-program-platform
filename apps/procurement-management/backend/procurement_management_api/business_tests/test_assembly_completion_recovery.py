"""Historical manual output must remain recoverable without registering it twice."""
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.utils import timezone

from .base import ProcurementTests
from ..assembly.models import AssemblyTarget
from ..tasks.models import ProcurementTask, TaskProduct, TaskNodeRecord, TaskFlowCommand
from ..warehouse.finished_inbounds.models import FinishedInboundDispatch


class AssemblyCompletionRecoveryTests(ProcurementTests):
    def setUp(self):
        super().setUp()
        self.product = TaskProduct.objects.get(task_id=self.received_task()['id'])
        self.product.supply = 'make'
        self.product.save(update_fields=['supply'])
        self.target = AssemblyTarget.objects.create(ledger=self.ledger, task_product=self.product,
            name=self.product.item_name, item_code=self.product.item_code, unit=self.product.unit,
            required_quantity=10, manual_completed_quantity=10, created_by_user_id='production')
        self.node = self.history('0', '10')
        mock = patch('procurement_management_api.assembly.completion_inbounds.FinishedInboundClient.options',
            return_value={'companyId': '17', 'companyName': '测试公司',
                          'warehouses': [{'id': '1', 'name': '测试成品仓'}]})
        self.remote = mock.start()
        self.addCleanup(mock.stop)

    def history(self, previous, quantity):
        metadata = {'productId': str(self.product.pk), 'splitKey': '', 'targetId': str(self.target.pk),
            'previousQuantity': previous, 'completedQuantity': quantity,
            'completedDate': timezone.localdate().isoformat(), 'workerUserId': 'production',
            'workerName': 'production', 'note': '历史实物装配完成'}
        return TaskNodeRecord.objects.create(ledger=self.ledger, task=self.product.task, node_id='assembly',
            kind='assembly-manual-completion', result_object=metadata, note=metadata['note'],
            created_by_user_id='production')

    def payload(self, **changes):
        return {'operationId': str(uuid4()),
            'expectedVersion': ProcurementTask.objects.get(pk=self.product.task_id).row_version,
            'productId': str(self.product.pk), 'splitKey': '', 'recordId': str(self.node.pk),
            'warehouseId': '1', 'unitCost': '12.3456', 'zeroCostConfirmed': False,
            'confirmed': True, **changes}

    def recover(self, data=None, **kwargs):
        return self.api('post', f'tasks/{self.product.task_id}/flow/assembly-completion-inbound',
            data or self.payload(), **kwargs)

    def flow(self):
        return self.api('get', f'tasks/{self.product.task_id}/execution-detail')['item']['taskFlow']

    def test_missing_inbound_is_visible_and_can_be_recovered_once(self):
        pending = self.flow()['assemblyExecutions'][0]['pendingCompletionInbounds']
        self.assertEqual(pending[0]['recordId'], str(self.node.pk))
        self.assertEqual(Decimal(pending[0]['quantity']), 10)
        original = self.node.result_object.copy()
        data = self.payload(unitCost='12.34567800')
        result = self.recover(data, user='production')
        with patch('procurement_management_api.assembly.completion_inbounds.FinishedInboundClient.options',
                   side_effect=AssertionError('命令重放不应联网')):
            self.assertEqual(result, self.recover(data, user='production'))
        dispatch = FinishedInboundDispatch.objects.get()
        self.assertEqual(dispatch.assembly_completion_id, self.node.pk)
        self.assertEqual(dispatch.status, 'queued')
        self.assertEqual(Decimal(dispatch.payload['quantity']), 10)
        self.assertEqual(dispatch.payload['unitCost'], '12.345678')
        self.assertEqual(dispatch.payload['registeredDate'], original['completedDate'])
        self.assertEqual(dispatch.payload['handlerUserId'], original['workerUserId'])
        self.target.refresh_from_db()
        self.node.refresh_from_db()
        self.assertEqual(self.target.manual_completed_quantity, 10)
        self.assertEqual(self.node.result_object, original)
        self.assertEqual(TaskNodeRecord.objects.filter(kind='assembly-manual-completion').count(), 1)
        self.assertEqual(self.flow()['assemblyExecutions'][0]['pendingCompletionInbounds'], [])
        self.recover(status=409)
        self.assertEqual(FinishedInboundDispatch.objects.count(), 1)

    def test_partial_history_uses_each_original_delta(self):
        self.node.result_object['completedQuantity'] = '4'
        self.node.save(update_fields=['result_object'])
        second = self.history('4', '10')
        self.recover()
        self.recover(self.payload(recordId=str(second.pk)))
        quantities = [Decimal(row.payload['quantity']) for row in FinishedInboundDispatch.objects.order_by('created_at')]
        self.assertEqual(quantities, [4, 6])

    def test_roles_version_confirmation_and_warehouse_are_validated(self):
        self.recover(user='outsider', status=404)
        for changes, status in [({'expectedVersion': 9999}, 409), ({'confirmed': False}, 400),
                ({'warehouseId': '999'}, 409), ({'unitCost': '0'}, 400), ({'unitCost': '0.0000001'}, 400),
                ({'recordId': str(uuid4())}, 404), ({'splitKey': 'foreign'}, 404)]:
            with self.subTest(changes=changes):
                self.recover(self.payload(**changes), status=status)
        self.assertFalse(FinishedInboundDispatch.objects.exists())

    def test_modified_or_unrelated_history_cannot_generate_stock(self):
        self.node.kind = 'note'
        self.node.save(update_fields=['kind'])
        self.recover(status=404)
        self.node.kind = 'assembly-manual-completion'
        self.node.result_object['productId'] = str(uuid4())
        self.node.save(update_fields=['kind', 'result_object'])
        self.recover(status=404)
        self.assertFalse(FinishedInboundDispatch.objects.exists())

    def test_failure_rolls_back_dispatch_and_command_without_changing_completion(self):
        with patch('procurement_management_api.assembly.completion_inbounds.log', side_effect=RuntimeError('audit failure')):
            with self.assertRaises(RuntimeError):
                self.recover()
        self.assertFalse(FinishedInboundDispatch.objects.exists())
        self.assertFalse(TaskFlowCommand.objects.exists())
        self.target.refresh_from_db()
        self.assertEqual(self.target.manual_completed_quantity, 10)

    def test_reduced_actual_completion_does_not_reissue_historical_quantity(self):
        self.target.manual_completed_quantity = 6
        self.target.save(update_fields=['manual_completed_quantity'])
        self.recover(status=409)
        self.assertFalse(FinishedInboundDispatch.objects.exists())
