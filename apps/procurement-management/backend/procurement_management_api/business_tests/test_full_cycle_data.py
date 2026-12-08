import tempfile
from importlib import import_module
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

from django.core.management.base import CommandError
from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone

from ..access.models import BusinessRoleRule
from ..attachments.models import Attachment
from ..bom.product_archive_client import ProductArchiveSnapshot
from ..catalogs.models import Item, Ledger, Supplier, ProductSeries
from ..development_data.full_cycle.common import DATASET, DEFAULT_PEOPLE, DEFAULT_PRODUCT, identity
from ..development_data.full_cycle.lifecycle import cleanup, manifest
from ..development_data.full_cycle.runner import prepare
from ..development_data.full_cycle.sources import read_sources
from ..development_data.full_cycle.verification import verify
from ..settings.models import GlobalProcurementSettings
from ..tasks.models import ProcurementTask, TaskArchive


@override_settings(DEBUG=True)
class FullCycleDataTests(TestCase):
    def setUp(self):
        # Only the disposable test manager has approval authority; the data
        # preparation command must not grant production supervisor access.
        BusinessRoleRule.objects.create(role="supervisor", scope_type="employee",
            target_id=DEFAULT_PEOPLE["manager"], created_by_user_id="test-fixture")
        from types import SimpleNamespace
        from .parts_warehouse import PartsWarehouse
        warehouse = PartsWarehouse(SimpleNamespace(pk='isolated-full-cycle'), lambda: Item.objects.filter(enabled=True).order_by('created_at', 'pk'))
        warehouse.warehouses = []
        stock_patch = patch('procurement_management_api.warehouse_sync.client.WarehouseClient.page', side_effect=warehouse.page)
        stock_patch.start()
        self.addCleanup(stock_patch.stop)
        self.media = tempfile.TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        setting = override_settings(MEDIA_ROOT=self.media.name)
        setting.enable()
        self.addCleanup(setting.disable)
        self.stamp = timezone.now().isoformat()
        self.materials = [{"id": index, "updatedAt": self.stamp, "materialCode": f"FULL-{index}",
            "materialName": name, "materialSpec": "测试规格", "unit": unit,
            "materialCategory": "原材料", "supplyType": supply, "deleted": False}
            for index, name, unit, supply in [(101, "采购部件", "件", "外购"),
                (102, "自制部件", "件", "自制"), (103, "小数用量板材", "张", "外购")]]
        self.product = {"id": 1001, "kingdeeCode": DEFAULT_PRODUCT, "name": "权威产品名称", "model": "权威型号", "unit": "台"}
        self.bom = {"revision": "source-v1", "nodeCount": 3, "treeRows": [
            {**row, "id": row["id"] + 1000, "materialId": row["id"],
             "quantity": qty, "extendedQuantity": qty, "children": []}
            for row, qty in zip(self.materials, ["2", "1", "0.0002"])]}
        employees = [{"userId": user, "name": user, "status": "在职", "accountStatus": "启用"}
                     for user in DEFAULT_PEOPLE.values()]
        patches = [
            patch("procurement_management_api.development_data.full_cycle.sources.get_auth_organization_snapshot", return_value=([], employees, 1)),
            patch("procurement_management_api.development_data.full_cycle.sources.company_subject", return_value={"id": 1, "name": "权威公司"}),
            patch("procurement_management_api.bom.product_archive_client.ProductArchiveClient.get_boms",
                  return_value=ProductArchiveSnapshot({"ok": True, "items": [{"product": self.product, "bom": self.bom}]}, "fresh")),
            patch("procurement_management_api.bom.product_archive_client.ProductArchiveClient.get_materials", side_effect=self.get_materials),
        ]
        for value in patches:
            value.start()
            self.addCleanup(value.stop)

    def get_materials(self, params):
        requested = {int(value) for value in params["materialIds"].split(",")}
        return ProductArchiveSnapshot({"ok": True, "items": [row for row in self.materials if row["id"] in requested],
                                       "nextCursor": None, "syncUntil": self.stamp}, "fresh")

    def test_preview_runs_full_workflow_and_leaves_no_data_or_files(self):
        counts = (Ledger.objects.count(), Item.objects.count(), BusinessRoleRule.objects.count())
        result = prepare()
        self.assertFalse(result["applied"])
        self.assertEqual(result["archiveCommand"], "passed")
        self.assertEqual((Ledger.objects.count(), Item.objects.count(), BusinessRoleRule.objects.count()), counts)
        self.assertFalse(ProcurementTask.objects.exists())
        self.assertFalse(manifest())
        self.assertEqual(list(Path(self.media.name).iterdir()), [])

    def test_live_domain_commands_close_cycle_rerun_preserves_edits_and_cleanup(self):
        unrelated = Ledger.objects.create(code="KEEP", name="保留", subject_id="1", created_by_user_id="human")
        result = prepare(apply=True)
        self.assertTrue(all(check["done"] for check in result["archiveChecks"]))
        self.assertEqual(result["nodePercentages"]["assembly"], 100)
        self.assertEqual(result["counts"]["payments"], 3)
        self.assertFalse(TaskArchive.objects.exists())
        original = ProcurementTask.objects.get(pk=result["cases"]["execution"]["taskId"])
        original.note = "人工联调记录"
        original.save()
        self.assertTrue(prepare(apply=True)["replayed"])
        original.refresh_from_db()
        self.assertEqual(original.note, "人工联调记录")
        with self.assertRaisesMessage(CommandError, "参数不同"):
            prepare(apply=True, people={**DEFAULT_PEOPLE, "finance": DEFAULT_PEOPLE["purchaser"]})
        source = read_sources(DEFAULT_PRODUCT, DEFAULT_PEOPLE, "1")
        report = verify(source)
        self.assertTrue(report["bomCanConfirm"])
        self.assertTrue(Attachment.objects.exists())
        self.assertEqual(Item.objects.get(code=DEFAULT_PRODUCT).name, "权威产品名称")
        self.assertGreater(cleanup()["records"], 0)
        self.assertTrue(manifest())
        with self.captureOnCommitCallbacks(execute=True):
            cleanup(apply=True)
        self.assertTrue(Ledger.objects.filter(pk=unrelated.pk).exists())
        self.assertFalse(ProcurementTask.objects.exists())
        self.assertFalse(Supplier.objects.filter(created_by_user_id=DATASET).exists())
        self.assertFalse(BusinessRoleRule.objects.filter(created_by_user_id=DATASET).exists())
        self.assertEqual(list(Path(self.media.name).iterdir()), [])
        self.assertFalse(GlobalProcurementSettings.objects.get().data["productRules"]["categoryPurchasers"])

    def test_failure_rolls_back_database_and_invoice_file(self):
        with patch("procurement_management_api.development_data.full_cycle.runner.validate_created", side_effect=CommandError("模拟失败")):
            with self.assertRaisesMessage(CommandError, "模拟失败"):
                prepare(apply=True)
        self.assertFalse(ProcurementTask.objects.exists())
        self.assertFalse(Attachment.objects.exists())
        self.assertFalse(manifest())
        self.assertEqual(list(Path(self.media.name).iterdir()), [])

    def test_production_and_missing_auth_users_are_rejected_without_writes(self):
        with override_settings(DEBUG=False), self.assertRaises(CommandError):
            prepare(apply=True)
        with self.assertRaisesMessage(CommandError, "Auth 中缺少有效员工"):
            prepare(apply=True, people={**DEFAULT_PEOPLE, "manager": "not-in-auth"})
        self.assertFalse(Ledger.objects.exists())

    @skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL legacy schema")
    def test_legacy_feedback_schema_repaired_before_complete_workflow(self):
        migration = import_module("procurement_management_api.migrations.0031_repair_feedback_order_line_nullability")
        with connection.schema_editor() as editor:
            editor.execute('ALTER TABLE "warehouse_feedbacks" ALTER COLUMN "order_line_id" SET NOT NULL')
            migration.repair(None, editor)
            migration.repair(None, editor)
        self.assertEqual(prepare()["archiveCommand"], "passed")

    def test_cleanup_refuses_shared_record_reference(self):
        result = prepare(apply=True)
        series = ProductSeries.objects.get(pk=identity("series"))
        Item.objects.create(code="HUMAN-ITEM", name="人工数据", unit="件", kind="finished",
                            default_supply="buy", series=series, created_by_user_id="human")
        with self.assertRaisesMessage(CommandError, "非联调记录引用"):
            cleanup(apply=True)
        self.assertTrue(manifest())
        self.assertTrue(Ledger.objects.filter(pk=result["ledgerId"]).exists())
