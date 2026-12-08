"""Exercise real domain transitions in an isolated database, including rollback."""
from pathlib import Path
from unittest.mock import patch

from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from . import test_development_rebuild as fixtures
from ..catalogs.models import Supplier
from ..development_data.rebuild.reset import records
from ..development_data.scenarios import runner
from ..development_data.scenarios.common import DATASET
from ..settings.models import GlobalProcurementSettings
from ..tasks.models import ProcurementTask
from ..warehouse.models import WarehouseFeedback
from ..workshops.models import WorkshopTask


@override_settings(DEBUG=True)
class OperationScenarioTests(TestCase):
    get_materials = fixtures.DevelopmentCaseTests.get_materials

    def setUp(self):
        fixtures.DevelopmentCaseTests.setUp(self)
        from ..development_data.rebuild.catalog import source
        self.source = source()
        self.source["departments"] = [{"deptId": "existing-department", "name": "现有部门"}]
        from ..development_data.rebuild.catalog import contexts
        from ..workshops.configuration import initialize
        initialize(contexts(self.source)["manager"], self.ledger.pk)
        source_patch = patch.object(runner, "source", return_value=self.source)
        source_patch.start()
        self.addCleanup(source_patch.stop)

    def test_preview_rolls_back_data_configuration_and_files(self):
        before = records()
        config = GlobalProcurementSettings.objects.get().data
        result = runner.prepare()
        self.assertFalse(result["applied"])
        self.assertGreaterEqual(len(result["scenarios"]), 100)
        self.assertEqual(records(), before)
        self.assertEqual(GlobalProcurementSettings.objects.get().data, config)
        self.assertFalse(runner.manifest())
        self.assertFalse(list(Path(self.media.name).rglob("content")))

    def test_apply_is_additive_replay_preserves_manual_work_and_warehouse_truth(self):
        untouched = Supplier.objects.create(code="HUMAN", name="人工资料", created_by_user_id="human")
        before = records()
        result = runner.prepare(apply=True)
        task = ProcurementTask.objects.get(pk=next(row["id"] for row in result["scenarios"] if row["key"] == "bom-ready"))
        task.note = "手工调试结果"
        task.save()
        counts = records()
        self.assertTrue(runner.prepare(apply=True)["replayed"])
        self.assertEqual(counts, records())
        task.refresh_from_db()
        self.assertEqual(task.note, "手工调试结果")
        self.assertTrue(Supplier.objects.filter(pk=untouched.pk).exists())
        for table, ids in before.items():
            self.assertTrue(set(ids) <= set(counts[table]))
        self.assertFalse(WarehouseFeedback.objects.exists())
        self.assertEqual(set(WorkshopTask.objects.values_list("workshop__code", flat=True)), {"sheet", "wood", "assembly"})
        self.assertTrue({"pending", "scheduled", "running", "done", "handed_off"} <= set(WorkshopTask.objects.values_list("status", flat=True)))
        from ..assembly.kitting import ready_quantity
        from ..assembly.models import AssemblyTarget
        for target in AssemblyTarget.objects.all():
            ready, reasons = ready_quantity(target)
            self.assertEqual(ready, 0)
            self.assertTrue(reasons)
            self.assertFalse(any("状态未知" in reason for reason in reasons))
        self.assertFalse(runner.verify()["missing"])

    def test_failure_cleans_written_files_and_rolls_back_all_stages(self):
        before = records()
        with patch.object(runner.relations, "prepare", side_effect=ValueError("late stage failed")):
            with self.assertRaisesMessage(ValueError, "late stage failed"):
                runner.prepare(apply=True)
        self.assertEqual(records(), before)
        self.assertFalse(runner.manifest())
        self.assertFalse(list(Path(self.media.name).rglob("content")))

    def test_non_debug_and_missing_records_fail_explicitly(self):
        with override_settings(DEBUG=False), self.assertRaises(CommandError):
            runner.prepare(apply=True)
        with self.assertRaisesMessage(CommandError, "尚未生成"):
            runner.verify()
