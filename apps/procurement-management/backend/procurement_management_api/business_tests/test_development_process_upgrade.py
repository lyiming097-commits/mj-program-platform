from datetime import datetime
from decimal import Decimal
from unittest.mock import patch

from django.core.management.base import CommandError
from django.test import override_settings

from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from ..demands.models import DemandDocument
from ..development_data.process_upgrade import runner
from ..development_data.process_upgrade.inspection import DATASET, SCENARIO_DATASET
from ..shared.serializers import record
from ..shared.snapshot_models import ImportedSnapshot
from ..workshops.models import WorkshopTask
from ..workshops.process_models import WorkshopExecutionStep


@override_settings(DEBUG=True)
class DevelopmentProcessUpgradeTests(WorkshopFixtures, ProcurementTests):
    def setUp(self):
        super().setUp()
        self.setup_workshops()

    def owned(self, codes=None):
        task, product = self.issue(codes)
        DemandDocument.objects.filter(task_links__task=task.procurement_task).update(source_app=SCENARIO_DATASET)
        return task, product

    def upgrade(self):
        preview = runner.run()
        return runner.run(apply=True, expected_signature=preview['signature'])

    def test_preview_is_read_only_and_non_development_tasks_are_untouched(self):
        owned, _ = self.owned()
        other, _ = self.issue(['wood'])
        before = [record(x) for x in WorkshopTask.objects.all()]
        resources = [record(x) for x in owned.workshop.resources.all()]
        preview = runner.run()
        self.assertEqual(preview['taskCount'], 1)
        self.assertIn(str(other.pk), preview['skippedNonDevelopmentTaskIds'])
        self.assertEqual([record(x) for x in WorkshopTask.objects.all()], before)
        self.assertEqual([record(x) for x in owned.workshop.resources.all()], resources)
        self.assertFalse(WorkshopExecutionStep.objects.exists())
        self.upgrade()
        other.refresh_from_db()
        self.assertEqual(other.scheduling_mode, 'legacy')



    def test_completed_reports_and_rework_chain_keep_facts_and_identity(self):
        task, _ = self.owned(['sheet', 'wood'])
        self.plan(task)
        self.finish(task)
        self.task_command(task, 'handoffs', decision='rework', recipientUserId='production',
            reworkFrom=5, note='开发返工')
        before = runner.facts(list(WorkshopTask.objects.order_by('created_at', 'id')))
        self.upgrade()
        task.refresh_from_db()
        self.assertEqual(task.cycle, 2)
        self.assertEqual(task.rework_start, 5)
        self.assertEqual(task.reports.count(), 6)
        self.assertEqual(task.handoffs.count(), 1)
        self.assertEqual(task.successors.get().route_segment, 1)
        self.assertEqual(runner.facts(list(WorkshopTask.objects.order_by('created_at', 'id'))), before)
        self.assertEqual(runner.verify()['verifiedTasks'], 2)

    def test_completed_task_can_be_repaired_without_rewriting_execution(self):
        task, _ = self.owned(['wood'])
        self.plan(task)
        self.finish(task)
        reports = [record(x) for x in task.reports.all()]
        self.upgrade()
        task.refresh_from_db()
        self.assertEqual(task.status, 'done')
        self.assertEqual(task.completed_quantity, 10)
        self.assertEqual([record(x) for x in task.reports.all()], reports)


    def test_stale_preview_unknown_route_non_debug_and_estimates_are_rejected(self):
        task, _ = self.owned()
        preview = runner.run()
        task.row_version += 1
        task.save()
        with self.assertRaisesMessage(CommandError, '已变化'):
            runner.run(apply=True, expected_signature=preview['signature'])
        task.operations = ['未知工艺']
        task.save()
        with self.assertRaisesMessage(CommandError, '无法识别'):
            runner.run()
        with override_settings(DEBUG=False), self.assertRaisesMessage(CommandError, 'DEBUG'):
            runner.run(apply=True)
        for value in ['0', '-1', 'NaN', '0.0000001']:
            with self.assertRaisesMessage(CommandError, '正数'):
                runner.run(estimated_unit_hours=value)
