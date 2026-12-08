"""Internal auxiliary orders reuse contracts and warehouse facts without a BOM."""
from copy import deepcopy
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.db import transaction
from django.utils import timezone

from .base import ProcurementTests
from ..catalogs.models import Item
from ..demands.models import DemandDocument, DemandSubmission
from ..tasks.models import ProcurementTask, IntakeReview, TaskPreparationRegistration
from ..tasks.queries import source_state, task_signature
from ..tasks.flow_timing import sync_task
from ..settings.models import ProcurementNodePlan
from ..purchases.models import PurchaseOrder, PurchaseAllocation
from ..warehouse.models import WarehouseFeedback


class DirectPurchaseTests(ProcurementTests):
    def auxiliary_payload(self, **changes):
        result = self.demand_payload(executionMode="direct_purchase", submissionId=str(uuid4()), lines=[{
            "itemName": "包装胶带", "unit": "卷", "quantity": "10", "requestedDueDate": self.due,
            "model": "48mm", "brand": "测试品牌", "unitPrice": "2.5", "note": "辅料验收",
        }])
        result.update(changes)
        return result

    def create_auxiliary(self, payload=None):
        return self.api("post", "demands", payload or self.auxiliary_payload(), status=201)["item"]

    def approve(self, document, purchasers=None):
        task = self.task(document["taskIds"][0])
        return self.api("post", f"tasks/{task['id']}/review", {
            "expectedVersion": task["version"], "sourceSignature": task["sourceSignature"],
            "decision": "approve", "ownerUserId": "buyer", "assignments": [
                {"productId": row["id"], "purchaserUserId": (purchasers or ["buyer"] * len(task["products"]))[index]}
                for index, row in enumerate(task["products"])],
        })["item"]

    def receive(self, task, user="buyer", product_ids=None):
        return self.api("post", f"tasks/{task['id']}/receive", {
            "expectedVersion": task["version"], "sourceSignature": task["sourceSignature"],
            **({"productIds": product_ids} if product_ids is not None else {}),
        }, user=user)["item"]

    def auxiliary_task(self):
        return self.receive(self.approve(self.create_auxiliary()))

    def purchase_command(self, task, quantity="10", **extra):
        return {"operationId": str(uuid4()), "expectedVersion": task["version"],
                "supplierProfileId": str(self.profile.pk), "approverUserId": "manager",
                "requiredDate": self.due, "items": [{"productId": task["products"][0]["id"],
                    "quantity": quantity, "unitPrice": "2.5"}], **extra}

    def flow(self, task, action, data, user="buyer", status=200):
        return self.api("post", f"tasks/{task['id']}/flow/{action}", data, user=user, status=status)

    def detail(self, task):
        return self.api("get", f"tasks/{task['id']}/execution-detail")["item"]

    def draft(self, task):
        result = self.flow(task, "direct-purchase", self.purchase_command(task))["item"]
        return self.api("get", f"purchases/{result['purchaseId']}")["item"]

    def order(self, task):
        order = self.draft(task)
        # Use the same contract editor/API as a regular purchase.
        order = self.api("put", f"purchases/{order['id']}", self.purchase_payload(
            expectedVersion=order["version"], purpose="task", lines=[{
                "id": order["lines"][0]["id"], "itemId": order["lines"][0]["itemId"], "itemName": "包装胶带", "unit": "卷",
                "quantity": "10", "unitPrice": "2.5",
            }]), user="buyer")["item"]
        order = self.submitted(order)
        order = self.api("post", f"purchases/{order['id']}/review", {
            "expectedVersion": order["version"], "contractId": order["generatedContractId"], "decision": "approve",
        })["item"]
        return self.api("post", f"purchases/{order['id']}/order", {
            "expectedVersion": order["version"], "contractId": order["generatedContractId"],
        }, user="buyer")["item"]

    def receipt(self, order, received, posted, *, returned="0", revision=1, inspected=None):
        return WarehouseFeedback.objects.create(ledger=self.ledger, order_line_id=order["lines"][0]["id"],
            kind="purchase_receipt", source_app="warehouse-management", external_id="auxiliary-receipt",
            source_revision=revision, received_quantity=received, inspected_quantity=received if inspected is None else inspected,
            qualified_quantity=posted, status="completed", as_of=timezone.now(),
            source_snapshot={"postedQuantity": str(Decimal(posted) + Decimal(returned)), "returnedPostedQuantity": returned},
            created_by_user_id="test")

    def publish(self, order):
        self.api("post", "purchases/warehouse-dispatches", {"key": str(uuid4()), "items": [{
            "orderId": order["id"], "expectedVersion": order["version"],
            "contractId": order["orderedContractId"], "lineIds": [order["lines"][0]["id"]],
        }]}, user="buyer")
        from ..warehouse.feedback import receive_feedback
        receive_feedback({"kind": "ack", "key": order["id"], "revision": 1,
            "payload": {"orderId": order["id"], "ledgerId": str(self.ledger.pk), "companyId": "1", "status": "ready"}})

    def warehouse_receipt(self, order, posted, *, returned="0", revision=1):
        from ..warehouse.feedback import receive_feedback
        line_id = order["lines"][0]["id"]
        message = {"kind": "receipt", "key": line_id, "revision": revision, "payload": {
            "orderId": order["id"], "ledgerId": str(self.ledger.pk), "companyId": "1", "orderLineId": line_id,
            "asOf": timezone.now().isoformat(), "registeredQuantity": "10", "receivedQuantity": "10",
            "inspectedQuantity": "10", "acceptedQuantity": "10", "rejectedQuantity": "0",
            "postedQuantity": posted, "returnedPostedQuantity": returned, "returnedUnpostedQuantity": "0",
        }}
        receive_feedback(message)
        self.assertEqual(receive_feedback(message)["result"], "replayed")

    def test_direct_purchase_preserves_six_place_unit_price(self):
        task = self.auxiliary_task()
        body = self.purchase_command(task)
        line = body['items'][0]
        line['unitPrice'] = '2.5000001'
        self.flow(task, 'direct-purchase', body, status=400)
        self.assertFalse(PurchaseOrder.objects.exists())
        line['unitPrice'] = '2.50000100'
        saved = self.flow(task, 'direct-purchase', body)['item']
        self.assertEqual(PurchaseOrder.objects.get(pk=saved['purchaseId']).lines.get().unit_price,
                         Decimal('2.500001'))
        line['unitPrice'] = '2.500001'
        self.assertEqual(self.flow(task, 'direct-purchase', body)['item'], saved)
        line['unitPrice'] = '2.500002'
        self.assertEqual(self.flow(task, 'direct-purchase', body, status=409)['code'], 'IDEMPOTENCY_CONFLICT')
        self.assertEqual(PurchaseOrder.objects.count(), 1)

    def issue(self, task):
        product = task['products'][0]
        WarehouseFeedback.objects.create(ledger=self.ledger, task_product_id=product['id'],
            kind='finished_issue', source_app='warehouse-management', external_id=str(uuid4()),
            source_revision=1, received_quantity=product['quantity'], inspected_quantity=product['quantity'],
            qualified_quantity=product['quantity'], status='completed', as_of=timezone.now(), created_by_user_id='test')

    def test_catalog_manual_mixture_returns_reusable_local_identity_and_does_not_merge_names(self):
        body = self.auxiliary_payload()
        body["lines"].insert(0, {"itemId": str(self.item.pk), "itemName": "不能修改档案名称", "unit": "伪造单位",
            "quantity": "2", "requestedDueDate": self.due})
        body["lines"].append(deepcopy(body["lines"][1]))
        document = self.create_auxiliary(body)
        self.assertEqual(document["executionMode"], "direct_purchase")
        self.assertEqual(document["lines"][0]["itemName"], self.item.name)
        self.assertEqual(document["lines"][0]["unit"], self.item.unit)
        manual = document["lines"][1:]
        self.assertNotEqual(manual[0]["itemId"], manual[1]["itemId"])
        item = Item.objects.get(pk=manual[0]["itemId"])
        self.assertTrue(item.code.startswith("FL"))
        self.assertEqual((item.origin, item.kind, item.default_supply), ("procurement_manual", "material", "buy"))
        self.assertEqual(item.model, "48mm")
        task = self.task(document["taskIds"][0])
        self.assertEqual(task["executionMode"], "direct_purchase")
        self.assertTrue(all(row["supply"] == "buy" for row in task["products"]))
        again = self.auxiliary_payload()
        again["lines"][0]["itemId"] = manual[0]["itemId"]
        self.create_auxiliary(again)
        self.assertEqual(Item.objects.filter(origin="procurement_manual").count(), 2)
        search = self.api("get", f"catalogs/items?q={item.code}")["items"]
        self.assertIn(str(item.pk), [row["id"] for row in search])

    def test_submission_retry_is_idempotent_and_rejects_changed_content(self):
        body = self.auxiliary_payload()
        first = self.create_auxiliary(body)
        second = self.create_auxiliary(body)
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(DemandSubmission.objects.count(), 1)
        self.assertEqual(ProcurementTask.objects.count(), 1)
        self.assertEqual(IntakeReview.objects.count(), 1)
        self.assertEqual(Item.objects.filter(origin="procurement_manual").count(), 1)
        body["title"] = "另一个需求"
        result = self.api("post", "demands", body, status=409)
        self.assertEqual(result["code"], "IDEMPOTENCY_CONFLICT")

    def test_autocreate_transaction_rolls_back_items_sources_task_and_review(self):
        with patch("procurement_management_api.demands.services.pending_round", side_effect=RuntimeError("failed review")):
            from ..demands.serializers import DemandInput
            from ..demands.services import save_demand
            serializer = DemandInput(data=self.auxiliary_payload())
            serializer.is_valid(raise_exception=True)
            with self.assertRaises(RuntimeError):
                save_demand(self.ctx(), serializer.validated_data)
        self.assertFalse(DemandDocument.objects.exists())
        self.assertFalse(ProcurementTask.objects.exists())
        self.assertFalse(IntakeReview.objects.exists())
        self.assertFalse(DemandSubmission.objects.exists())
        self.assertFalse(Item.objects.filter(origin="procurement_manual").exists())

    def test_validation_modes_dates_permissions_and_disabled_catalog(self):
        for change in [{"executionMode": "unknown"}, {"kind": "stock", "note": "备库"}, {"kind": "purchase"}]:
            self.api("post", "demands", self.auxiliary_payload(**change), status=400)
        body = self.auxiliary_payload(); del body["submissionId"]
        self.api("post", "demands", body, status=400)
        body = self.auxiliary_payload(); del body["lines"][0]["requestedDueDate"]
        self.api("post", "demands", body, status=400)
        self.api("post", "demands", self.auxiliary_payload(), user="outsider", status=403)
        self.item.enabled = False; self.item.save()
        body = self.auxiliary_payload(); body["lines"][0]["itemId"] = str(self.item.pk)
        self.api("post", "demands", body, status=400)
        self.assertFalse(Item.objects.filter(origin="procurement_manual").exists())

    def test_correction_reapproval_mode_change_and_received_mode_immutable(self):
        document = self.create_auxiliary()
        task = self.approve(document)
        self.api("post", f"tasks/{task['id']}/source-change", {"expectedVersion": task["version"],
            "sourceSignature": task["sourceSignature"], "note": "更正辅料"}, user="buyer")
        body = self.auxiliary_payload()
        body.update(expectedVersion=document["version"], correctionNote="更正数量", lines=[{
            "itemId": document["lines"][0]["itemId"], "itemName": "不得改档案", "unit": "卷",
            "quantity": "5", "requestedDueDate": self.due,
        }])
        updated = self.api("put", f"demands/{document['id']}", body)["item"]
        self.assertEqual(updated["lines"][0]["itemName"], "包装胶带")
        self.assertEqual(IntakeReview.objects.filter(task_id=task["id"], status="pending").count(), 1)
        self.assertEqual(IntakeReview.objects.filter(task_id=task["id"], status="invalidated").count(), 1)
        task = self.receive(self.approve(updated))
        body.update(expectedVersion=updated["version"], executionMode="product_flow")
        self.api("put", f"demands/{document['id']}", body, status=400)
        self.assertEqual(self.task(task["id"])["executionMode"], "direct_purchase")

    def test_direct_creation_checks_receipt_assignment_quota_version_and_retry(self):
        task = self.approve(self.create_auxiliary())
        self.flow(task, "direct-purchase", self.purchase_command(task), status=409)
        task = self.receive(task)
        self.flow(task, "direct-purchase", self.purchase_command(task), user="outsider", status=404)
        body = self.purchase_command(task, "6")
        one = self.flow(task, "direct-purchase", body)["item"]
        self.assertEqual(one, self.flow(task, "direct-purchase", body)["item"])
        self.assertEqual(PurchaseOrder.objects.count(), 1)
        task = self.task(task["id"])
        self.flow(task, "direct-purchase", self.purchase_command(task, "5"), status=409)
        self.assertEqual(PurchaseOrder.objects.count(), 1)
        self.assertEqual(PurchaseAllocation.objects.get().quantity, Decimal("6"))
        self.flow(task, "direct-purchase", self.purchase_command(task, "4"))
        self.assertEqual(PurchaseOrder.objects.count(), 2)
        stale = self.purchase_command(task, "1")
        self.flow(task, "direct-purchase", stale, status=409)
        product_task = self.received_task()
        self.flow(product_task, "direct-purchase", self.purchase_command(product_task), status=409)

    def test_partial_receipt_and_multiple_buyers_require_separate_contracts(self):
        body = self.auxiliary_payload(); body["lines"].append({**body["lines"][0], "itemName": "螺丝"})
        task = self.approve(self.create_auxiliary(body), ["buyer", "buyer2"])
        task = self.receive(task, product_ids=[task["products"][0]["id"]])
        self.assertEqual(task["status"], "partially_received")
        command = self.purchase_command(task)
        command["items"].append({"productId": task["products"][1]["id"], "quantity": "10", "unitPrice": "1"})
        self.flow(task, "direct-purchase", command, user="manager", status=409)
        task = self.receive(task, "buyer2")
        command["expectedVersion"] = task["version"]
        self.flow(task, "direct-purchase", command, user="manager", status=400)
        self.assertFalse(PurchaseOrder.objects.exists())

    def test_direct_purchase_failure_rolls_back_draft_and_allocations(self):
        task = self.auxiliary_task()
        with patch("procurement_management_api.tasks.direct_purchase.allocate", side_effect=RuntimeError("allocation failed")):
            from ..tasks.flow_inputs import DirectPurchaseInput
            from ..tasks.flow_services import execute
            serializer = DirectPurchaseInput(data=self.purchase_command(task)); serializer.is_valid(raise_exception=True)
            with self.assertRaises(RuntimeError):
                execute(self.ctx("buyer"), task["id"], "direct-purchase", serializer.validated_data)
        self.assertFalse(PurchaseOrder.objects.exists())
        self.assertFalse(PurchaseAllocation.objects.exists())
        self.assertEqual(self.task(task["id"])["version"], task["version"])

    def test_actual_receiving_returns_do_not_replace_outbound(self):
        task = self.auxiliary_task()
        order = self.order(task)
        flow = self.detail(task)["taskFlow"]
        self.assertEqual([node["id"] for node in flow["nodes"]], ["intake_approval", "pending", "purchase", "assembly", "quality", "warehouse", "shipping", "expense", "invoice", "payment", "archive"])
        self.assertEqual(flow["products"][0]["postedQuantity"], "0")
        self.assertTrue(any(row["nodeId"] == "quality" for row in flow["activity"]))
        self.assertEqual(next(node for node in flow["nodes"] if node["id"] == "quality")["percent"], 0)
        first = self.receipt(order, "10", "4")
        sync_task(self.ctx(), ProcurementTask.objects.get(pk=task["id"]))
        flow = self.detail(task)["taskFlow"]
        self.assertEqual(next(node for node in flow["nodes"] if node["id"] == "warehouse")["percent"], 40)
        current = self.task(task["id"])
        self.flow(task, "expense-confirmation", {"operationId": str(uuid4()), "expectedVersion": current["version"], "confirmed": True}, status=409)
        first.is_current = False; first.save()
        self.receipt(order, "10", "8", returned="2", revision=2)
        sync_task(self.ctx(), ProcurementTask.objects.get(pk=task["id"]))
        flow = self.detail(task)["taskFlow"]
        self.assertEqual(next(node for node in flow["nodes"] if node["id"] == "warehouse")["percent"], 80)
        self.assertFalse(flow["closeout"]["operationalComplete"])
        self.assertFalse(flow["closeout"]["canConfirmNoExternal"])
        checks = next(node for node in self.detail(task)["nodes"] if node["id"] == "archive")["archiveChecks"]
        self.assertFalse(next(row for row in checks if row["label"] == "产品出库")["done"])
        self.assertTrue(next(row for row in checks if row["label"] == "仓库入库与退货")["done"])
        self.assertFalse(TaskPreparationRegistration.objects.exists())
        self.assertFalse(ProcurementNodePlan.objects.filter(object_id=task["id"], node_key__in=["purchase", "assembly", "direct_purchase"]).exists())
        self.assertEqual(ProcurementNodePlan.objects.filter(object_id=task["id"], node_key__in=["quality", "shipping"]).count(), 2)
        from ..bom.models import BomRun
        from ..production.models import ProductionOrder
        from ..assembly.models import AssemblySheet
        self.assertFalse(BomRun.objects.exists()); self.assertFalse(ProductionOrder.objects.exists()); self.assertFalse(AssemblySheet.objects.exists())

    def test_auxiliary_actions_reject_bom_and_product_execution(self):
        task = self.auxiliary_task()
        self.flow(task, "technical", {"operationId": str(uuid4()), "expectedVersion": task["version"],
            "productId": task["products"][0]["id"], "field": "bom", "value": True}, status=409)
        self.api("post", "bom-runs/preview", {"taskProductId": task["products"][0]["id"], "expectedVersion": task["version"]}, user="buyer", status=409)
        self.flow(task, "no-external-purchase", {"operationId": str(uuid4()), "expectedVersion": task["version"], "confirmed": True}, status=409)

    def test_real_callback_net_posting_does_not_double_count_returns(self):
        task = self.auxiliary_task(); order = self.order(task); self.publish(order)
        self.warehouse_receipt(order, "5", returned="2")
        flow = self.detail(task)["taskFlow"]
        self.assertEqual(Decimal(flow["products"][0]["postedQuantity"]), Decimal("3"))
        self.assertEqual(next(row for row in flow["nodes"] if row["id"] == "warehouse")["percent"], 30)
        self.warehouse_receipt(order, "10", returned="2", revision=2)
        flow = self.detail(task)["taskFlow"]
        self.assertEqual(Decimal(flow["products"][0]["postedQuantity"]), Decimal("8"))
        self.assertEqual(next(row for row in flow["nodes"] if row["id"] == "warehouse")["percent"], 80)
        from ..settlement.services import qualified_amount
        self.assertEqual(qualified_amount(PurchaseOrder.objects.get(pk=order["id"])), Decimal("20.00"))
        from ..warehouse.feedback import receive_feedback
        receive_feedback({"kind": "return", "key": "auxiliary-return", "revision": 1, "payload": {
            "orderId": order["id"], "ledgerId": str(self.ledger.pk), "companyId": "1", "orderLineId": order["lines"][0]["id"],
            "returnLineId": "auxiliary-return", "returnType": "入库后退货", "status": "已下推", "quantity": "2",
        }})
        from ..purchases.models import ReturnRequest
        self.assertEqual(ReturnRequest.objects.get(order_id=order["id"]).quantity, Decimal("2"))
        checks = next(row for row in self.detail(task)["nodes"] if row["id"] == "archive")["archiveChecks"]
        self.assertFalse(next(row for row in checks if row["label"] == "退款与红字凭据")["done"])

    def test_full_auxiliary_lifecycle_publishes_receives_settles_and_archives(self):
        from ..attachments.models import Attachment, AttachmentLink
        from ..tasks.models import TaskArchive
        task = self.auxiliary_task(); order = self.order(task); self.publish(order)
        self.api("get", f"tasks/{task['id']}/execution-detail", user="finance")
        self.warehouse_receipt(order, "0")
        self.assertEqual(next(row for row in self.detail(task)["taskFlow"]["nodes"] if row["id"] == "warehouse")["percent"], 0)
        self.warehouse_receipt(order, "4", revision=2)
        self.assertFalse(self.detail(task)["taskFlow"]["closeout"]["operationalComplete"])
        self.warehouse_receipt(order, "10", revision=3)
        self.assertFalse(self.detail(task)['taskFlow']['closeout']['operationalComplete'])
        self.issue(task)
        self.api("get", f"tasks/{task['id']}/execution-detail", user="finance")
        task = self.task(task["id"])
        self.flow(task, "expense-confirmation", {"operationId": str(uuid4()), "expectedVersion": task["version"], "confirmed": True}, user="finance")
        invoice = self.api("post", "settlement/invoices", {"operationId": str(uuid4()), "ledgerId": str(self.ledger.pk),
            "invoiceNumber": "AUX-INVOICE", "issuerName": self.profile.supplier.name, "invoiceType": "增值税专用发票",
            "invoiceDate": timezone.localdate().isoformat(), "purpose": "goods", "totalAmount": "25.00",
            "allocations": [{"purchaseOrderId": order["id"], "amount": "25.00"}],
        }, user="buyer", status=201)["item"]
        original = Attachment.objects.create(ledger=self.ledger, storage_key="isolated/auxiliary-invoice.pdf",
            filename="辅料发票.pdf", size=1, sha256="a" * 64, created_by_user_id="buyer")
        AttachmentLink.objects.create(ledger=self.ledger, attachment=original, object_type="invoice",
            object_id=invoice["id"], created_by_user_id="buyer")
        self.api("post", f"settlement/invoices/{invoice['id']}/review", {"operationId": str(uuid4()),
            "expectedVersion": invoice["version"], "result": "verified"}, user="finance")
        from ..settlement.models import InvoiceAllocation
        allocation = InvoiceAllocation.objects.get(invoice_id=invoice["id"])
        request = self.api("post", "settlement/requests", {"operationId": str(uuid4()), "ledgerId": str(self.ledger.pk),
            "kind": "goods", "scenario": "payable", "purchaseOrderId": order["id"], "supplierName": self.profile.supplier.name,
            "payeeName": self.profile.supplier.name, "bankAccount": "62220000", "amount": "25.00",
            "expectedPaymentDate": timezone.localdate().isoformat(), "paymentMethod": "银行转账", "note": "辅料闭环",
            "lines": [{"purchaseOrderId": order["id"], "amount": "25.00"}],
            "invoiceUsages": [{"invoiceAllocationId": str(allocation.pk), "requestLineNo": 1, "amount": "25.00"}],
        }, user="buyer", status=201)["item"]
        self.api("post", f"settlement/requests/{request['id']}/transition", {"operationId": str(uuid4()), "action": "accept"}, user="finance")
        self.api("post", f"settlement/requests/{request['id']}/transactions", {"operationId": str(uuid4()), "amount": "25.00",
            "paymentDate": timezone.localdate().isoformat(), "paymentMethod": "银行转账", "bankVoucher": "AUX-PAID"}, user="finance", status=201)
        checks = next(node for node in self.detail(task)["nodes"] if node["id"] == "archive")["archiveChecks"]
        self.assertTrue(all(row["done"] for row in checks), checks)
        task = self.task(task["id"])
        body = {"operationId": str(uuid4()), "expectedVersion": task["version"], "status": "completed", "conclusion": "辅料到货及财务已核对"}
        self.api("post", f"tasks/{task['id']}/archive", body, user="buyer")
        self.api("post", f"tasks/{task['id']}/archive", body, user="buyer")
        self.assertEqual(TaskArchive.objects.filter(task_id=task["id"], status="completed").count(), 1)
        self.assertEqual(self.task(task["id"])["status"], "completed")

    def test_workbench_classifies_auxiliary_with_standard_inspection_and_outbound(self):
        task = self.auxiliary_task()
        def listing(tab="all"):
            return self.api("post", "workbench/query", {"ledgerId": str(self.ledger.pk), "mode": "workflow", "workflowTab": tab})
        result = listing("quality")
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["items"][0]["category"], "辅料直接采购")
        self.assertEqual(listing("purchase")["total"], 0)
        self.assertEqual(listing("assembly")["total"], 0)
        order = self.order(task); self.publish(order)
        self.assertEqual(listing("quality")["total"], 1)
        self.assertEqual(listing("warehouse")["total"], 0)
        self.warehouse_receipt(order, "10")
        self.assertEqual(listing("warehouse")["total"], 0)
        self.assertEqual(listing("shipping")["total"], 1)
        self.assertEqual(listing("expense")["total"], 0)
        self.issue(task)
        self.assertEqual(listing("expense")["total"], 1)

    def test_original_requests_keep_product_route_and_original_approval_signature(self):
        document = self.demand()
        task = ProcurementTask.objects.get(pk=document["taskIds"][0])
        self.assertEqual(document["executionMode"], "product_flow")
        state = source_state(task)
        self.assertNotIn("executionMode", state[0]["document"])
        self.assertEqual(task.reviews.get().source_signature, task_signature(task))
        approved = self.approve(document)
        self.receive(approved)

    def test_direct_material_cannot_be_overwritten_by_product_archive_sync(self):
        from ..material_sync.writer import apply_materials
        document = self.create_auxiliary()
        item = Item.objects.get(pk=document["lines"][0]["itemId"])
        counts = apply_materials([{"id": "7777", "updatedAt": timezone.now().isoformat(), "deleted": False,
            "materialCode": item.code, "materialName": "外部冲突物料", "unit": item.unit,
            "materialSpec": "", "supplyType": "自制"}])
        self.assertEqual(counts["blocked"], 1)
        item.refresh_from_db(); self.assertEqual(item.name, "包装胶带")
