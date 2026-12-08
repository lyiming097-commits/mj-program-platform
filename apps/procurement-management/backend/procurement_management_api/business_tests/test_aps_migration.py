from unittest import skipUnless
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from .base import ProcurementMixin
from .test_workshops import WorkshopFixtures
from ..workshops.models import WorkshopTask, Workshop
from ..workshops.aps.models import APSResource


@skipUnless(connection.vendor == 'postgresql', 'Requires isolated PostgreSQL')
class APSMigrationTests(WorkshopFixtures, ProcurementMixin, TransactionTestCase):
    def test_additive_upgrade_preserves_legacy_rows_and_does_not_copy_staff(self):
        self.setup_workshops()
        task, _ = self.issue()
        before = list(WorkshopTask.objects.order_by('pk').values())
        configurations = list(Workshop.objects.order_by('pk').values())
        app = 'procurement_management_api'
        executor = MigrationExecutor(connection)
        try:
            executor.migrate([(app, '0078_assignment_category_level')])
            executor = MigrationExecutor(connection)
            executor.migrate([(app, '0079_workshop_aps')])
            self.assertEqual(list(WorkshopTask.objects.order_by('pk').values()), before)
            self.assertEqual(list(Workshop.objects.order_by('pk').values()), configurations)
            self.assertEqual(APSResource.objects.count(), 3)
            self.assertFalse(APSResource.objects.filter(confirmed=True).exists())
            self.assertEqual(list(APSResource.objects.values_list('staff', flat=True)), [0, 0, 0])
        finally:
            MigrationExecutor(connection).migrate([(app, '0079_workshop_aps')])
