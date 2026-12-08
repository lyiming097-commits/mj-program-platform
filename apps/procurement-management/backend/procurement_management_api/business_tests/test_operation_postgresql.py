from unittest import skipUnless
from uuid import uuid4
from django.db import connection, transaction, IntegrityError
from django.test import TransactionTestCase
from .base import ProcurementMixin
from .process_fixtures import ProcessFixtures
from .test_workshop_postgresql import WorkshopPostgreSQLTests
from ..workshops.commands import execute
from ..workshops import execution
from ..workshops.task_services import task_for
from ..workshops.models import ProductionReport
from ..workshops.serializers import Report


@skipUnless(connection.vendor == 'postgresql', 'Requires isolated PostgreSQL')
class OperationPostgreSQLTests(ProcessFixtures, ProcurementMixin, TransactionTestCase):
    race = WorkshopPostgreSQLTests.race

    def setUp(self):
        super().setUp()
        self.setup_processes()



    def test_same_operation_replay_and_competing_versions(self):
        task, _ = self.process_issue(['wood'])
        task.refresh_from_db()
        ctx = self.ctx()
        def report_callback():
            serializer = Report(data=self.cmd(task, operationIndex=0, quantity='2', workerUserId='production'))
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data
            return lambda: execute(ctx, task.ledger_id, f'reports:{task.pk}', data,
                lambda: execution.report(ctx, task_for(ctx, task.pk), data))
        self.assertCountEqual(self.race([report_callback(), report_callback()]), ['ok', 'VERSION_CONFLICT'])
        self.assertEqual(ProductionReport.objects.count(), 1)

    def test_step_must_belong_to_same_ledger_and_task(self):
        first, _ = self.process_issue(['wood'])
        second, _ = self.process_issue(['wood'])
        with self.assertRaises(IntegrityError), transaction.atomic():
            first.execution_steps.update(ledger=self.other)
            with connection.cursor() as cursor:
                cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
