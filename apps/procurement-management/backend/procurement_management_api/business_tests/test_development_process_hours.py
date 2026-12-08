"""Exercise repaired development tasks through the current planning API."""
from decimal import Decimal
from unittest.mock import patch

from django.core.management.base import CommandError
from django.test import override_settings

from .base import ProcurementTests
from .process_fixtures import ProcessFixtures
from ..demands.models import DemandDocument
from ..development_data.process_upgrade import runner
from ..development_data.process_upgrade.inspection import SCENARIO_DATASET
from ..shared.snapshot_models import ImportedSnapshot
from ..workshops.planning import statistics
from ..workshops.process_models import WorkshopExecutionStep


@override_settings(DEBUG=True)
class DevelopmentProcessHoursTests(ProcessFixtures, ProcurementTests):
    def setUp(self):
        super().setUp()
        self.setup_processes()

    def legacy_development_task(self):
        task, _ = self.issue(['sheet'])
        DemandDocument.objects.filter(task_links__task=task.procurement_task).update(
            source_app=SCENARIO_DATASET)
        return task

    def upgrade(self):
        preview = runner.run()
        return runner.run(apply=True, expected_signature=preview['signature'])

    def test_repaired_estimates_reach_the_planning_api(self):
        task = self.legacy_development_task()
        self.upgrade()
        task.refresh_from_db()
        response = self.api('get', f'workshops/tasks/{task.pk}')['item']
        unit = Decimal('0.2') * len(task.operations)
        self.assertEqual(Decimal(response['statistics']['unitHours']), unit)
        self.assertEqual(Decimal(response['statistics']['totalHours']), unit * task.quantity)
        self.assertEqual(response['statistics']['hoursSource'], 'estimate')
        self.assertEqual(runner.verify()['verifiedSteps'], len(task.operations))
        preview = runner.run()
        replay = runner.run(apply=True, expected_signature=preview['signature'])
        self.assertTrue(replay['replayed'])
        self.assertEqual(WorkshopExecutionStep.objects.count(), len(task.operations))
        self.assertEqual(ImportedSnapshot.objects.filter(source_key=runner.DATASET).count(), 1)

    def test_standard_hours_take_priority_and_mixed_estimates_are_labelled(self):
        task, _ = self.process_issue()
        first, second = list(task.execution_steps.all())
        first.estimate_hours = Decimal('9')
        first.save()
        second.unit_hours = None
        second.estimate_hours = Decimal('0.3')
        second.save()
        result = statistics(task)
        self.assertEqual(Decimal(result['unitHours']), Decimal('0.5'))
        self.assertEqual(Decimal(result['totalHours']), Decimal('5'))
        self.assertEqual(result['hoursSource'], 'estimate')

    def test_previous_cycle_estimate_is_not_reused(self):
        task, _ = self.process_issue(hours=None, piece=None)
        task.execution_steps.update(estimate_hours=Decimal('0.2'), estimate_cycle=task.cycle)
        task.cycle += 1
        task.save()
        result = statistics(task)
        self.assertIsNone(result['unitHours'])
        self.assertIsNone(result['totalHours'])
        self.assertEqual(result['hoursSource'], 'missing')

    def test_rework_counts_only_the_required_steps(self):
        task, _ = self.process_issue(hours=None, piece=None)
        task.cycle = 2
        task.rework_start = 1
        task.save()
        task.execution_steps.filter(position=1).update(
            estimate_hours=Decimal('0.3'), estimate_cycle=2)
        result = statistics(task)
        self.assertEqual(Decimal(result['unitHours']), Decimal('0.3'))
        self.assertEqual(Decimal(result['totalHours']), Decimal('3'))

    def test_missing_hours_are_rejected_by_repair_verification(self):
        task = self.legacy_development_task()
        self.upgrade()
        task.execution_steps.update(unit_hours=None, estimate_hours=None)
        with self.assertRaisesMessage(CommandError, '工时'):
            runner.verify()

    def test_step_and_checkpoint_creation_roll_back_together(self):
        task = self.legacy_development_task()
        preview = runner.run()
        before = runner.facts([task])
        with patch.object(runner, 'verify_tasks', side_effect=CommandError('验收失败')):
            with self.assertRaisesMessage(CommandError, '验收失败'):
                runner.run(apply=True, expected_signature=preview['signature'])
        task.refresh_from_db()
        self.assertEqual(task.scheduling_mode, 'legacy')
        self.assertFalse(task.execution_steps.exists())
        self.assertEqual(runner.facts([task]), before)
        self.assertFalse(ImportedSnapshot.objects.filter(source_key=runner.DATASET).exists())
