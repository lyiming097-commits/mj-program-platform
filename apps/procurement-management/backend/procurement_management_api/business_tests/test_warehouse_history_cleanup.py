"""PostgreSQL retention, real timeout rollback, retry races and scale coverage."""
import json
import os
from datetime import timedelta
from io import StringIO
from threading import Event
from concurrent.futures import ThreadPoolExecutor, Future
from time import monotonic
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command, CommandError
from django.db import connection, connections, transaction, OperationalError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from ..catalogs.models import Ledger
from ..inventory import stock_retention
from ..inventory.stock_models import WarehouseStockSnapshot, WarehouseStockRow, WarehouseStockState
from ..shared.errors import DomainError
from ..warehouse_sync import history_cleanup as history
from ..warehouse_sync.models import WarehouseSyncRun, WarehouseSyncPage, WarehouseExternalFact
from ..warehouse_sync.runner import retry_sync


class WarehouseHistoryCleanupTests(TransactionTestCase):
    def setUp(self):
        isolated_cleanup = patch.dict(os.environ, {'PROCUREMENT_HISTORY_CLEANUP_PAUSED': '0'})
        isolated_cleanup.start()
        self.addCleanup(isolated_cleanup.stop)
        self.ledger = Ledger.objects.create(code='HISTORY', name='历史清理验收', subject_id='17', created_by_user_id='test')
        history._stalled_rounds = 0
        stock_retention._next_scan = 0

    def run_record(self, status='succeeded', *, age=timedelta(hours=2), pages=3, ledger=None):
        run = WarehouseSyncRun.objects.create(ledger=ledger or self.ledger, status=status,
            finished_at=timezone.now()-age if age is not None else None,
            errors=[{'code': 'TEST', 'error': '保留错误摘要'}], scopes={'bindings': 'scope-1'},
            cursor='remaining-cursor', resource_index=1, success_count=12, failure_count=2,
            lease_until=timezone.now()-timedelta(hours=3), created_by_user_id='test')
        WarehouseSyncPage.objects.bulk_create([WarehouseSyncPage(run=run, resource='inventory',
            page_key=str(n), items=[{'key': str(n), 'payload': {'unit': '个'}}]) for n in range(pages)])
        return run

    def snapshot(self, rows=4, *, age=timedelta(), owner=None):
        snap = WarehouseStockSnapshot.objects.create(as_of=timezone.now(), scope_signature='scope-1',
            content_signature=str(uuid4()), content_owner=owner, material_count=owner.material_count if owner else rows,
            created_by_user_id='test')
        WarehouseStockSnapshot.objects.filter(pk=snap.pk).update(created_at=timezone.now()-age)
        WarehouseStockRow.objects.bulk_create([WarehouseStockRow(snapshot=snap, material_id=str(n),
            code=f'MAT-{n:06}', name='清理验收', unit='个', status='启用',
            qualified=2, allocatable=2, payload={'materialId': str(n)}, created_by_user_id='test')
            for n in range(rows)], batch_size=1000)
        WarehouseStockState.objects.update_or_create(pk=1, defaults={'snapshot': snap})
        return snap

    def test_terminal_expiration_boundaries_and_active_leases(self):
        now = timezone.now()
        expired, kept = [], []
        with patch.object(history.timezone, 'now', return_value=now):
            for status, hours in [('succeeded', 1), ('failed', 24), ('partial', 24)]:
                expired.append(self.run_record(status, age=timedelta(hours=hours, seconds=1)))
                kept.append(self.run_record(status, age=timedelta(hours=hours)))
            kept.append(self.run_record('failed', age=None))
            for n, status in enumerate(('queued', 'running', 'retry_wait')):
                ledger = Ledger.objects.create(code='ACTIVE-'+str(n), name=status, subject_id='17', created_by_user_id='test')
                kept.append(self.run_record(status, age=timedelta(days=2), ledger=ledger))
            result = history.cleanup_history()
        self.assertEqual(result['deleted']['syncPages'], 9)
        self.assertEqual(result['deleted']['syncRunsCompleted'], 3)
        self.assertEqual(result['errors'], [])
        for run in expired:
            run.refresh_from_db()
            self.assertIsNotNone(run.pages_purged_at)
            self.assertIsNotNone(run.pages_purge_started_at)
            self.assertEqual(run.errors, [{'code': 'TEST', 'error': '保留错误摘要'}])
            self.assertEqual((run.success_count, run.failure_count), (12, 2))
        for run in kept:
            run.refresh_from_db()
            self.assertIsNone(run.pages_purge_started_at)
            self.assertEqual(run.pages.count(), 3)

    def test_dry_run_is_read_only_and_budget_validation(self):
        run = self.run_record()
        output = StringIO()
        with CaptureQueriesContext(connection) as queries:
            call_command('cleanup_warehouse_history', stdout=output)
        self.assertFalse(json.loads(output.getvalue())['applied'])
        self.assertEqual(run.pages.count(), 3)
        for query in queries:
            self.assertFalse(query['sql'].lstrip().upper().startswith(('UPDATE ', 'DELETE ', 'INSERT ')))
            self.assertNotIn('"items"', query['sql'])
        for budget in (0, -1, 61, float('nan'), float('inf')):
            with self.assertRaises(CommandError):
                call_command('cleanup_warehouse_history', budget_seconds=budget, stdout=StringIO())

    def test_partial_cleanup_resumes_and_is_idempotent(self):
        run = self.run_record(pages=7)
        first = history.cleanup_pages_batch(monotonic()+2, batch_size=2)
        self.assertEqual(first['syncPages'], 2)
        run.refresh_from_db()
        self.assertIsNotNone(run.pages_purge_started_at)
        self.assertIsNone(run.pages_purged_at)
        result = history.cleanup_history(page_batch_size=2)
        self.assertEqual(result['deleted']['syncPages'], 5)
        self.assertEqual(result['deleted']['syncRunsCompleted'], 1)
        again = history.cleanup_history()
        self.assertTrue(all(value == 0 for value in again['deleted'].values()))

    def test_page_failure_rolls_back_marker_and_deletion(self):
        run = self.run_record()
        def fail_after_delete(execute, sql, params, many, context):
            result = execute(sql, params, many, context)
            if sql.startswith('DELETE FROM "warehouse_sync_pages"'):
                raise OperationalError('injected failure after delete')
            return result
        with connection.execute_wrapper(fail_after_delete), self.assertLogs(history.logger, level='ERROR'):
            result = history.cleanup_history(resources=('pages',))
        run.refresh_from_db()
        self.assertEqual(result['deleted']['syncPages'], 0)
        self.assertEqual(len(result['errors']), 1)
        self.assertEqual(run.pages.count(), 3)
        self.assertIsNone(run.pages_purge_started_at)
        self.assertIsNone(run.pages_purged_at)
        self.assertEqual(history.cleanup_history()['deleted']['syncPages'], 3)

    def test_retry_reuses_intact_pages_but_reloads_after_cleanup_started(self):
        intact = self.run_record('failed', age=timedelta(hours=2))
        retried = retry_sync(intact.pk)
        self.assertEqual(retried.pk, intact.pk)
        self.assertEqual((retried.resource_index, retried.cursor), (1, 'remaining-cursor'))
        self.assertEqual(history.cleanup_history()['deleted']['syncPages'], 0)
        WarehouseSyncRun.objects.filter(pk=intact.pk).update(status='failed', finished_at=timezone.now())
        old = self.run_record('failed', age=timedelta(days=2))
        history.cleanup_pages_batch(monotonic()+2, batch_size=1)
        new = retry_sync(old.pk)
        self.assertNotEqual(new.pk, old.pk)
        self.assertEqual((new.status, new.resource_index, new.cursor, new.scopes), ('queued', 0, '', {}))
        old.refresh_from_db()
        self.assertEqual(old.status, 'failed')
        self.assertEqual(old.pages.count(), 2)
        self.assertEqual(history.cleanup_history()['deleted']['syncPages'], 2)
        self.assertTrue(WarehouseSyncRun.objects.filter(pk=old.pk).exists())
        with self.assertRaises(DomainError):
            retry_sync(old.pk)  # no second active task for the same ledger

    def test_retry_command_reports_source_and_new_task(self):
        old = self.run_record('failed', age=timedelta(days=2))
        history.cleanup_history()
        path = 'procurement_management_api.management.commands.sync_warehouse.'
        output = StringIO()
        with patch(path+'run_reservations'), patch(path+'run_finished_inbounds'), patch(path+'execute', side_effect=lambda pk: WarehouseSyncRun.objects.get(pk=pk)):
            call_command('sync_warehouse', retry=str(old.pk), stdout=output)
        report = json.loads(output.getvalue())
        self.assertEqual(report['sourceRunId'], str(old.pk))
        self.assertNotEqual(report['id'], str(old.pk))

    def test_snapshot_retention_protects_current_and_roots_without_reading_payload(self):
        old = self.snapshot(7, age=timedelta(days=2))
        root = self.snapshot(4, age=timedelta(days=2))
        self.snapshot(0, owner=root)
        current = self.snapshot(0, owner=root)
        before = list(WarehouseStockRow.objects.filter(snapshot=root).values())
        with CaptureQueriesContext(connection) as queries:
            result = history.cleanup_history()
        self.assertEqual(result['deleted']['stockRows'], 7)
        self.assertFalse(WarehouseStockSnapshot.objects.filter(pk=old.pk).exists())
        self.assertTrue(WarehouseStockSnapshot.objects.filter(pk=root.pk).exists())
        self.assertEqual(WarehouseStockState.objects.get(pk=1).snapshot_id, current.pk)
        self.assertEqual(list(WarehouseStockRow.objects.filter(snapshot=root).values()), before)
        for query in queries:
            if query['sql'].lstrip().upper().startswith('SELECT'):
                self.assertNotIn('"payload"', query['sql'])
                self.assertNotIn('"items"', query['sql'])

    def test_three_stalled_rounds_are_visible(self):
        self.run_record()
        history._stalled_rounds = 0
        with patch.object(history, 'cleanup_pages_batch', return_value={'state': 'empty_or_locked'}), self.assertLogs(history.logger, level='WARNING') as logs:
            for _ in range(3):
                history.cleanup_history()
        self.assertTrue(any('warehouse_history_cleanup_stalled' in line for line in logs.output))

    def test_latest_generations_with_identical_source_time_use_creation_order(self):
        old = self.snapshot(3, age=timedelta(days=2))
        second = self.snapshot(2, age=timedelta(days=2))
        third = self.snapshot(1, age=timedelta(days=2))
        WarehouseStockSnapshot.objects.all().update(as_of=third.as_of)
        result = history.cleanup_history()
        self.assertEqual(result['deleted']['stockRows'], 3)
        self.assertFalse(WarehouseStockSnapshot.objects.filter(pk=old.pk).exists())
        self.assertTrue(WarehouseStockSnapshot.objects.filter(pk=second.pk).exists())
        self.assertTrue(WarehouseStockSnapshot.objects.filter(pk=third.pk).exists())

    def test_worker_has_independent_cleanup_pool_and_does_not_queue_duplicates(self):
        from ..management.commands import sync_warehouse as worker
        pools = []
        class Pool:
            def __init__(self, **kwargs):
                self.calls = []
                pools.append(self)
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def submit(self, fn, *args):
                self.calls.append(fn)
                return Future()
        with patch.object(worker, 'ThreadPoolExecutor', Pool), patch.object(worker, 'schedule'), patch.object(worker.HEARTBEAT.__class__, 'touch'), patch.object(worker.time, 'sleep', side_effect=[None, KeyboardInterrupt]):
            with self.assertRaises(KeyboardInterrupt):
                call_command('sync_warehouse', watch=True, stdout=StringIO())
        self.assertEqual(len(pools), 3)
        self.assertEqual(pools[2].calls, [worker.run_history_cleanup])
        self.assertIn(worker.run_global_stock, pools[1].calls)

    @skipUnless(connection.vendor == 'postgresql', 'PostgreSQL statement timeout')
    def test_real_statement_timeout_rolls_back_and_settings_do_not_leak(self):
        run = self.run_record()
        def slow_delete(execute, sql, params, many, context):
            if sql.startswith('DELETE FROM "warehouse_sync_pages"'):
                return execute('SELECT pg_sleep(3)', [], many, context)
            return execute(sql, params, many, context)
        with connection.execute_wrapper(slow_delete), self.assertLogs(history.logger, level='ERROR'):
            result = history.cleanup_history(resources=('pages',))
        self.assertEqual(result['timeouts'], 1)
        self.assertEqual(result['deleted']['syncPages'], 0)
        run.refresh_from_db()
        self.assertIsNone(run.pages_purge_started_at)
        self.assertEqual(run.pages.count(), 3)
        with connection.cursor() as cursor:
            for setting in ('statement_timeout', 'lock_timeout'):
                cursor.execute('SHOW '+setting)
                self.assertEqual(cursor.fetchone()[0], '0')

    @skipUnless(connection.vendor == 'postgresql', 'PostgreSQL retry row lock')
    def test_retry_waits_for_first_cleanup_batch_then_creates_fresh_task(self):
        run = self.run_record('failed', age=timedelta(days=2))
        deleting, release, retry_started = Event(), Event(), Event()
        def clean():
            try:
                def gate(execute, sql, params, many, context):
                    if sql.startswith('DELETE FROM "warehouse_sync_pages"'):
                        deleting.set()
                        if not release.wait(2):
                            raise RuntimeError('retry test did not release cleanup')
                    return execute(sql, params, many, context)
                with connections['default'].execute_wrapper(gate):
                    return history.cleanup_pages_batch(monotonic()+2, batch_size=1)
            finally:
                connections.close_all()
        def retry():
            try:
                retry_started.set()
                return retry_sync(run.pk)
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(clean)
            try:
                self.assertTrue(deleting.wait(5))
                second = pool.submit(retry)
                self.assertTrue(retry_started.wait(5))
                self.assertFalse(second.done())
            finally:
                release.set()
            self.assertEqual(first.result(timeout=5)['syncPages'], 1)
            new = second.result(timeout=5)
        self.assertNotEqual(new.pk, run.pk)
        self.assertEqual((new.resource_index, new.cursor), (0, ''))

    @skipUnless(connection.vendor == 'postgresql', 'PostgreSQL cleanup singleton')
    def test_database_cleanup_lock_excludes_another_connection(self):
        run = self.run_record()
        acquired, release = Event(), Event()
        def hold():
            try:
                with connections['default'].cursor() as cursor:
                    cursor.execute('SELECT pg_advisory_lock(%s)', [history.CLEANUP_LOCK_ID])
                    acquired.set()
                    release.wait(5)
                    cursor.execute('SELECT pg_advisory_unlock(%s)', [history.CLEANUP_LOCK_ID])
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(hold)
            try:
                self.assertTrue(acquired.wait(5))
                result = history.cleanup_history()
                self.assertEqual(result['skips'], {'cleanup_busy': 1})
                self.assertEqual(run.pages.count(), 3)
            finally:
                release.set()
                future.result(timeout=5)
        self.assertEqual(history.cleanup_history()['deleted']['syncPages'], 3)

    @skipUnless(connection.vendor == 'postgresql', 'PostgreSQL retry before cleanup')
    def test_retry_claiming_run_first_makes_cleaner_skip_it(self):
        run = self.run_record('failed', age=timedelta(days=2))
        claimed, release = Event(), Event()
        def retry_and_hold():
            try:
                with transaction.atomic():
                    result = retry_sync(run.pk)
                    claimed.set()
                    release.wait(5)
                return result
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(retry_and_hold)
            try:
                self.assertTrue(claimed.wait(5))
                batch = history.cleanup_pages_batch(monotonic()+2)
                self.assertEqual(batch['state'], 'empty_or_locked')
            finally:
                release.set()
            self.assertEqual(future.result(timeout=5).pk, run.pk)
        self.assertEqual(run.pages.count(), 3)
        run.refresh_from_db()
        self.assertEqual(run.status, 'queued')
        self.assertIsNone(run.pages_purge_started_at)

    @skipUnless(connection.vendor == 'postgresql', 'PostgreSQL concurrent migration recovery')
    def test_incremental_migration_recovers_invalid_index_and_is_reversible(self):
        app = 'procurement_management_api'
        def migrate(name):
            executor = MigrationExecutor(connection)
            executor.migrate([(app, name)])
            return executor.loader.project_state([(app, name)]).apps
        try:
            apps = migrate('0083_contract_identity')
            old_run = apps.get_model(app, 'WarehouseSyncRun').objects.create(
                ledger_id=self.ledger.pk, status='failed', finished_at=timezone.now()-timedelta(days=2),
                errors=[{'code': 'LEGACY'}], created_by_user_id='test')
            apps.get_model(app, 'WarehouseSyncPage').objects.create(run_id=old_run.pk,
                resource='inventory', page_key='legacy', items=[{'key': 'legacy'}])
            migrate('0084_warehouse_history_cleanup')
            old_run = WarehouseSyncRun.objects.get(pk=old_run.pk)
            self.assertIsNone(old_run.pages_purge_started_at)
            # Hold an old writer so CREATE INDEX CONCURRENTLY times out after
            # committing its INVALID catalog entry. The migration must recover it.
            def interrupted_index():
                try:
                    with connections['default'].cursor() as cursor:
                        cursor.execute("SET statement_timeout='100ms'")
                        try:
                            cursor.execute('CREATE INDEX CONCURRENTLY stock_cleanup_order ON warehouse_stock_rows (snapshot_id, id)')
                        except OperationalError:
                            return
                        raise AssertionError('concurrent index unexpectedly finished before old writer')
                finally:
                    connections.close_all()
            with transaction.atomic():
                self.snapshot(1)
                with ThreadPoolExecutor(max_workers=1) as pool:
                    pool.submit(interrupted_index).result(timeout=5)
            with connection.cursor() as cursor:
                cursor.execute("SELECT indisvalid FROM pg_index WHERE indexrelid='stock_cleanup_order'::regclass")
                self.assertFalse(cursor.fetchone()[0])
            migrate('0085_warehouse_history_indexes')
            with connection.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM pg_index WHERE indexrelid IN ('stock_cleanup_order'::regclass, 'sync_page_cleanup_order'::regclass) AND indisvalid")
                self.assertEqual(cursor.fetchone()[0], 2)
            self.assertEqual(old_run.pages.count(), 1)
            self.assertEqual(WarehouseSyncRun.objects.get(pk=old_run.pk).errors, [{'code': 'LEGACY'}])
            migrate('0084_warehouse_history_cleanup')
            # Also recover a partially applied migration with one valid index.
            index = next(index for index in WarehouseStockRow._meta.indexes if index.name == 'stock_cleanup_order')
            with connection.schema_editor(atomic=False) as editor:
                editor.add_index(WarehouseStockRow, index, concurrently=True)
            migrate('0085_warehouse_history_indexes')
            self.assertEqual(old_run.pages.count(), 1)
        finally:
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())


@skipUnless(os.getenv('PROCUREMENT_HISTORY_SCALE_TEST') == '1' and connection.vendor == 'postgresql', 'Opt-in PostgreSQL scale benchmark')
class WarehouseHistoryScaleTests(WarehouseHistoryCleanupTests):
    # Run explicitly by method name: do not repeat the inherited regression suite.
    def test_scale_index_plans_and_committed_progress(self):
        started = monotonic()
        old = [self.snapshot(32284, age=timedelta(days=2)) for _ in range(2)]
        root = self.snapshot(32284)
        current = self.snapshot(0, owner=root)
        runs = [self.run_record(pages=0) for _ in range(40)]
        run = runs[0]
        items = [{'key': str(n), 'payload': {'materialId': str(n), 'code': f'MAT-{n:06}', 'unit': '个'}} for n in range(500)]
        # Build repeated large JSON fixtures server-side; cleanup still operates
        # on the real tables/indexes and never loads these payloads into Python.
        with connection.cursor() as cursor:
            cursor.execute("""WITH ids AS (SELECT array_agg(id ORDER BY id) AS values
                FROM unnest(%s::uuid[]) AS u(id))
                INSERT INTO warehouse_sync_pages (run_id, resource, page_key, items)
                SELECT ids.values[((n - 1) %% array_length(ids.values, 1)) + 1], 'inventory',
                       n::text, %s::jsonb
                FROM ids CROSS JOIN generate_series(1,5000) AS n""",
                [[str(row.pk) for row in runs], json.dumps(items)])
        fact = WarehouseExternalFact.objects.create(ledger=self.ledger, kind='inventory', source_key='scale-fact',
            source_revision=7, target_kind='inventory', target_id=uuid4(), payload={'quantity': '12'}, created_by_user_id='test')
        from ..audit.models import BusinessAction
        audit = BusinessAction.objects.create(ledger_id=self.ledger.pk, object_type='warehouse_sync', object_id=run.pk,
            action='history_cleanup_scale', effective_user_id='test', actor_user_id='test', is_proxy=False,
            detail={'preserve': True}, created_by_user_id='test')
        before = list(WarehouseStockRow.objects.filter(snapshot=root).values_list('material_id', 'qualified', 'allocatable'))
        plans = {}
        with connection.cursor() as cursor:
            cursor.execute('ANALYZE warehouse_stock_rows')
            cursor.execute('ANALYZE warehouse_sync_pages')
            for key, sql, params in [
                ('stock', 'SELECT id FROM warehouse_stock_rows WHERE snapshot_id=%s ORDER BY id LIMIT 1000', [old[0].pk]),
                ('pages', 'SELECT id FROM warehouse_sync_pages WHERE run_id=%s ORDER BY id LIMIT 100', [run.pk]),
            ]:
                cursor.execute('EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) '+sql, params)
                plans[key] = cursor.fetchone()[0]
        # The planner may prefer the UUID primary key for a small, clustered
        # fixture; assert the cleanup indexes are present and the plan remains
        # bounded (no sequential scan or JSON payload read).
        with connection.cursor() as cursor:
            cursor.execute("SELECT indexname FROM pg_indexes WHERE tablename IN ('warehouse_stock_rows', 'warehouse_sync_pages') AND indexname IN ('stock_cleanup_order', 'sync_page_cleanup_order') ORDER BY indexname")
            self.assertEqual([row[0] for row in cursor.fetchall()], ['stock_cleanup_order', 'sync_page_cleanup_order'])
        self.assertNotIn('Seq Scan', json.dumps(plans['stock']))
        self.assertNotIn('Seq Scan', json.dumps(plans['pages']))
        cleanup_started = monotonic()
        reports = []
        for _ in range(10):
            report = history.cleanup_history(budget=20)
            reports.append(report)
            self.assertEqual(report['errors'], [])
            if not report['candidates']['stockSnapshots'] and not report['candidates']['syncRuns']:
                break
        self.assertEqual(sum(r['deleted']['stockRows'] for r in reports), 64568)
        self.assertEqual(sum(r['deleted']['syncPages'] for r in reports), 5000)
        self.assertEqual(list(WarehouseStockRow.objects.filter(snapshot=root).values_list('material_id', 'qualified', 'allocatable')), before)
        self.assertEqual(WarehouseStockState.objects.get(pk=1).snapshot_id, current.pk)
        fact.refresh_from_db()
        self.assertEqual((fact.source_revision, fact.payload), (7, {'quantity': '12'}))
        audit.refresh_from_db()
        self.assertEqual(audit.detail, {'preserve': True})
        print('HISTORY_SCALE_RESULT '+json.dumps({'materialCount': 32284, 'oldRowsDeleted': 64568,
            'pagesDeleted': 5000, 'rounds': len(reports), 'cleanupSeconds': round(monotonic()-cleanup_started, 3),
            'totalSeconds': round(monotonic()-started, 3), 'plans': plans}, default=str))
