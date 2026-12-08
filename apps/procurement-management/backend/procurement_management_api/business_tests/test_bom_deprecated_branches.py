from copy import deepcopy
from decimal import Decimal
from unittest.mock import patch

from django.test import TransactionTestCase
from django.utils import timezone

from ..bom.models import BomRun, BomRunLine, MaterialDisposition
from ..bom.product_archive_client import ProductArchiveSnapshot
from ..inventory.models import WarehouseInventoryFact
from ..material_sync.models import MaterialSyncBinding
from ..production.models import ProductionOrder
from ..purchases.models import PurchaseOrder
from ..warehouse_sync.live_inventory import read_inventory
from .base import ProcurementMixin
from .legacy_bom_fixture import confirm_historical_bom


class DeprecatedBomBranchTests(ProcurementMixin, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.bom = {"revision": "unchanged-bom-revision", "treeRows": []}
        self.archive = ProductArchiveSnapshot({
            "ok": True,
            "items": [{
                "product": {"id": 1001, "kingdeeCode": self.item.code},
                "bom": self.bom,
            }],
        }, "fresh")
        self.materials = {}
        for method, kwargs in (
            ("get_boms", {"return_value": self.archive}),
            ("get_materials", {"side_effect": self.material_page}),
        ):
            mocked = patch(
                "procurement_management_api.bom.product_archive_client.ProductArchiveClient." + method,
                **kwargs,
            )
            setattr(self, method, mocked.start())
            self.addCleanup(mocked.stop)

    def node(self, node_id, material_id, *, item=None, children=None, **values):
        row = {
            "id": node_id,
            "materialId": material_id,
            "materialCode": item.code if item else f"PART-{material_id}",
            "materialName": item.name if item else f"部件 {material_id}",
            "materialSpec": item.model if item else "",
            "unit": item.unit if item else "件",
            "materialCategory": "原材料",
            "supplyType": "外购",
            "quantity": "1",
            "extendedQuantity": "1",
            "materialStatus": "启用",
            "deleted": False,
            "children": children or [],
            **values,
        }
        self.materials[material_id] = {
            "id": material_id,
            "updatedAt": timezone.now().isoformat(),
            **{key: row[key] for key in (
                "materialCode", "materialName", "materialSpec", "unit",
                "materialCategory", "supplyType",
            )},
            "deleted": row["deleted"] or row["materialStatus"] == "废弃",
        }
        return row

    def material_page(self, params):
        requested = [int(value) for value in params["materialIds"].split(",")]
        return ProductArchiveSnapshot({
            "ok": True,
            "items": [dict(self.materials[value]) for value in requested],
            "nextCursor": None,
            "syncUntil": timezone.now().isoformat(),
        }, "fresh")

    def data(self, task):
        return {"taskProductId": task["products"][0]["id"], "expectedVersion": task["version"]}

    def preview(self, task):
        return self.api("post", "bom-runs/preview", self.data(task), user="buyer")["item"]

    def create_run(self, task):
        return self.api("post", "bom-runs", self.data(task), user="buyer", status=201)["item"]

    def confirm(self, run, *, status=200):
        return confirm_historical_bom(self, run, [{
                "runLineId": line["id"], "action": "purchase", "quantity": line["quantity"],
            } for line in run["lines"]], status=status)

    def test_excludes_entire_branches_before_sync_inventory_and_execution(self):
        self.bom["treeRows"] = [
            self.node(1, 201, deleted=True, unit="", children=[
                self.node(2, 202, children=[self.node(3, 203)]),
            ]),
            self.node(4, 204, materialStatus="废弃"),
            self.node(5, 101, item=self.item),
        ]
        original = deepcopy(self.archive.payload)
        task = self.received_task()
        with patch(
            "procurement_management_api.warehouse_sync.live_inventory.read_inventory",
            wraps=read_inventory,
        ) as inventory:
            preview = self.preview(task)
            self.assertTrue(preview["canConfirm"])
            self.assertEqual([row["sourceNodeId"] for row in preview["lines"]], ["5"])
            self.assertEqual(preview["lines"][0]["sourceLevelPath"], "3")
            run = self.create_run(task)
            self.confirm(run)
        self.assertTrue(inventory.called)
        for call in inventory.call_args_list:
            self.assertEqual(set(map(str, call.args[1])), {str(self.item.pk)})
        self.assertTrue(self.get_materials.called)
        for call in self.get_materials.call_args_list:
            self.assertEqual(call.args[0]["materialIds"], "101")
        self.assertEqual(list(MaterialSyncBinding.objects.values_list("pk", flat=True)), [101])
        self.assertEqual(BomRunLine.objects.count(), 1)
        self.assertEqual(WarehouseInventoryFact.objects.exclude(item=self.item).count(), 0)
        self.assertEqual(PurchaseOrder.objects.get().lines.get().item_id, self.item.pk)
        self.assertFalse(ProductionOrder.objects.exists())
        stored = BomRun.objects.get(pk=run["id"]).bom_source_snapshot["treeRows"]
        self.assertEqual([row["id"] for row in stored], [5])
        self.assertEqual(self.archive.payload, original)

    def test_preserves_surviving_nested_paths_parent_ids_and_quantities(self):
        self.bom["treeRows"] = [
            self.node(10, 210, materialStatus="废弃"),
            self.node(20, 101, item=self.item, quantity="2", extendedQuantity="2", children=[
                self.node(21, 211, deleted=True, children=[self.node(22, 212)]),
                self.node(23, 102, quantity="3", extendedQuantity="6"),
            ]),
        ]
        run = self.create_run(self.received_task())
        lines = list(BomRunLine.objects.filter(run_id=run["id"]).order_by("line_no"))
        self.assertEqual([line.source_node_id for line in lines], ["20", "23"])
        self.assertEqual([line.source_level_path for line in lines], ["2", "2.2"])
        self.assertEqual([line.quantity for line in lines], [Decimal("20"), Decimal("60")])
        self.assertEqual(lines[1].parent_line_id, lines[0].pk)
        tree = BomRun.objects.get(pk=run["id"]).bom_source_snapshot["treeRows"]
        self.assertEqual([row["id"] for row in tree[0]["children"]], [23])
        self.assertTrue(tree[0]["hasChildren"])

    def test_all_deprecated_is_missing_bom_without_sync_inventory_or_business_writes(self):
        self.bom["treeRows"] = [
            self.node(1, 201, deleted=True, children=[self.node(2, 202)]),
            self.node(3, 203, materialStatus="废弃"),
        ]
        task = self.received_task()
        with patch("procurement_management_api.warehouse_sync.live_inventory.read_inventory") as inventory:
            preview = self.preview(task)
            self.assertFalse(preview["canConfirm"])
            self.assertTrue(preview["missingBom"])
            self.assertEqual(preview["lines"], [])
            self.assertEqual([issue["code"] for issue in preview["blockingIssues"]], ["MISSING_BOM"])
            result = self.api("post", "bom-runs", self.data(task), user="buyer", status=409)
        self.assertEqual(result["code"], "MISSING_BOM")
        self.get_materials.assert_not_called()
        inventory.assert_not_called()
        self.assertFalse(MaterialSyncBinding.objects.exists())
        self.assertFalse(BomRun.objects.exists())
        self.assertFalse(PurchaseOrder.objects.exists())

    def test_live_parts_inventory_never_contains_excluded_descendants(self):
        self.bom["treeRows"] = [
            self.node(1, 201, deleted=True, children=[
                self.node(2, 202, materialStatus="废弃", children=[self.node(3, 203)]),
            ]),
            self.node(4, 101, item=self.item),
        ]
        self.default_warehouse.set_stock(self.item, "15")
        task = self.received_task()
        with patch(
            "procurement_management_api.tasks.parts_planning.read_inventory",
            wraps=read_inventory,
        ) as inventory:
            run = self.api("post", "bom-runs", {
                **self.data(task), "liveInventory": True, "planningQuantity": "5",
            }, user="buyer", status=201)["item"]
        self.assertEqual(set(map(str, inventory.call_args.args[1])), {str(self.item.pk)})
        self.assertEqual([row["sourceNodeId"] for row in run["lines"]], ["4"])
        self.assertEqual(run["lines"][0]["sourceLevelPath"], "2")
        self.assertEqual([row["itemId"] for row in run["inventory"]["rows"]], [str(self.item.pk)])
        self.assertEqual(Decimal(run["inventory"]["rows"][0]["quantity"]), 5)
        self.assertEqual(self.get_materials.call_args.args[0]["materialIds"], "101")

    def test_live_parts_rejects_all_deprecated_before_warehouse_read(self):
        self.bom["treeRows"] = [
            self.node(1, 201, materialStatus="废弃", children=[self.node(2, 202)]),
        ]
        task = self.received_task()
        with patch("procurement_management_api.tasks.parts_planning.read_inventory") as inventory:
            result = self.api("post", "bom-runs", {
                **self.data(task), "liveInventory": True,
            }, user="buyer", status=409)
        self.assertEqual(result["code"], "MISSING_BOM")
        inventory.assert_not_called()
        self.get_materials.assert_not_called()
        self.assertFalse(BomRun.objects.exists())

    def test_excluded_branch_does_not_consume_repeated_material_stock_budget(self):
        self.bom["treeRows"] = [
            self.node(1, 201, deleted=True, children=[
                self.node(2, 101, item=self.item, quantity="100", extendedQuantity="100"),
            ]),
            self.node(3, 101, item=self.item),
            self.node(4, 101, item=self.item),
        ]
        self.default_warehouse.set_stock(self.item, "15")
        rows = self.preview(self.received_task())["lines"]
        self.assertEqual([row["sourceLevelPath"] for row in rows], ["2", "3"])
        self.assertEqual([Decimal(row["quantity"]) for row in rows], [Decimal("10")] * 2)
        self.assertEqual([Decimal(row["availableOwnQuantity"]) for row in rows], [Decimal("15"), Decimal("5")])
        self.assertEqual([Decimal(row["shortageQuantity"]) for row in rows], [Decimal("0"), Decimal("5")])

    def test_new_deprecation_invalidates_old_run_even_without_bom_revision_change(self):
        self.bom["treeRows"] = [self.node(1, 101, item=self.item), self.node(2, 102)]
        task = self.received_task()
        old_run = self.create_run(task)
        old_snapshot = deepcopy(BomRun.objects.get(pk=old_run["id"]).bom_source_snapshot)
        self.bom["treeRows"][0]["deleted"] = True
        rejected = self.confirm(old_run, status=409)
        self.assertEqual(rejected["code"], "BOM_SOURCE_CHANGED")
        self.assertFalse(PurchaseOrder.objects.exists())
        new_run = self.create_run(task)
        self.assertNotEqual(new_run["sourceSignature"], old_run["sourceSignature"])
        self.assertEqual([line["sourceNodeId"] for line in new_run["lines"]], ["2"])
        self.assertEqual(new_run["lines"][0]["sourceLevelPath"], "2")
        self.confirm(new_run)
        old = BomRun.objects.get(pk=old_run["id"])
        self.assertEqual(old.bom_source_snapshot, old_snapshot)
        self.assertEqual(old.lines.count(), 2)
        self.assertIsNone(old.confirmed_at)

    def test_repreview_preserves_confirmed_history_and_existing_execution(self):
        self.bom["treeRows"] = [self.node(1, 101, item=self.item), self.node(2, 102)]
        task = self.received_task()
        old_run = self.create_run(task)
        self.confirm(old_run)
        orders = list(PurchaseOrder.objects.order_by("pk").values())
        dispositions = list(MaterialDisposition.objects.order_by("pk").values())
        old_snapshot = deepcopy(BomRun.objects.get(pk=old_run["id"]).bom_source_snapshot)
        self.bom["treeRows"][0]["materialStatus"] = "废弃"
        self.assertTrue(self.preview(task)["canConfirm"])
        self.create_run(task)
        self.assertEqual(list(PurchaseOrder.objects.order_by("pk").values()), orders)
        self.assertEqual(list(MaterialDisposition.objects.order_by("pk").values()), dispositions)
        self.assertEqual(BomRun.objects.get(pk=old_run["id"]).bom_source_snapshot, old_snapshot)

    def test_valid_material_sync_errors_still_block_confirmation(self):
        self.bom["treeRows"] = [
            self.node(1, 201, deleted=True),
            self.node(2, 101, item=self.item, unit=""),
        ]
        task = self.received_task()
        preview = self.preview(task)
        self.assertFalse(preview["canConfirm"])
        self.assertEqual(preview["blockingIssues"][0]["code"], "INVALID_SOURCE_MATERIAL")
        self.api("post", "bom-runs", self.data(task), user="buyer", status=409)
        self.assertFalse(BomRun.objects.exists())

    def test_valid_bom_without_status_flags_keeps_paths_and_can_confirm(self):
        row = self.node(1, 101, item=self.item)
        row.pop("deleted")
        row.pop("materialStatus")
        self.bom["treeRows"] = [row]
        run = self.create_run(self.received_task())
        self.assertEqual(run["lines"][0]["sourceLevelPath"], "1")
        self.assertEqual(Decimal(run["lines"][0]["quantity"]), 10)
        self.confirm(run)
        self.assertEqual(PurchaseOrder.objects.get().lines.get().quantity, 10)
