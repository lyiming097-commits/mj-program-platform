from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from uuid import uuid4
from datetime import timedelta
from django.test import TransactionTestCase
from django.db import connection, connections, transaction, IntegrityError, close_old_connections
from django.utils import timezone
from ..shared.errors import DomainError
from ..workshops.commands import execute
from ..workshops.task_services import task_for
from ..workshops.models import WorkshopTask, ProductionReport, Workshop
from ..assembly.models import AssemblySheet
from ..assembly.services import dispatch
from .base import ProcurementMixin
from .test_workshops import WorkshopFixtures
from . import test_assembly


@skipUnless(connection.vendor == "postgresql", "Requires isolated PostgreSQL")
class WorkshopPostgreSQLTests(WorkshopFixtures, ProcurementMixin, TransactionTestCase):
    draft = test_assembly.AssemblyTests.draft

    def setUp(self):
        super().setUp()
        self.setup_workshops()

    def race(self, callbacks):
        barrier = Barrier(len(callbacks))
        def run(callback):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                callback()
                return "ok"
            except DomainError as exc:
                return exc.code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=len(callbacks)) as pool:
            return list(pool.map(run, callbacks))


    def test_concurrent_dispatch_cannot_overallocate(self):
        part, product = self.issue(["wood"])
        self.finish(part)
        self.task_command(part, "handoffs", decision="accept", recipientUserId="production")
        first, second = self.draft(product, "8"), self.draft(product, "8")
        ctx = self.ctx()
        def callback(sheet):
            data = {"operationId": uuid4(), "expectedVersion": sheet["version"], 'routeSignature':sheet['routeSignature']}
            return lambda: execute(ctx, self.ledger.pk, f"dispatch:{sheet['id']}", data, lambda: dispatch(ctx, AssemblySheet.objects.get(pk=sheet["id"]), data))
        self.assertCountEqual(self.race([callback(first), callback(second)]), ["ok", "ASSEMBLY_QUOTA_EXCEEDED"])
        self.assertEqual(AssemblySheet.objects.filter(status="issued").count(), 1)

    def test_concurrent_identical_report_counts_once_and_history_immutable(self):
        from ..workshops.execution import report
        task, _ = self.issue(["wood"])
        self.plan(task)
        ctx = self.ctx()
        from ..workshops.serializers import Report
        serializer = Report(data=self.cmd(task, operationIndex=0, quantity="4", workerUserId="production"))
        serializer.is_valid(raise_exception=True)
        payload = serializer.validated_data
        callback = lambda: execute(ctx, task.ledger_id, f"reports:{task.pk}", payload, lambda: report(ctx, task_for(ctx, task.pk), payload))
        self.assertEqual(self.race([callback, callback]), ["ok", "ok"])
        self.assertEqual(ProductionReport.objects.count(), 1)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ProductionReport.objects.update(quantity=9)

    def test_database_rejects_cross_ledger_task(self):
        task, _ = self.issue(["wood"])
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                WorkshopTask.objects.filter(pk=task.pk).update(ledger=self.other)
                with connection.cursor() as cursor:
                    cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")

    def test_incremental_migration_preserves_source_ids_and_external_snapshot(self):
        from django.db.migrations.executor import MigrationExecutor
        from ..production.models import ProductionOrder
        order, _ = self.source()
        order.progress_snapshot = {"asOf": "2026-10-23T04:00:00Z", "legacy": "保留原始历史"}
        order.external_revision = 7
        order.save()
        pk, line_id = order.pk, order.lines.get().pk
        app = "procurement_management_api"
        latest = MigrationExecutor(connection).loader.graph.leaf_nodes(app)
        self.prepare_permission_migration_baseline()
        try:
            # Exercise this increment without reversing unrelated historical
            # migrations that deliberately made real business dates nullable.
            MigrationExecutor(connection).migrate([(app, "0048_purchase_merge_integrity")])
            with connection.cursor() as cursor:
                cursor.execute("SELECT external_revision, progress_snapshot FROM production_orders WHERE id = %s", [pk])
                revision, snapshot = cursor.fetchone()
                self.assertEqual(revision, 7)
            MigrationExecutor(connection).migrate(latest)
            restored = ProductionOrder.objects.get(pk=pk)
            self.assertEqual(restored.progress_snapshot, order.progress_snapshot)
            self.assertEqual(restored.progress_authority, "external")
            self.assertEqual(restored.lines.get().pk, line_id)
        finally:
            MigrationExecutor(connection).migrate(latest)
