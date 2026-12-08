from copy import deepcopy
from decimal import Decimal
from io import StringIO
from types import SimpleNamespace

from django.apps import apps
from django.core.management import call_command, CommandError
from django.test import TestCase, override_settings

from ..catalogs.models import Ledger, Item
from ..demands.models import DemandDocument
from ..tasks.models import ProcurementTask, TaskProductSource
from ..inventory.models import InventorySnapshot
from ..purchases.models import PurchaseOrder, ReturnRequest, PurchaseAllocation
from ..shared.snapshot_models import ImportedSnapshot
from ..prototype_seed.common import identity, SOURCE
from ..prototype_seed.queries import task_view, purchase_view
from ..prototype_seed.services import seed_prototype, load_fixture
from ..workbench.queries import product_projection


@override_settings(DEBUG=True)
class PrototypeSeedTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.fixture = load_fixture()

    def assert_empty(self):
        for model in apps.get_app_config("procurement_management_api").get_models():
            self.assertEqual(model.objects.count(), self.initial_counts[model.__name__], model.__name__)

    def setUp(self):
        self.initial_counts = {
            model.__name__: model.objects.count()
            for model in apps.get_app_config("procurement_management_api").get_models()
        }

    def test_default_command_previews_and_rolls_back_entire_dataset(self):
        output = StringIO()
        call_command("seed_procurement_prototype", stdout=output)
        self.assertIn('"applied": false', output.getvalue())
        self.assertIn('"procurementtask": 62', output.getvalue())
        self.assert_empty()

    def test_full_dataset_preserves_original_documents_products_and_relations(self):
        result = seed_prototype(apply=True, fixture=self.fixture)
        self.assertTrue(result["applied"])
        self.assertEqual(result["counts"]["procurementtask"], 62)
        self.assertEqual(result["counts"]["taskproduct"], 142)
        self.assertEqual(result["counts"]["purchaseorder"], 8)
        self.assertEqual(result["counts"]["ledger"], 6)
        for original in self.fixture["records"]["tasks"]:
            task = ProcurementTask.objects.get(number=original["id"])
            document = task.sources.get().document
            self.assertEqual(task.title, original["name"])
            self.assertEqual(document.customer_name, original["customer"])
            self.assertEqual(document.requester_name, original.get("requester", ""))
            self.assertEqual(document.source_snapshot["prototype"], original)
            self.assertEqual(task.products.count(), len(original["products"]))
            for product, expected in zip(task.products.order_by("line_no"), original["products"]):
                self.assertEqual(product.item_name, expected["name"])
                self.assertEqual(product.item_code, expected["code"])
                self.assertEqual(product.unit, expected["unit"])
                self.assertEqual(product.quantity, Decimal(str(expected["quantity"])))
                allocation = TaskProductSource.objects.get(task_product=product)
                self.assertEqual(allocation.task_id, task.pk)
                self.assertEqual(allocation.document_id, document.pk)
                self.assertEqual(allocation.demand_line.document_id, document.pk)
                self.assertEqual(allocation.ledger_id, task.ledger_id)
        marker = ImportedSnapshot.objects.get()
        self.assertEqual(marker.payload["prototype"], self.fixture["prototype"])
        # No real accounts, app admins, Auth sessions or business role grants are created.
        for name in ("BusinessRoleRule", "AppPermissionRule"):
            self.assertFalse(apps.get_model("procurement_management_api", name).objects.exists())
        from django.contrib.auth.models import User
        self.assertFalse(User.objects.exists())

    def test_stock_purchase_receipts_returns_and_small_bom_usage_match_prototype(self):
        seed_prototype(apply=True, fixture=self.fixture)
        for original in self.fixture["records"]["inventory"]:
            item = Item.objects.get(code=original["code"], unit=original["unit"])
            snapshot = InventorySnapshot.objects.get(item=item, warehouse_external_id__startswith="inventory:")
            self.assertEqual(snapshot.qualified_on_hand, Decimal(str(original["stock"]["mj"])))
            self.assertEqual(snapshot.warehouse_name, original["warehouse"])
        for original in self.fixture["records"]["purchases"]:
            order = PurchaseOrder.objects.get(number=original["number"])
            line = order.lines.get()
            receipt = line.warehouse_feedbacks.get()
            self.assertEqual(line.quantity, original["quantity"])
            self.assertEqual(receipt.received_quantity, original["received"])
            self.assertEqual(receipt.qualified_quantity, original["stored"])
            self.assertEqual(receipt.abnormal_quantity, original["abnormalQty"])
            self.assertEqual(order.header["prototype"], original)
        self.assertEqual(ReturnRequest.objects.get().number, "示例退货-001")
        self.assertEqual(ReturnRequest.objects.get().quantity, 2)
        self.assertEqual(PurchaseAllocation.objects.count(), 0)

    def test_replay_keeps_user_edits_and_does_not_duplicate_records(self):
        first = seed_prototype(apply=True, fixture=self.fixture)
        task = ProcurementTask.objects.first()
        task.title = "用户后续编辑"
        task.row_version += 1
        task.save()
        second = seed_prototype(apply=True, fixture=self.fixture)
        self.assertTrue(second["replayed"])
        self.assertFalse(second["applied"])
        self.assertEqual(first["counts"], second["counts"])
        task.refresh_from_db()
        self.assertEqual(task.title, "用户后续编辑")
        self.assertEqual(ProcurementTask.objects.count(), 62)
        self.assertEqual(ImportedSnapshot.objects.count(), 1)

    def test_natural_key_collision_rolls_back_and_preserves_existing_row(self):
        existing = Ledger.objects.create(code="BN-001", name="现有真实账套", subject_id="100", created_by_user_id="real")
        with self.assertRaises(CommandError):
            seed_prototype(apply=True, fixture=self.fixture)
        self.assertEqual(Ledger.objects.count(), 1)
        self.assertEqual(Ledger.objects.get().pk, existing.pk)
        self.assertFalse(ProcurementTask.objects.exists())
        self.assertFalse(ImportedSnapshot.objects.exists())

    def test_late_invalid_quantity_rolls_back_all_created_records(self):
        invalid = deepcopy(self.fixture)
        invalid["records"]["purchases"][-1]["quantity"] = -1
        with self.assertRaises(CommandError):
            seed_prototype(apply=True, fixture=invalid)
        self.assert_empty()

    def test_changed_fixture_and_missing_imported_rows_are_rejected(self):
        seed_prototype(apply=True, fixture=self.fixture)
        changed = deepcopy(self.fixture)
        changed["records"]["tasks"][0]["name"] = "changed"
        with self.assertRaisesRegex(CommandError, "内容冲突"):
            seed_prototype(apply=True, fixture=changed)
        ReturnRequest.objects.all().delete()
        with self.assertRaisesRegex(CommandError, "记录已缺失"):
            seed_prototype(apply=True, fixture=self.fixture)
        self.assertFalse(ReturnRequest.objects.exists())

    @override_settings(DEBUG=False)
    def test_production_environment_is_rejected(self):
        with self.assertRaisesRegex(CommandError, "开发环境"):
            seed_prototype(apply=True, fixture=self.fixture)
        self.assert_empty()

    def test_original_progress_projection_expires_after_edits_and_is_shared_for_purchasers(self):
        seed_prototype(apply=True, fixture=self.fixture)
        task = ProcurementTask.objects.get(number="MJ-2026-09-017")
        product = task.products.order_by("line_no").first()
        ctx = SimpleNamespace(roles={"admin"}, can_use_business=True)
        expected = self.fixture["prototype"]["progress"][0]["data"]
        row = product_projection(product, ctx)
        for key, value in expected.items():
            self.assertEqual(row[key], value, key)
        self.assertIsNotNone(task_view(task, ctx))
        self.assertIsNotNone(task_view(task, SimpleNamespace(roles={"purchaser"}, can_use_business=True)))
        document = task.sources.get().document
        document.row_version += 1
        document.save()
        self.assertIsNone(task_view(task, ctx))
        order = PurchaseOrder.objects.first()
        self.assertIsNotNone(purchase_view(order))
        order.row_version += 1
        order.save()
        self.assertIsNone(purchase_view(order))

    def test_missing_original_dates_are_traceable_not_presented_as_original(self):
        seed_prototype(apply=True, fixture=self.fixture)
        document = DemandDocument.objects.get(external_document_id="MJ-2026-P001")
        self.assertTrue(document.source_snapshot["mapping"]["documentDateFallback"])
        self.assertEqual(document.source_snapshot["prototype"]["date"], "")
        self.assertEqual(document.document_date.isoformat(), self.fixture["source"]["referenceDate"])
        self.assertEqual(document.source_app, SOURCE)
        self.assertEqual(document.pk, identity("demanddocument", "MJ-2026-P001"))
