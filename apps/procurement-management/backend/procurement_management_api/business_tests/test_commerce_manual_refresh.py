from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.db import connection, connections
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from ..access.models import BusinessRoleRule
from ..commerce_bridge.models import CommerceInbox, CommerceSource, CommerceSyncState
from ..commerce_bridge.protocol import FEATURES, VERSION, signature
from ..commerce_bridge.refresh import complete_refresh, refresh_status, request_refresh
from ..commerce_bridge.worker import consume, ingest_page, tick
from ..product_sync.models import ProductSyncBinding
from .base import ProcurementMixin
from .test_commerce_bridge import release_fixture


REFRESH = 'commerce-integration/refresh'
PEER_CALL = 'procurement_management_api.commerce_bridge.worker.call'


def change(release, sequence):
    fields = ('releaseId', 'sourceOrderId', 'sourceOrderNumber', 'sourceRevision')
    return {**{key: release[key] for key in fields}, 'eventId': str(uuid4()), 'sequence': str(sequence)}


def page(boundary, *items, cursor=None):
    return {'items': list(items), 'upperSequence': str(boundary), 'hasMore': cursor is not None,
            'nextCursor': cursor}


class CommerceManualRefreshTests(ProcurementMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.state = CommerceSyncState.objects.create(
            initialized=True, checkpoint=4, next_attempt_at=timezone.now() + timedelta(seconds=60),
        )
        ProductSyncBinding.objects.create(
            source_product_id=1, item=self.item, observed_revision='revision-1', applied_revision='revision-1',
            observed_at=timezone.now(), status='ready',
            source_snapshot={'code': self.item.code, 'name': self.item.name, 'unit': self.item.unit},
        )

    def release(self, ledger):
        release = release_fixture()
        release['payload']['companySubjectId'] = ledger.subject_id
        for row in release['payload']['lines']:
            row.update(itemCode=self.item.code, itemName=self.item.name, unit=self.item.unit)
            original = {key: row[key] for key in ('itemCode', 'itemName', 'unit', 'quantity')}
            row['productMatch'].update(original=original, final=original)
        release['contentSignature'] = signature(release)
        return release

    def peer(self, pages, *releases):
        replies = {
            'capabilities': {'contractVersion': VERSION, 'features': FEATURES},
            'receipts': {'item': {'accepted': True}},
            'intake-events': {'item': {'accepted': True}},
            **{f"releases/{row['releaseId']}": {'item': row} for row in releases},
            **pages,
        }
        return patch(PEER_CALL, side_effect=lambda path, *args: replies[path])

    def workflow(self, ledger=None):
        params = {'mode': 'workflow', 'workflowTab': 'review'}
        if ledger:
            params['ledgerId'] = str(ledger.pk)
        return self.api('post', 'workbench/query', params, user='buyer')['items']

    def test_button_request_imports_across_ledgers_before_scheduled_pull_then_applies_changes(self):
        first, other = self.release(self.ledger), self.release(self.other)
        with patch(PEER_CALL) as pull:
            ingest_page()
            pull.assert_not_called()
        self.assertEqual(self.workflow(), [])
        self.assertEqual(self.api('post', REFRESH, user='buyer', status=202)['item'], {'generation': '1'})
        self.assertEqual(self.api('get', REFRESH + '/1', user='buyer')['item'], {'status': 'queued'})
        with self.peer({'changes?pageSize=100&afterSequence=4': page(6, change(first, 5), change(other, 6))},
                       first, other):
            tick()
        self.assertEqual(self.api('get', REFRESH + '/1', user='buyer')['item'], {'status': 'completed'})
        self.assertEqual({row['ledgerId'] for row in self.workflow()}, {str(self.ledger.pk), str(self.other.pk)})
        self.assertEqual({row['ledgerId'] for row in self.workflow(self.ledger)}, {str(self.ledger.pk)})

        sources = {source.ledger_id: source for source in CommerceSource.objects.select_related('task')}
        revised = deepcopy(first)
        revised.update(releaseId=str(uuid4()), sourceRevision='2')
        revised['payload']['note'] = '修订说明'
        revised['contentSignature'] = signature(revised)
        withdrawn = {**other, 'releaseId': str(uuid4()), 'sourceRevision': '2', 'action': 'withdraw',
                     'payload': {'companySubjectId': self.other.subject_id, 'reason': '撤回测试',
                                 'effectiveAt': timezone.now().isoformat()}}
        withdrawn['contentSignature'] = signature(withdrawn)
        self.assertEqual(self.api('post', REFRESH, user='buyer', status=202)['item'], {'generation': '2'})
        with self.peer({'changes?pageSize=100&afterSequence=6': page(8, change(revised, 7), change(withdrawn, 8))},
                       revised, withdrawn):
            tick()
            tick()
        self.assertEqual(refresh_status(2), 'completed')
        same_task = CommerceSource.objects.get(pk=first['sourceOrderId'])
        self.assertEqual(same_task.task_id, sources[self.ledger.pk].task_id)
        self.assertEqual(same_task.task.reviews.count(), 2)
        self.assertEqual(CommerceSource.objects.get(pk=other['sourceOrderId']).task.status, 'cancelled')
        self.assertEqual(len(self.workflow()), 1)

    def test_old_cursor_is_drained_and_click_during_pull_queues_fresh_boundary(self):
        first, second = self.release(self.ledger), self.release(self.other)
        CommerceSyncState.objects.filter(pk=self.state.pk).update(cursor='old', snapshot_sequence=5)
        self.assertEqual(request_refresh(), 1)
        self.assertEqual(request_refresh(), 1)
        with self.peer({'changes?pageSize=100&cursor=old': page(5)}):
            tick()
        self.assertEqual(refresh_status(1), 'running')
        self.assertEqual(request_refresh(), 2)
        self.assertEqual(request_refresh(), 2)

        with self.peer({
            'changes?pageSize=100&afterSequence=5': page(7, change(first, 6), cursor='manual-next'),
            'changes?pageSize=100&cursor=manual-next': page(7, change(second, 7)),
        }, first, second):
            tick()
            self.assertEqual(refresh_status(1), 'running')
            self.assertEqual(refresh_status(2), 'queued')
            tick()
        self.assertEqual(refresh_status(1), 'completed')
        self.assertEqual(refresh_status(2), 'queued')
        with self.peer({'changes?pageSize=100&afterSequence=7': page(7)}):
            tick()
        self.assertEqual(refresh_status(2), 'completed')
        self.assertEqual(CommerceSource.objects.count(), 2)

    def test_expired_cursor_restarts_at_checkpoint(self):
        from ..commerce_bridge.protocol import BridgeError

        CommerceSyncState.objects.filter(pk=self.state.pk).update(cursor='expired', snapshot_sequence=5)
        generation = request_refresh()
        with patch(PEER_CALL, side_effect=[
            {'contractVersion': VERSION, 'features': FEATURES}, BridgeError('cursor expired', 'CURSOR_EXPIRED'),
        ]):
            ingest_page()
        with self.peer({'changes?pageSize=100&afterSequence=4': page(6)}):
            ingest_page()
        complete_refresh()
        self.assertEqual(refresh_status(generation), 'completed')
        self.state.refresh_from_db()
        self.assertEqual(self.state.checkpoint, 6)

    def test_backoff_survives_repeat_clicks_and_lease_takeover_finishes_apply_phase(self):
        new = self.release(self.ledger)
        generation = request_refresh()
        with patch(PEER_CALL, side_effect=TimeoutError('timeout')) as failed:
            ingest_page()
            self.assertEqual(refresh_status(generation), 'retrying')
            self.assertEqual(request_refresh(), 2)
            ingest_page()
            self.assertEqual(failed.call_count, 1)
        future = timezone.now() + timedelta(seconds=20)
        CommerceSyncState.objects.filter(pk=self.state.pk).update(next_attempt_at=timezone.now(), lease_until=future)
        with patch(PEER_CALL) as pull:
            ingest_page()
            pull.assert_not_called()
        CommerceSyncState.objects.filter(pk=self.state.pk).update(lease_until=timezone.now())
        with self.peer({'changes?pageSize=100&afterSequence=4': page(5, change(new, 5))}, new):
            ingest_page()
            complete_refresh()
            self.assertEqual(refresh_status(generation), 'running')
            CommerceInbox.objects.update(lease_until=future)
            consume()
            complete_refresh()
            self.assertEqual(refresh_status(generation), 'running')
            CommerceInbox.objects.update(lease_until=timezone.now())
            consume()
            complete_refresh()
        self.assertEqual(refresh_status(generation), 'completed')
        self.assertEqual(refresh_status(2), 'queued')

    def test_blocked_order_is_left_to_existing_inbox_retry_policy(self):
        release = self.release(self.ledger)
        release['payload']['lines'][0]['productArchiveId'] = '99'
        release['contentSignature'] = signature(release)
        generation = request_refresh()
        with self.peer({'changes?pageSize=100&afterSequence=4': page(5, change(release, 5))}, release):
            tick()
        self.assertEqual(refresh_status(generation), 'completed')
        inbox = CommerceInbox.objects.get()
        self.assertEqual((inbox.status, inbox.attempts), ('blocked', 1))
        self.assertGreater(inbox.next_attempt_at, timezone.now())
        self.assertEqual(self.workflow(), [])

    def test_effective_role_and_read_only_status(self):
        self.assertTrue(self.api('get', 'bootstrap', user='buyer')['access']['features']['manualCommerceRefresh'])
        self.api('get', REFRESH + '/1', user='buyer', status=404)
        self.api('post', REFRESH, user='outsider', actor='manager', status=403)
        BusinessRoleRule.objects.filter(target_id='finance').update(role='finance')
        self.api('post', REFRESH, user='finance', status=403)
        self.api('post', REFRESH, {'ledgerId': str(self.ledger.pk)}, user='buyer', status=400)
        self.assertEqual(self.api('post', REFRESH, user='buyer', actor='manager', status=202)['item']['generation'], '1')
        self.api('get', REFRESH + '/1', user='outsider', status=403)
        self.api('get', REFRESH + '/0', user='buyer', status=404)
        with patch(PEER_CALL) as pull:
            self.assertEqual(self.api('get', REFRESH + '/1', user='buyer')['item'], {'status': 'queued'})
            pull.assert_not_called()
        self.state.refresh_from_db()
        self.assertEqual((self.state.manual_requested_generation, self.state.manual_active_generation), (1, 0))


class CommerceManualRefreshConcurrencyTests(TransactionTestCase):
    def test_concurrent_requests_share_one_pending_generation(self):
        if connection.vendor != 'postgresql':
            self.skipTest('PostgreSQL row locking required')
        barrier = Barrier(4, timeout=10)

        def click():
            try:
                barrier.wait()
                return request_refresh()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(lambda _: click(), range(4))), [1, 1, 1, 1])
        state = CommerceSyncState.objects.get()
        self.assertEqual((state.manual_requested_generation, state.manual_active_generation), (1, 0))
