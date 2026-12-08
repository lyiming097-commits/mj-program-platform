from decimal import Decimal
from unittest.mock import patch
from django.utils import timezone
from ..purchases.models import PurchaseOrder
from ..production.models import ProductionOrder
from ..inventory.models import InventorySnapshot, InventoryReservation, WarehouseInventoryFact
from ..demands.models import DemandDocument
from ..bom.product_archive_client import ProductArchiveSnapshot
from django.test import TransactionTestCase
from .base import ProcurementMixin
from .legacy_bom_fixture import confirm_historical_bom


class BomInventoryTests(ProcurementMixin, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.archive_response = ProductArchiveSnapshot({
            "ok": True,
            "items": [{
                "product": {
                    "id": 1001,
                    "kingdeeCode": self.item.code,
                    "name": self.item.name,
                    "unit": self.item.unit,
                },
                "bom": {
                    "productId": 1001,
                    "revision": "test-revision",
                    "nodeCount": 1,
                    "treeRows": [{
                        "id": 9001,
                        "materialId": 101,
                        "materialCode": self.item.code,
                        "materialName": self.item.name,
                        "materialSpec": self.item.model,
                        "unit": self.item.unit,
                        "materialCategory": "成品",
                        "supplyType": "外购",
                        "quantity": "1",
                        "extendedQuantity": "1",
                        "children": [],
                    }],
                },
            }],
            "total": 1,
        }, "fresh")
        self.archive_patch = patch(
            "procurement_management_api.bom.product_archive_client.ProductArchiveClient.get_boms",
            return_value=self.archive_response,
        )
        self.archive_mock = self.archive_patch.start()
        self.addCleanup(self.archive_patch.stop)
        self.source_material = {
            "id": 101, "updatedAt": timezone.now().isoformat(), "materialCode": self.item.code,
            "materialName": self.item.name, "materialSpec": self.item.model, "unit": self.item.unit,
            "materialCategory": "原材料", "supplyType": "外购", "deleted": False,
        }
        self.material_patch = patch(
            "procurement_management_api.bom.product_archive_client.ProductArchiveClient.get_materials",
            side_effect=lambda params: ProductArchiveSnapshot({"ok": True, "items": [dict(self.source_material)], "nextCursor": None, "syncUntil": timezone.now().isoformat()}, "fresh"),
        )
        self.material_mock = self.material_patch.start()
        self.addCleanup(self.material_patch.stop)

    def bom_run(self, task):
        return self.api(
            "post",
            "bom-runs",
            {
                "taskProductId": task["products"][0]["id"],
                "expectedVersion": task["version"],
            },
            user="buyer",
            status=201,
        )["item"]

    def confirm(self, run, action="purchase", qty="10", extra="0", **values):
        row = {
            "runLineId": run["lines"][0]["id"],
            "action": action,
            "quantity": qty,
            "extraStockQuantity": extra,
            **values,
        }
        if action == 'purchase':
            return confirm_historical_bom(self, run, [row])['item']
        return self.api(
            "post",
            f"bom-runs/{run['id']}/confirm",
            {"expectedVersion": run["version"], "items": [row]},
            user="buyer",
        )["item"]

    def test_missing_bom_is_read_only_and_confirmation_is_blocked(self):
        task = self.received_task()
        self.archive_mock.return_value = ProductArchiveSnapshot({
                "ok": True,
                "items": [{
                    "product": {
                        "id": 1001,
                        "kingdeeCode": self.item.code,
                        "name": self.item.name,
                        "unit": self.item.unit,
                    },
                    "bom": None,
                }],
                "total": 1,
            }, "fresh")
        preview = self.api(
            "post",
            "bom-runs/preview",
            {"taskProductId": task["products"][0]["id"], "expectedVersion": task["version"]},
            user="buyer",
        )["item"]
        self.assertTrue(preview["missingBom"])
        self.assertFalse(preview["canConfirm"])
        self.api(
            "post",
            "bom-runs",
            {"taskProductId": task["products"][0]["id"], "expectedVersion": task["version"]},
            user="buyer",
            status=409,
        )

    def test_confirmation_rejects_a_changed_product_archive_revision(self):
        task = self.received_task()
        run = self.bom_run(task)
        changed_payload = {
            **self.archive_response.payload,
            "items": [{
                **self.archive_response.payload["items"][0],
                "bom": {
                    **self.archive_response.payload["items"][0]["bom"],
                    "revision": "changed-revision",
                },
            }],
        }
        self.archive_mock.return_value = ProductArchiveSnapshot(changed_payload, "fresh")

        self.api(
            "post",
            f"bom-runs/{run['id']}/confirm",
            {
                "expectedVersion": run["version"],
                "items": [{
                    "runLineId": run["lines"][0]["id"],
                    "action": "purchase",
                    "quantity": "10",
                }],
            },
            user="buyer",
            status=409,
        )

    def test_confirmation_rejects_an_expired_product_archive_cache(self):
        task = self.received_task()
        run = self.bom_run(task)
        self.archive_mock.return_value = ProductArchiveSnapshot(self.archive_response.payload, "stale")

        self.api(
            "post",
            f"bom-runs/{run['id']}/confirm",
            {
                "expectedVersion": run["version"],
                "items": [{
                    "runLineId": run["lines"][0]["id"],
                    "action": "purchase",
                    "quantity": "10",
                }],
            },
            user="buyer",
            status=409,
        )

    def test_confirmation_rejects_a_changed_inventory_snapshot(self):
        task = self.received_task()
        run = self.bom_run(task)
        WarehouseInventoryFact.objects.filter(item=self.item).update(qualified_on_hand=1, row_version=2)

        self.api(
            "post",
            f"bom-runs/{run['id']}/confirm",
            {
                "expectedVersion": run["version"],
                "items": [{
                    "runLineId": run["lines"][0]["id"],
                    "action": "purchase",
                    "quantity": "10",
                }],
            },
            user="buyer",
            status=409,
        )

    def test_submitted_execution_cannot_be_overwritten_and_transaction_rolls_back(self):
        task = self.received_task()
        run = self.confirm(self.bom_run(task))
        draft = self.api(
            "get", f"purchases/{run['purchaseDrafts'][0]['id']}", user="buyer"
        )["item"]
        payload = self.purchase_payload(
            purpose="task", expectedVersion=draft["version"]
        )
        payload["lines"][0].update(
            id=draft["lines"][0]["id"], dispositionId=draft["lines"][0]["dispositionId"]
        )
        draft = self.api("put", f"purchases/{draft['id']}", payload, user="buyer")[
            "item"
        ]
        self.submitted(draft)
        rejected = confirm_historical_bom(self, run, [{
            'runLineId': run['lines'][0]['id'], 'action': 'purchase', 'quantity': '8',
        }], status=409)
        self.assertEqual(rejected['code'], 'EXECUTION_LOCKED')
        self.assertEqual(PurchaseOrder.objects.get().lines.get().quantity, 10)
        from ..bom.models import MaterialDisposition

        self.assertEqual(MaterialDisposition.objects.get().quantity, 10)

    def test_production_draft_has_no_workshop_and_external_progress_only(self):
        self.confirm(self.bom_run(self.received_task()), "production")
        draft = ProductionOrder.objects.get()
        self.assertIsNone(draft.workshop_id)
        result = self.api("get", f"production-tasks/{draft.pk}", user="production")[
            "item"
        ]
        self.assertEqual(result["status"], "draft")
        self.api(
            "post", f"production-tasks/{draft.pk}", {}, user="production", status=405
        )

    def test_inventory_qualified_stock_does_not_subtract_pending_twice(self):
        task = self.received_task()
        self.default_warehouse.set_stock(self.item, '10')
        self.default_warehouse.pending[str(self.item.pk), '1'] = '8'
        run = self.bom_run(task)
        snapshot = WarehouseInventoryFact.objects.get(item=self.item)
        self.assertEqual(Decimal(run["lines"][0]["availableOwnQuantity"]), 10)
        self.confirm(run, "reserve", sourceSnapshotId=str(snapshot.pk))
        snapshot.refresh_from_db()
        self.assertEqual(snapshot.qualified_on_hand, 10)
        self.assertEqual(InventoryReservation.objects.get().status, "planned")

    def test_multi_task_allocations_cannot_exceed_order_or_task(self):
        first = self.received_task()
        second = self.received_task()
        order = self.purchase()
        payload = {
            "expectedVersion": order["version"],
            "items": [
                {
                    "orderLineId": order["lines"][0]["id"],
                    "taskId": first["id"],
                    "taskProductId": first["products"][0]["id"],
                    "quantity": "6",
                },
                {
                    "orderLineId": order["lines"][0]["id"],
                    "taskId": second["id"],
                    "taskProductId": second["products"][0]["id"],
                    "quantity": "5",
                },
            ],
        }
        self.api(
            "post",
            f"purchases/{order['id']}/allocations",
            payload,
            user="buyer",
            status=400,
        )
        self.assertFalse(PurchaseOrder.objects.get().allocations.exists())
        payload["items"][1]["quantity"] = "4"
        result = self.api(
            "post", f"purchases/{order['id']}/allocations", payload, user="buyer"
        )["item"]
        self.assertEqual(len(result["allocations"]), 2)
        other = self.purchase()
        payload = {
            "expectedVersion": other["version"],
            "items": [
                {
                    "orderLineId": other["lines"][0]["id"],
                    "taskId": first["id"],
                    "taskProductId": first["products"][0]["id"],
                    "quantity": "5",
                }
            ],
        }
        self.api(
            "post",
            f"purchases/{other['id']}/allocations",
            payload,
            user="buyer",
            status=400,
        )

    def test_stock_confirmation_is_idempotent_and_params_versioned(self):
        policy = self.api(
            "post",
            "inventory/policies",
            {
                "ledgerId": str(self.ledger.pk),
                "itemId": str(self.item.pk),
                "safetyQuantity": "5",
                "targetQuantity": "20",
                "replenishmentDays": 7,
                "dailyConsumption": "1",
            },
            user="buyer",
            status=201,
        )["item"]
        payload = {
            "expectedVersion": policy["version"],
            "quantity": "20",
            "requestedDueDate": self.due,
            "note": "补充安全库存",
        }
        first = self.api(
            "post",
            f"inventory/policies/{policy['id']}/confirm-stock",
            payload,
            user="buyer",
        )["item"]
        second = self.api(
            "post",
            f"inventory/policies/{policy['id']}/confirm-stock",
            payload,
            user="buyer",
        )["item"]
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(DemandDocument.objects.filter(kind="stock").count(), 1)

    def test_switching_handling_retires_old_draft_and_reuses_it_when_switched_back(
        self,
    ):
        run = self.confirm(self.bom_run(self.received_task()))
        old_id = run["purchaseDrafts"][0]["id"]
        run = self.confirm(run, "production")
        self.assertEqual(PurchaseOrder.objects.get(pk=old_id).status, "cancelled")
        self.assertEqual(len(run["purchaseDrafts"]), 0)
        self.assertEqual(len(run["productionDrafts"]), 1)
        run = self.confirm(run, "purchase")
        self.assertEqual(run["purchaseDrafts"][0]["id"], old_id)
        self.assertEqual(len(run["productionDrafts"]), 0)

    def test_cross_ledger_transfer_reserves_source_without_deducting_physical_stock(self):
        task = self.received_task()
        self.default_warehouse.warehouses = ['1', '2']
        self.default_warehouse.set_stock(self.item, '10', warehouse='2')
        original = self.default_warehouse.page
        def page(resource, ledger_id, *args, **kwargs):
            response = original(resource, self.ledger.pk if resource == 'bindings' else ledger_id, *args, **kwargs)
            if resource == 'bindings' and str(ledger_id) == str(self.other.pk):
                for row in response['items']:
                    row['payload'].update(ledgerId=str(self.other.pk), companyId='18')
                    if row['payload']['type'] == 'connection':
                        row['payload']['warehouseIds'] = ['2']
            return response
        with patch('procurement_management_api.warehouse_sync.client.WarehouseClient.page', side_effect=page):
            run = self.bom_run(task)
            snapshot = WarehouseInventoryFact.objects.get(item=self.item, warehouse_external_id='2')
            run = self.confirm(run, "transfer", sourceSnapshotId=str(snapshot.pk), sourceLedgerId=str(self.other.pk),
                toWarehouseId='1', toLocationId='destination-location')
        from ..inventory.models import InventoryTransferRequest

        plan = InventoryTransferRequest.objects.get()
        self.assertEqual(plan.ledger_id, self.other.pk)
        self.assertEqual(plan.target_ledger_id, self.ledger.pk)
        self.assertEqual(plan.status, "planned")
        snapshot.refresh_from_db()
        self.assertEqual(snapshot.qualified_on_hand, 10)

    def test_production_and_finished_warehouse_facts_are_the_only_qualified_and_delivery_writers(
        self,
    ):
        from ..shared.imports import import_snapshots

        task = self.received_task()
        self.confirm(self.bom_run(task), "production")
        order = ProductionOrder.objects.get()
        line = order.lines.get()
        payload = {
            "id": str(order.pk),
            "status": "completed",
            "workshopId": "shop-1",
            "asOf": timezone.now().isoformat(),
            "lines": [{"lineId": str(line.pk), "completedQuantity": "10"}],
        }
        import_snapshots(
            self.ctx(),
            [
                {
                    "kind": "production",
                    "key": str(order.pk),
                    "revision": 1,
                    "payload": payload,
                }
            ],
            apply=True,
        )
        line.refresh_from_db()
        self.assertEqual(line.qualified_quantity, 0)
        payload = {
            "ledgerId": str(self.ledger.pk),
            "kind": "production_receipt",
            "productionLineId": str(line.pk),
            "sourceApp": "warehouse",
            "externalId": "inbound-1",
            "receivedQuantity": "10",
            "inspectedQuantity": "10",
            "qualifiedQuantity": "10",
            "abnormalQuantity": "0",
            "status": "completed",
            "asOf": timezone.now().isoformat(),
        }
        import_snapshots(
            self.ctx(),
            [
                {
                    "kind": "warehouse",
                    "key": "production:" + str(line.pk),
                    "revision": 1,
                    "payload": payload,
                }
            ],
            apply=True,
        )
        line.refresh_from_db()
        self.assertEqual(line.qualified_quantity, 10)
        self.assertEqual(self.api("get", "tasks", user="finance")["total"], 1)
        payload = {
            "ledgerId": str(self.ledger.pk),
            "kind": "finished_issue",
            "taskId": task["id"],
            "sourceApp": "warehouse",
            "externalId": "outbound-1",
            "receivedQuantity": "10",
            "inspectedQuantity": "10",
            "qualifiedQuantity": "10",
            "abnormalQuantity": "0",
            "status": "completed",
            "asOf": timezone.now().isoformat(),
        }
        import_snapshots(
            self.ctx(),
            [
                {
                    "kind": "warehouse",
                    "key": "task:" + task["id"],
                    "revision": 1,
                    "payload": payload,
                }
            ],
            apply=True,
        )
        self.assertEqual(self.api("get", "tasks", user="finance")["total"], 1)

    def test_preview_automatically_binds_existing_item_and_source_failure_blocks_confirm(self):
        from ..material_sync.models import MaterialSyncBinding
        from ..bom.product_archive_client import ProductArchiveClientError
        task = self.received_task()
        data = {"taskProductId": task["products"][0]["id"], "expectedVersion": task["version"]}
        preview = self.api("post", "bom-runs/preview", data, user="buyer")["item"]
        self.assertTrue(preview["canConfirm"])
        self.assertEqual(preview["materialSync"]["status"], "ready")
        self.assertEqual(MaterialSyncBinding.objects.get(pk=101).item_id, self.item.pk)
        self.material_mock.side_effect = ProductArchiveClientError("来源暂时不可用")
        preview = self.api("post", "bom-runs/preview", data, user="buyer")["item"]
        self.assertFalse(preview["canConfirm"])
        self.assertEqual(preview["materialSync"]["status"], "unavailable")
        self.api("post", "bom-runs", data, user="buyer", status=409)

    def test_unauthorized_preview_does_not_trigger_material_sync(self):
        task = self.received_task()
        self.api("post", "bom-runs/preview", {"taskProductId": task["products"][0]["id"], "expectedVersion": task["version"]}, user="outsider", status=404)
        self.material_mock.assert_not_called()

    def test_product_identity_change_during_source_read_blocks_run_creation(self):
        from ..catalogs.models import Item
        task = self.received_task()

        def changed_product(rows):
            Item.objects.filter(pk=self.item.pk).update(code="CHANGED-PRODUCT")
            return {"status": "ready"}

        with patch("procurement_management_api.bom.calculation_services.ensure_materials", side_effect=changed_product):
            failure = self.api("post", "bom-runs", {"taskProductId": task["products"][0]["id"], "expectedVersion": task["version"]}, user="buyer", status=409)
        self.assertEqual(failure["code"], "BOM_PRODUCT_IDENTITY_CHANGED")
        self.assertEqual(self.api("get", "bom-runs", user="buyer")["total"], 0)

    def test_source_update_preserves_existing_run_snapshot_and_accepts_long_specs(self):
        task = self.received_task()
        run = self.bom_run(task)
        self.source_material.update(updatedAt=timezone.now().isoformat(), materialName="更新后的主档", materialSpec="规" * 500)
        self.archive_response.payload["items"][0]["bom"]["treeRows"][0].update(materialName="更新后的主档", materialSpec="规" * 500)
        next_run = self.bom_run(task)
        self.assertEqual(len(next_run["lines"][0]["model"]), 500)
        from ..bom.models import BomRunLine
        self.assertEqual(BomRunLine.objects.get(pk=run["lines"][0]["id"]).item_name, run["lines"][0]["itemName"])
        self.assertNotEqual(next_run["sourceSignature"], run["sourceSignature"])

    def test_flow_parts_and_production_share_product_shortage_and_persist_prices(self):
        import uuid
        from ..catalogs.models import Item
        from ..bom.models import BomRun
        own = Item.objects.create(series=self.item.series, code="FLOW-OWN", name="自制测试产品", unit="件", kind="finished", default_supply="make", created_by_user_id="manager")
        made_part = Item.objects.create(series=self.item.series, code="FLOW-MAKE", name="自制测试部件", unit="件", kind="material", default_supply="make", created_by_user_id="manager")
        self.archive_response.payload["items"][0]["product"].update(kingdeeCode=own.code, name=own.name)
        self.archive_response.payload["items"][0]["bom"]["nodeCount"] = 2
        self.archive_response.payload["items"][0]["bom"]["treeRows"].append({
            "id": 9002, "materialId": 102, "materialCode": made_part.code,
            "materialName": made_part.name, "materialSpec": "", "unit": "件",
            "materialCategory": "原材料", "supplyType": "自制", "quantity": "1",
            "extendedQuantity": "1", "children": [],
        })
        self.material_mock.side_effect = lambda params: ProductArchiveSnapshot({
            "ok": True, "items": [dict(self.source_material), {
                "id": 102, "updatedAt": timezone.now().isoformat(), "materialCode": made_part.code,
                "materialName": made_part.name, "materialSpec": "", "unit": "件",
                "materialCategory": "原材料", "supplyType": "自制", "deleted": False,
            }], "nextCursor": None, "syncUntil": timezone.now().isoformat(),
        }, "fresh")
        demand = self.demand(lines=[{"itemId": str(own.pk), "itemName": own.name, "unit": "件", "quantity": "10", "supply": "make"}])
        task = self.task(demand["taskIds"][0])
        task = self.api("post", f"tasks/{task['id']}/review", {
            "expectedVersion": task["version"], "sourceSignature": task["sourceSignature"],
            "decision": "approve", "ownerUserId": "buyer",
            "assignments": [{"productId": p["id"], "purchaserUserId": "buyer"} for p in task["products"]],
        })["item"]
        task = self.api("post", f"tasks/{task['id']}/receive", {
            "expectedVersion": task["version"], "sourceSignature": task["sourceSignature"],
            "confirmedDeliveryDate": self.due,
        }, user="buyer")["item"]
        from .parts_warehouse import PartsWarehouse
        remote = PartsWarehouse(self.ledger, lambda: [self.item, made_part])
        warehouse_patch = patch('procurement_management_api.warehouse_sync.client.WarehouseClient.page', side_effect=remote.page)
        warehouse_patch.start()
        self.addCleanup(warehouse_patch.stop)
        run = self.api('post', 'bom-runs', {'taskProductId': task['products'][0]['id'],
            'expectedVersion': task['version'], 'liveInventory': True}, user='buyer', status=201)['item']
        def command(current, action, items):
            return self.api("post", f"tasks/{task['id']}/flow/preparation", {
                "expectedVersion": current["version"], "operationId": str(uuid.uuid4()), "productId": task["products"][0]["id"],
                "action": action, "prePurchase": True, "quantity": "10", "handlerUserId": "buyer", "registeredDate": self.due,
                "runId": run["id"], "runVersion": BomRun.objects.get(pk=run["id"]).row_version, "items": items,
                "inventorySignature": run["inventory"]["signature"],
            }, user="buyer")["item"]
        first = command(task,"parts",[{"runLineId":run["lines"][0]["id"],"action":"purchase","quantity":"10","supplierProfileId":str(self.profile.pk),"unitPrice":"7.5","requiredDate":self.due}])
        from ..purchases.prepurchase_models import PrePurchase
        registered = PrePurchase.objects.get(pk=first['executionRefs'][0]['id'])
        self.assertEqual(registered.task_quantity, Decimal('10'))
        self.assertFalse(PurchaseOrder.objects.exists())
        # The same product can have purchased and manufactured materials. They
        # cover the same ten products rather than consuming twenty products.
        from ..tasks.models import TaskPreparationRegistration
        current = self.task(task["id"])
        second = command(current,"production",[{"runLineId":run["lines"][1]["id"],"action":"production","quantity":"10"}])
        self.assertEqual(TaskPreparationRegistration.objects.count(),2)
        self.assertEqual(second["action"],"production")
        self.assertTrue(any(ref["type"] == "production" for ref in second["executionRefs"]))
        flow = self.api("get",f"tasks/{task['id']}/execution-detail")["item"]["taskFlow"]
        self.assertEqual(flow["products"][0]["preparationPercent"],0)
