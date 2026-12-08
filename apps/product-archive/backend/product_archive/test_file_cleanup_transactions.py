"""Old attachments are removed only after real PostgreSQL commits."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, sleep
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.db import DatabaseError, connection, connections
from django.test import SimpleTestCase, override_settings

from . import views
from .domains.context import mutation_scope, storage_scope
from .file_access import product_archive_file_root
from .models import ProductArchiveProduct as Product


@skipUnless(connection.vendor == 'postgresql', 'Exercises real commits across module schemas')
class FileCleanupCommitTests(SimpleTestCase):
    databases = {'default'}

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        settings = override_settings(BASE_DIR=Path(directory.name))
        settings.enable()
        self.addCleanup(settings.disable)
        self.created = []
        self.addCleanup(self.remove_products)
        token = uuid4().hex
        self.path = f'product_videos/{token}.mp4'
        self.file = product_archive_file_root() / self.path
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.file.write_bytes(b'original attachment')
        self.payload = {'introductionVideo': {'url': '/files/product_archive/' + self.path}}
        with storage_scope('self-equipment'):
            self.product = Product.objects.create(name='提交清理测试', kingdee_code='CLEANUP-' + token,
                                                  product_domain='自制设备', payload=self.payload)
            self.created.append(('self-equipment', self.product.pk))

    def remove_products(self):
        for slug, pk in reversed(self.created):
            with storage_scope(slug):
                Product.objects.filter(pk=pk).delete()

    def clear_attachment(self):
        Product.objects.filter(pk=self.product.pk).update(payload={})
        views.cleanup_replaced_archive_files(self.payload, {})

    def test_outer_domain_rollback_preserves_the_original_file_and_reference(self):
        with self.assertRaisesRegex(RuntimeError, 'rollback'):
            with storage_scope('self-equipment'):
                self.clear_attachment()
                self.assertTrue(self.file.exists())
                raise RuntimeError('rollback')
        self.assertEqual(self.file.read_bytes(), b'original attachment')
        with storage_scope('self-equipment'):
            self.assertEqual(Product.objects.get(pk=self.product.pk).payload, self.payload)

    def test_outer_domain_commit_removes_only_the_now_unreferenced_file(self):
        with storage_scope('self-equipment'):
            self.clear_attachment()
            self.assertTrue(self.file.exists())
        self.assertFalse(self.file.exists())
        with storage_scope('self-equipment'):
            self.assertEqual(Product.objects.get(pk=self.product.pk).payload, {})

    def test_another_domain_reference_added_before_commit_keeps_the_file(self):
        with storage_scope('self-equipment'):
            self.clear_attachment()
            with storage_scope('self-furniture'):
                other = Product.objects.create(name='其他域保留引用', product_domain='自制家具', payload=self.payload)
                self.created.append(('self-furniture', other.pk))
            self.assertTrue(self.file.exists())
        self.assertEqual(self.file.read_bytes(), b'original attachment')

    def test_cleanup_waits_for_another_connection_reference_write_before_rechecking(self):
        writer_ready = Event()
        allow_writer_commit = Event()
        cleaner_scheduled = Event()
        cleaner_finished = Event()
        state = {}
        errors = []

        def prepare_connection():
            with connections['default'].cursor() as cursor:
                cursor.execute("SET lock_timeout = '8s'")
                cursor.execute('SELECT pg_backend_pid()')
                return cursor.fetchone()[0]

        def write_reference():
            try:
                prepare_connection()
                with mutation_scope(local=True), storage_scope('self-furniture'):
                    other = Product.objects.create(name='并发保留附件引用', product_domain='自制家具', payload=self.payload)
                    self.created.append(('self-furniture', other.pk))
                    writer_ready.set()
                    if not allow_writer_commit.wait(8):
                        raise TimeoutError('Reference writer was not released')
            except BaseException as exc:
                errors.append(exc)
                writer_ready.set()
            finally:
                connections['default'].close()

        def remove_old_reference():
            try:
                state['cleaner_pid'] = prepare_connection()
                with mutation_scope(local=True), storage_scope('self-equipment'):
                    self.clear_attachment()
                    cleaner_scheduled.set()
            except BaseException as exc:
                errors.append(exc)
                cleaner_scheduled.set()
            finally:
                cleaner_finished.set()
                connections['default'].close()

        writer = Thread(target=write_reference)
        cleaner = Thread(target=remove_old_reference)
        writer.start()
        cleaner_started = False
        try:
            self.assertTrue(writer_ready.wait(5), 'Reference writer did not start')
            self.assertEqual(errors, [])
            cleaner.start()
            cleaner_started = True
            self.assertTrue(cleaner_scheduled.wait(5), 'Cleanup was not scheduled')
            waiting = False
            deadline = monotonic() + 5
            while monotonic() < deadline and not cleaner_finished.is_set():
                with connection.cursor() as cursor:
                    cursor.execute("SELECT EXISTS(SELECT 1 FROM pg_locks WHERE pid=%s AND locktype='advisory' AND NOT granted)", [state['cleaner_pid']])
                    waiting = cursor.fetchone()[0]
                if waiting:
                    break
                sleep(0.01)
            self.assertTrue(waiting, 'Cleanup did not wait for the concurrent domain writer')
            self.assertTrue(self.file.exists())
        finally:
            allow_writer_commit.set()
            writer.join(10)
            if cleaner_started:
                cleaner.join(10)
        self.assertFalse(writer.is_alive())
        self.assertFalse(cleaner.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(self.file.read_bytes(), b'original attachment')
        with storage_scope('self-equipment'):
            self.assertEqual(Product.objects.get(pk=self.product.pk).payload, {})

    def test_cleanup_failure_does_not_raise_after_the_business_change_commits(self):
        with self.assertLogs('django.db.backends.base', level='ERROR'):
            with patch.object(views, 'stored_archive_file_references', side_effect=DatabaseError('cleanup unavailable')):
                with storage_scope('self-equipment'):
                    self.clear_attachment()
        self.assertTrue(self.file.exists())
        with storage_scope('self-equipment'):
            self.assertEqual(Product.objects.get(pk=self.product.pk).payload, {})

    def test_without_an_outer_transaction_cleanup_still_runs_immediately(self):
        with storage_scope('self-equipment'):
            Product.objects.filter(pk=self.product.pk).update(payload={})
        self.assertFalse(connection.in_atomic_block)
        views.cleanup_replaced_archive_files(self.payload, {})
        self.assertFalse(self.file.exists())
