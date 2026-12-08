import json
from pathlib import Path
from unittest.mock import patch
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from ..catalogs.models import Item, Ledger
from ..development_data.repair import prepare
from ..prototype_seed.services import seed_prototype
from ..tasks.models import TaskProduct, IntakeReview, ProcurementTask


@override_settings(DEBUG=True)
class DevelopmentDataTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_prototype(apply=True)
        path = Path(__file__).resolve().parents[1] / "development_data/data/v1.json"
        cls.data = json.loads(path.read_text())
        cls.data["auth"] = {"entities": [{"ledgerCode": p["code"], "id": str(i + 100)} for i, p in enumerate(cls.data["ledgers"])]}

    def setUp(self):
        org = patch("procurement_management_api.development_data.repair.get_auth_organization_snapshot",
                    return_value=([], [{"userId": p["id"]} for p in self.data["employees"]], 1))
        subject = patch("procurement_management_api.development_data.repair.company_subject", side_effect=lambda value: {"id": value, "companyName": "开发主体"})
        org.start()
        subject.start()
        self.addCleanup(org.stop)
        self.addCleanup(subject.stop)

    def test_preview_changes_nothing(self):
        count = Item.objects.count()
        prepare(self.data)
        self.assertEqual(Item.objects.count(), count)
        self.assertEqual(TaskProduct.objects.filter(item__isnull=True).count(), 98)

    def test_all_lines_repaired_and_rerun_preserves_manual_names_and_history(self):
        original = TaskProduct.objects.first()
        original.item_name = "人工修订名称"
        original.save()
        history = list(IntakeReview.objects.values_list("pk", "source_signature", "status"))
        states = list(ProcurementTask.objects.exclude(received_at=None).values_list("pk", "status", "received_at"))
        result = prepare(self.data, apply=True)
        self.assertGreater(result["repairedRecords"], 0)
        self.assertEqual(TaskProduct.objects.filter(item__isnull=True).count(), 0)
        self.assertEqual(TaskProduct.objects.filter(series__isnull=True).count(), 0)
        count = IntakeReview.objects.count()
        prepare(self.data, apply=True)
        self.assertEqual(IntakeReview.objects.count(), count)
        original.refresh_from_db()
        self.assertEqual(original.item_name, "人工修订名称")
        for pk, sig, status in history:
            row = IntakeReview.objects.get(pk=pk)
            self.assertEqual((row.source_signature, row.status), (sig, status))
        self.assertEqual(list(ProcurementTask.objects.exclude(received_at=None).values_list("pk", "status", "received_at")), states)
        self.assertFalse(Ledger.objects.filter(subject_id__startswith="prototype:").exists())
        for spec in self.data["products"]:
            self.assertTrue(Item.objects.filter(code=spec["code"], unit=spec["unit"]).exists())

    def test_manual_identity_conflict_rolls_back_stage(self):
        original = TaskProduct.objects.last()
        original.unit = "人工单位"
        original.save()
        count = Item.objects.count()
        with self.assertRaises(CommandError):
            prepare(self.data, apply=True)
        self.assertEqual(Item.objects.count(), count)
        self.assertEqual(TaskProduct.objects.filter(item__isnull=True).count(), 98)

    def test_repaired_prototype_tasks_have_valid_intake_series_and_defaults(self):
        from ..access.queries import AccessContext, roles_for
        from ..tasks.intake import intake_series

        prepare(self.data, apply=True)
        employees = [{"userId": row["id"], "name": row["name"], "status": "active",
                      "accountStatus": "enabled"} for row in self.data["employees"]]
        user = self.data["employees"][0]["id"]
        ctx = AccessContext(user, user, False, False,
                            roles_for(user, [], employees), [], employees, 1)
        issues = [issue for task in ProcurementTask.objects.all()
                  for group in intake_series(ctx, task) for issue in group["issues"]]
        self.assertEqual(issues, [])

    @override_settings(DEBUG=False)
    def test_production_rejected(self):
        with self.assertRaises(CommandError):
            prepare(self.data, apply=True)
