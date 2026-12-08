from django.test import TestCase, override_settings
from django.core.management.base import CommandError
from ..prototype_seed.services import seed_prototype
from ..prototype_seed.workshops import seed_workshops, load_workshop_fixture
from ..shared.snapshot_models import ImportedSnapshot
from ..workshops.models import Workshop, WorkshopTask, ProductionReport
from ..assembly.models import AssemblyTarget
from ..workshops.references import reference_rows
from .base import ProcurementMixin


@override_settings(DEBUG=True)
class WorkshopSeedTests(ProcurementMixin, TestCase):
    def test_preview_replay_and_original_rows(self):
        seed_prototype(apply=True)
        preview = seed_workshops()
        self.assertFalse(preview["applied"])
        self.assertEqual(Workshop.objects.count(), 0)
        result = seed_workshops(apply=True)
        self.assertEqual(result["referenceRows"], len(load_workshop_fixture()["rows"]))
        self.assertEqual(Workshop.objects.count(), 18)
        self.assertTrue(AssemblyTarget.objects.exists())
        self.assertFalse(WorkshopTask.objects.exists())
        self.assertFalse(ProductionReport.objects.exists())
        rows = reference_rows(self.ctx(), {})
        self.assertEqual(len(rows), 10)
        self.assertTrue(all(x["readOnly"] for x in rows))
        self.assertTrue(all(x["operationTotals"][0] is None for x in rows))
        self.assertTrue(seed_workshops(apply=True)["replayed"])
        self.assertEqual(ImportedSnapshot.objects.filter(source_key__endswith=":workshops").count(), 1)

    def test_requires_base_and_refuses_configuration_overwrite(self):
        with self.assertRaises(CommandError):
            seed_workshops(apply=True)
        seed_prototype(apply=True)
        from ..prototype_seed.common import identity
        ledger = identity("ledger", "mj")
        Workshop.objects.create(ledger_id=ledger, code="sheet", name="用户配置", created_by_user_id="manager")
        with self.assertRaises(CommandError):
            seed_workshops(apply=True)
        self.assertEqual(Workshop.objects.count(), 1)
