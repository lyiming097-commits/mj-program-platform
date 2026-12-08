from datetime import datetime
from zoneinfo import ZoneInfo

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

from .base import ProcurementMixin
from .test_workshops import WorkshopFixtures


class RemoveWorkshopReservationsTests(WorkshopFixtures, ProcurementMixin, TransactionTestCase):
    def test_migration_preserves_dates_reports_and_explicit_overrides(self):
        self.setup_workshops()
        task, _ = self.issue(['wood'])
        self.task_command(task, 'reports', operationIndex=0, quantity='4', workerUserId='production')
        explicit, _ = self.issue(['wood'])
        app = 'procurement_management_api'
        latest = MigrationExecutor(connection).loader.graph.leaf_nodes(app)
        self.prepare_permission_migration_baseline()
        try:
            executor = MigrationExecutor(connection)
            executor.migrate([(app, '0055_process_step_integrity')])
            state = executor.loader.project_state([(app, '0055_process_step_integrity')]).apps
            Task = state.get_model(app, 'WorkshopTask')
            Resource = state.get_model(app, 'WorkshopResource')
            Schedule = state.get_model(app, 'WorkshopSchedule')
            resource = Resource.objects.create(ledger_id=task.ledger_id, workshop_id=task.workshop_id,
                name='历史设备', staff=1, hourly_capacity=1, created_by_user_id='manager')
            starts = datetime(2026, 11, 12, 8, tzinfo=ZoneInfo('Asia/Shanghai'))
            ends = datetime(2026, 11, 12, 18, tzinfo=ZoneInfo('Asia/Shanghai'))
            for row in (task, explicit):
                Schedule.objects.create(ledger_id=row.ledger_id, task_id=row.pk, resource=resource,
                    starts_at=starts, ends_at=ends, occupied_until=ends, quantity=10,
                    status='locked', created_by_user_id='manager')
            Task.objects.filter(pk=task.pk).update(plan_details={'otherProcessDays':'0.5', 'devices':['历史设备']})
            Task.objects.filter(pk=explicit.pk).update(plan_details={
                'plannedStart':'2026-11-20', 'plannedEnd':'2026-11-21', 'manualStart':True, 'manualEnd':True})
            MigrationExecutor(connection).migrate(latest)
            task.refresh_from_db(); explicit.refresh_from_db()
            self.assertEqual(task.plan_details['plannedStart'], '2026-11-12')
            self.assertEqual(task.plan_details['plannedEnd'], '2026-11-13')
            self.assertEqual(task.plan_details.keys(), {'plannedStart','plannedEnd','manualStart','manualEnd'})
            self.assertEqual(task.status, 'running')
            self.assertEqual(task.reports.get().quantity, 4)
            self.assertEqual(explicit.plan_details['plannedStart'], '2026-11-20')
            self.assertEqual(explicit.plan_details['plannedEnd'], '2026-11-21')
            self.assertNotIn('workshop_schedules', connection.introspection.table_names())
            self.assertNotIn('resource_faults', connection.introspection.table_names())
        finally:
            MigrationExecutor(connection).migrate(latest)
