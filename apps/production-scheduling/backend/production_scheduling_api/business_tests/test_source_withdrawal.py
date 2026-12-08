from copy import deepcopy
from uuid import uuid4

from django.db import connection
from django.test import TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import resolve
from rest_framework.test import APIRequestFactory

from .test_production_bridge import BridgeFixture
from ..production_bridge.ingress import dispatch
from ..production_bridge.models import ProductionSourceBinding, ProductionBridgeInbox, ProductionIncomingBatch
from ..shared.errors import DomainError


class SourceWithdrawalFixture(BridgeFixture):
    def status_request(self):
        return {k: self.envelope[k] for k in (
            'operationId', 'sourceApp', 'externalId', 'sourceRevision', 'sourceSignature')}

    def withdrawal(self):
        status = dispatch('source-status', self.status_request())
        return {**self.status_request(), 'operationId': str(uuid4()),
                'expectedFingerprint': status['fingerprint'], 'reason': '隔离恢复采购草稿',
                'actor': {'userId': 'manager', 'actorUserId': 'manager'}}


class SourceWithdrawalTests(SourceWithdrawalFixture, TestCase):
    def test_status_is_read_only_and_withdraw_preserves_source_and_revision(self):
        with CaptureQueriesContext(connection) as queries:
            status = dispatch('source-status', self.status_request())
        self.assertTrue(status['canWithdraw'])
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('UPDATE ', 'INSERT ', 'DELETE ')) for q in queries))
        command = self.withdrawal()
        result = dispatch('source-withdraw', command)
        self.assertEqual(dispatch('source-withdraw', command), result)
        self.assertEqual(ProductionBridgeInbox.objects.filter(operation_id=command['operationId']).count(), 1)
        binding = ProductionSourceBinding.objects.get(external_id=self.envelope['externalId'])
        self.assertEqual(binding.product.task.status, 'cancelled')
        self.assertEqual(binding.revisions.count(), 1)
        self.assertFalse(dispatch('source-status', self.status_request())['canWithdraw'])

    def test_withdrawn_source_rejects_old_and_new_source_commands_and_batches(self):
        batch = self.batch()
        original = {**self.envelope, 'operationId': str(uuid4())}
        dispatch('source-context', original)
        dispatch('source-withdraw', self.withdrawal())
        for action, data in [('source-context', original), ('source-context', {**original, 'operationId': str(uuid4())}),
                             ('release-conditions', self.envelope), ('batches', batch)]:
            with self.assertRaises(DomainError) as caught:
                dispatch(action, data)
            self.assertEqual(caught.exception.code, 'SOURCE_WITHDRAWN')
        self.assertEqual(ProductionIncomingBatch.objects.count(), 0)

    def test_downstream_records_and_changed_versions_block_whole_withdrawal(self):
        command = self.withdrawal()
        dispatch('batches', self.batch())
        self.assertFalse(dispatch('source-status', self.status_request())['canWithdraw'])
        with self.assertRaises(DomainError):
            dispatch('source-withdraw', command)
        binding = ProductionSourceBinding.objects.get(external_id=self.envelope['externalId'])
        self.assertEqual(binding.product.task.status, 'running')
        self.assertFalse(ProductionBridgeInbox.objects.filter(operation_id=command['operationId']).exists())

    def test_source_revision_and_operation_conflicts_are_rejected(self):
        command = self.withdrawal()
        with self.assertRaises(DomainError):
            dispatch('source-withdraw', {**command, 'sourceSignature': '0' * 64})
        dispatch('source-withdraw', command)
        with self.assertRaises(DomainError) as caught:
            dispatch('source-withdraw', {**command, 'reason': '不同内容'})
        self.assertEqual(caught.exception.code, 'IDEMPOTENCY_CONFLICT')

    def test_internal_source_status_and_withdraw_require_service_authentication(self):
        factory = APIRequestFactory()
        for action in ('source-status', 'source-withdraw'):
            request = factory.post('/api/internal/production-scheduling/v1/' + action,
                                   self.status_request(), format='json')
            match = resolve(request.path)
            self.assertEqual(match.func(request, **match.kwargs).status_code, 403)


class SourceWithdrawalConcurrencyTests(SourceWithdrawalFixture, TransactionTestCase):
    def test_withdrawal_and_batch_issue_serialize(self):
        if connection.vendor != 'postgresql':
            self.skipTest('requires PostgreSQL row locks')
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import close_old_connections, connections
        command, batch, barrier = self.withdrawal(), self.batch(), Barrier(2)
        def execute(action, data):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    return action, dispatch(action, deepcopy(data))
                except DomainError as error:
                    return action, error.code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [pool.submit(execute, action, data) for action, data in (
                ('source-withdraw', command), ('batches', batch))]
            results = [x.result(timeout=30) for x in results]
        self.assertEqual(sum(isinstance(result, dict) for _, result in results), 1)
        binding = ProductionSourceBinding.objects.get(external_id=self.envelope['externalId'])
        self.assertEqual(binding.product.task.status == 'cancelled', ProductionIncomingBatch.objects.count() == 0)
