from unittest.mock import patch

from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.utils import timezone

from ..access.models import BusinessRoleRule
from ..audit.models import BusinessAction
from ..bom.product_archive_client import ProductArchiveSnapshot
from ..catalogs.models import Item, Ledger
from ..development_data.current_repair import repair_current
from ..development_data.current_sources import DEFAULT_USERS
from ..material_sync.models import MaterialSyncBinding
from ..prototype_seed.services import seed_prototype
from ..settings.models import GlobalProcurementSettings
from ..tasks.intake import review_task
from ..tasks.models import IntakeReview, ProcurementTask, TaskProduct
from ..tasks.queries import task_signature
from ..access.queries import AccessContext, roles_for


@override_settings(DEBUG=True)
class CurrentDevelopmentDataTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_prototype(apply=True)

    def setUp(self):
        self.stamp = timezone.now().isoformat()
        self.people = [{"userId": user, "name": user, "status": "在职", "accountStatus": "启用",
                        "departments": [{"deptId": 71}]} for user in DEFAULT_USERS.values()]
        self.departments = [{"deptId": 71, "name": "现有部门"}]
        self.subjects = [{"id": i + 1, "companyName": row.name + "（开发联调）"}
                         for i, row in enumerate(Ledger.objects.all())]
        material = {"id": 13579, "updatedAt": self.stamp, "deleted": False, "materialCode": "ACTUAL-MATERIAL",
                    "materialName": "权威材料", "materialSpec": "真实规格", "unit": "件", "supplyType": "外购"}
        self.materials = [material]
        self.entries = [{"product": {"id": i, "kingdeeCode": code, "unit": unit},
                         "bom": {"treeRows": [{**material, "materialId": material["id"], "quantity": "2"}]}}
                        for i, code, unit in [(130, "9.1.12.0202", "台"), (866, "9.1.12.0267", "套")]]
        for value in [
            patch("procurement_management_api.development_data.current_sources.get_auth_organization_snapshot",
                  return_value=(self.departments, self.people, 1)),
            patch("procurement_management_api.development_data.repair.get_auth_organization_snapshot",
                  return_value=(self.departments, self.people, 1)),
            patch("procurement_management_api.development_data.current_sources.company_subjects", return_value=self.subjects),
            patch("procurement_management_api.bom.product_archive_client.ProductArchiveClient.get_boms",
                  side_effect=lambda **kw: ProductArchiveSnapshot({"items": [row for row in self.entries
                               if row["product"]["kingdeeCode"] in kw["kingdee_codes"]]}, "fresh")),
            patch("procurement_management_api.bom.product_archive_client.ProductArchiveClient.get_materials",
                  return_value=ProductArchiveSnapshot({"items": self.materials, "nextCursor": None,
                                                       "syncUntil": self.stamp}, "fresh")),
        ]:
            value.start()
            self.addCleanup(value.stop)

    def test_preview_executes_all_checks_and_rolls_back(self):
        before = (Item.objects.count(), BusinessAction.objects.count(), IntakeReview.objects.count())
        result = repair_current()
        self.assertFalse(result["applied"])
        self.assertEqual(result["linkedProducts"], 142)
        self.assertEqual(result["intakeIssues"], [])
        self.assertEqual((Item.objects.count(), BusinessAction.objects.count(), IntakeReview.objects.count()), before)
        self.assertEqual(TaskProduct.objects.filter(series=None).count(), 142)
        self.assertFalse(MaterialSyncBinding.objects.exists())

    def test_screenshot_order_is_actionable_and_history_and_other_settings_are_preserved(self):
        settings, _ = GlobalProcurementSettings.objects.get_or_create(key="global", defaults={"created_by_user_id": "human"})
        settings.data["retained"] = {"value": "keep"}
        settings.save()
        other = Ledger.objects.create(code="UNRELATED", name="保留", subject_id="999", created_by_user_id="human")
        histories = list(IntakeReview.objects.values_list("pk", "source_signature", "status", "reviewer_user_id"))
        states = list(ProcurementTask.objects.exclude(received_at=None).values_list("pk", "status", "received_at"))
        result = repair_current(apply=True)
        self.assertEqual((result["intakeTasks"], result["linkedProducts"]), (62, 142))
        self.assertEqual(result["intakeIssues"], [])
        self.assertIn("9.1.10.0081", [row["code"] for row in result["unmatchedProducts"]])
        self.assertEqual(result["unitDifferences"][0]["archiveUnit"], "台")
        self.assertFalse(TaskProduct.objects.filter(item=None).exists())
        self.assertFalse(TaskProduct.objects.filter(series=None).exists())
        self.assertFalse(Item.objects.get(code="9.1.10.0081", unit="套").external_item_id)
        settings.refresh_from_db()
        self.assertEqual(settings.data["retained"], {"value": "keep"})
        self.assertFalse(other.supplierledgerprofile_set.exists())
        for pk, signature, status, reviewer in histories:
            row = IntakeReview.objects.get(pk=pk)
            self.assertEqual((row.source_signature, row.status, row.reviewer_user_id), (signature, status, reviewer))
        self.assertEqual(list(ProcurementTask.objects.exclude(received_at=None).values_list("pk", "status", "received_at")), states)
        task = ProcurementTask.objects.get(number="MJ-2026-09-017")
        self.assertEqual(list(task.products.order_by("line_no").values_list("series__name", flat=True)),
                         ["智能讲台系列", "讲台配件系列", "智能白板系列"])
        version, rounds, audits = task.row_version, IntakeReview.objects.count(), BusinessAction.objects.count()
        repair_current(apply=True)
        task.refresh_from_db()
        self.assertEqual((task.row_version, IntakeReview.objects.count(), BusinessAction.objects.count()), (version, rounds, audits))
        manager = DEFAULT_USERS["manager"]
        BusinessRoleRule.objects.create(role="supervisor", scope_type="employee",
            target_id=manager, created_by_user_id="test-fixture")
        ctx = AccessContext(manager, manager, False, False, roles_for(manager, self.departments, self.people),
                            self.departments, self.people, 1)
        task = review_task(ctx, task.pk, {"expectedVersion": task.row_version, "sourceSignature": task_signature(task),
        "decision": "approve", "ownerUserId": DEFAULT_USERS["purchaser"], "assignments": [{"productId": str(p.pk), "purchaserUserId": DEFAULT_USERS["purchaser"]}
                                                     for p in task.products.all()]})
        self.assertEqual(task.status, "pending_receive")

    def test_manual_identity_conflict_rolls_back_everything(self):
        row = TaskProduct.objects.last()
        row.unit = "人工单位"
        row.save()
        with self.assertRaisesMessage(CommandError, "人工身份修改"):
            repair_current(apply=True)
        self.assertFalse(BusinessRoleRule.objects.exists())
        self.assertFalse(MaterialSyncBinding.objects.exists())
        self.assertEqual(TaskProduct.objects.filter(series=None).count(), 142)

    def test_disabled_users_and_production_are_rejected(self):
        for person in self.people:
            if person["userId"] == DEFAULT_USERS["purchaser"]:
                person["accountStatus"] = "停用"
        with self.assertRaisesMessage(CommandError, "Auth 中缺少有效员工"):
            repair_current(apply=True)
        with override_settings(DEBUG=False), self.assertRaisesMessage(CommandError, "DEBUG"):
            repair_current(apply=True)

    def test_material_identity_conflict_is_reported_and_rolls_back(self):
        Item.objects.create(code="ACTUAL-MATERIAL", unit="箱", name="人工物料", kind="material",
                            default_supply="buy", created_by_user_id="human")
        with self.assertRaisesMessage(CommandError, "不同单位"):
            repair_current(apply=True)
        self.assertEqual(TaskProduct.objects.filter(series=None).count(), 142)
        self.assertFalse(MaterialSyncBinding.objects.exists())
