from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import Mock
from uuid import uuid4
from django.db import connection, connections
from django.test import TransactionTestCase
from ..access.queries import AccessContext
from ..shared.errors import DomainError
from ..tasks.models import TaskPreparationRegistration
from ..warehouse.finished_inbounds.models import FinishedInboundDispatch
from ..warehouse.finished_inbounds.services import request_dispatch
from ..warehouse.finished_inbounds.worker import claim
from .base import ProcurementMixin, organization


@skipUnless(connection.vendor == 'postgresql', 'PostgreSQL row locks')
class FinishedInboundConcurrencyTests(ProcurementMixin, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.task_data = self.received_task()
        self.reg = self.legacy_stock_registration(self.task_data, '4')
        self.body = {'operationId': str(uuid4()), 'expectedVersion': self.task(self.task_data['id'])['version'],
            'registrationVersion': str(self.reg.row_version), 'warehouseId': '12', 'unitCost': '2', 'note': ''}
        self.ctx = AccessContext('buyer', 'buyer', False, False, frozenset({'purchaser'}), *organization())

    def test_concurrent_requests_reuse_command_and_only_one_worker_claims(self):
        gate = Barrier(2)
        def enqueue(_):
            try:
                client = Mock()
                client.options.return_value = {'companyId': '11', 'companyName': '验收公司', 'warehouses': [{'id': '12', 'name': '成品库'}]}
                gate.wait(timeout=10)
                return request_dispatch(self.ctx, self.reg.task_id, self.reg.pk, self.body, client=client)['id']
            finally: connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(enqueue, range(2)))
        self.assertEqual(results[0], results[1])
        self.assertEqual(FinishedInboundDispatch.objects.count(), 1)
        gate = Barrier(2)
        def acquire(_):
            try:
                gate.wait(timeout=10)
                return claim(results[0]) is not None
            finally: connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            owners = list(pool.map(acquire, range(2)))
        self.assertEqual(owners.count(True), 1)

    def test_parallel_push_pull_apply_the_same_fact_once(self):
        from django.utils import timezone
        from ..shared.services import signature
        from ..warehouse.feedback import receive_feedback
        from ..warehouse.models import WarehouseFeedback
        from ..warehouse_sync.handlers import apply_message
        client = Mock()
        client.options.return_value = {'companyId': '11', 'companyName': '验收公司', 'warehouses': [{'id': '12', 'name': '成品库'}]}
        request_dispatch(self.ctx, self.reg.task_id, self.reg.pk, self.body, client=client)
        row = FinishedInboundDispatch.objects.get()
        source = row.payload
        payload = {key: source[key] for key in ('ledgerId', 'companyId', 'warehouseId', 'registrationId', 'taskId', 'productId', 'splitKey')}
        payload.update(contentSignature=signature(source), itemId=source['item']['itemId'], code=source['item']['code'],
            unit=source['item']['unit'], receivedQuantity='2', postedQuantity='2', documentId='31', documentNumber='RK-31',
            documents=[{'id': '31', 'warehouseId': '12'}], asOf=timezone.now().isoformat())
        message = {'kind': 'finished_inbound', 'key': f'finished-inbound:{row.registration_id}', 'revision': 1, 'payload': payload}
        gate = Barrier(2)
        def apply(mode):
            try:
                gate.wait(timeout=10)
                return receive_feedback(message)['result'] if mode == 'push' else apply_message(self.ledger.pk, '11', message, {}, {'12'})
            finally: connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(apply, ['push', 'pull']))
        self.assertCountEqual(results, ['applied', 'replayed'])
        self.assertEqual(WarehouseFeedback.objects.filter(task_product_id=self.reg.task_product_id).count(), 1)
        self.assertEqual(WarehouseFeedback.objects.get(task_product_id=self.reg.task_product_id, is_current=True).qualified_quantity, 2)
