from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from django.db import connection, close_old_connections
from django.test import TransactionTestCase
from ..catalogs.models import Ledger
from ..warehouse_sync.runner import request_sync, claim
from ..warehouse_sync.models import WarehouseSyncRun


@skipUnless(connection.vendor == 'postgresql', 'PostgreSQL row-lock verification')
class WarehouseSyncConcurrencyTests(TransactionTestCase):
    def test_one_active_run_and_one_lease_per_ledger(self):
        ledger = Ledger.objects.create(code='SYNC-PG', name='并发验收', subject_id='17', created_by_user_id='test')
        gate = Barrier(2)
        def request():
            close_old_connections()
            try:
                gate.wait(timeout=10)
                return request_sync(ledger.pk).pk
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:
            ids = list(pool.map(lambda _: request(), range(2)))
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(WarehouseSyncRun.objects.count(), 1)
        gate = Barrier(2)
        def acquire():
            close_old_connections()
            try:
                gate.wait(timeout=10)
                return claim(ids[0]) is not None
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:
            owners = list(pool.map(lambda _: acquire(), range(2)))
        self.assertEqual(owners.count(True), 1)
