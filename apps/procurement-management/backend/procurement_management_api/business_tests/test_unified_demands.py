"""Mixed demands: one approval and closeout, independent line execution."""
from copy import deepcopy
from decimal import Decimal
from uuid import uuid4
from unittest.mock import patch

from django.utils import timezone

from .base import ProcurementTests
from . import test_direct_purchase as direct
from ..catalogs.models import Item
from ..demands.models import DemandDocument, DemandLine, DemandSubmission
from ..tasks.models import ProcurementTask, TaskProduct, IntakeReview
from ..tasks.queries import source_state, task_signature
from ..tasks.flow_timing import sync_task
from ..warehouse.models import WarehouseFeedback
from ..settings.models import ProcurementNodePlan


class UnifiedDemandTests(ProcurementTests):
    approve = direct.DirectPurchaseTests.approve
    receive = direct.DirectPurchaseTests.receive
    flow = direct.DirectPurchaseTests.flow
    detail = direct.DirectPurchaseTests.detail
    draft = direct.DirectPurchaseTests.draft
    order = direct.DirectPurchaseTests.order
    publish = direct.DirectPurchaseTests.publish
    warehouse_receipt = direct.DirectPurchaseTests.warehouse_receipt
    purchase_command = direct.DirectPurchaseTests.purchase_command
    issue = direct.DirectPurchaseTests.issue

    def payload(self):
        return self.demand_payload(submissionId=str(uuid4()), lines=[
            {"itemName": "包装胶带", "unit": "卷", "quantity": "10", "requestedDueDate": self.due,
             "executionMode": "direct_purchase", "entrySource": "manual"},
            {"itemId": str(self.item.pk), "itemName": self.item.name, "unit": "件", "quantity": "10",
             "requestedDueDate": self.due, "executionMode": "product_flow", "entrySource": "catalog"},
        ])

    def create(self, body=None):
        return self.api("post", "demands", body or self.payload(), status=201)["item"]

    def mixed_task(self):
        return self.receive(self.approve(self.create()))

    def test_mixed_routes_persist_authoritative_identity_and_replay_once(self):
        body = self.payload()
        doc = self.create(body)
        self.assertEqual(doc["executionMode"], "mixed")
        self.assertEqual([row["executionMode"] for row in doc["lines"]], ["direct_purchase", "product_flow"])
        self.assertEqual([row["entrySource"] for row in doc["lines"]], ["manual", "catalog"])
        self.assertEqual(self.create(body)["id"], doc["id"])
        self.assertEqual((DemandSubmission.objects.count(), ProcurementTask.objects.count(), IntakeReview.objects.count()), (1, 1, 1))
        self.assertEqual(Item.objects.filter(origin="procurement_manual").count(), 1)
        task = self.task(doc["taskIds"][0])
        self.assertEqual(task["executionMode"], "mixed")
        self.assertEqual(task["products"][1]["itemId"], str(self.item.pk))

    def test_legacy_defaults_and_explicit_line_overrides(self):
        for header in (None, "product_flow", "direct_purchase"):
            body = self.demand_payload(submissionId=str(uuid4()))
            if header:
                body["executionMode"] = header
            body["lines"][0]["requestedDueDate"] = self.due
            doc = self.create(body)
            self.assertEqual(doc["lines"][0]["executionMode"], header or "product_flow")
            self.assertEqual(doc["executionMode"], header or "product_flow")
        body = self.payload()
        body["executionMode"] = "direct_purchase"
        self.assertEqual(self.create(body)["executionMode"], "mixed")
        self.item.refresh_from_db()
        self.assertEqual((self.item.kind, self.item.default_supply), ("finished", "buy"))

    def test_manual_constraints_noninternal_and_submission_guards(self):
        for change in ("manual_product", "missing_submission", "stock", "catalog_without_item"):
            body = self.payload()
            if change == "manual_product":
                body["lines"][0]["executionMode"] = "product_flow"
            elif change == "missing_submission":
                del body["submissionId"]
            elif change == "stock":
                body.update(kind="stock", note="备库原因")
            else:
                body["lines"][0]["entrySource"] = "catalog"
            self.api("post", "demands", body, status=400)
        self.assertFalse(DemandDocument.objects.exists())
        self.assertFalse(Item.objects.filter(origin="procurement_manual").exists())

    def test_failure_rolls_back_catalog_source_task_review_and_submission(self):
        from ..demands.serializers import DemandInput
        from ..demands.services import save_demand
        body = DemandInput(data=self.payload()); body.is_valid(raise_exception=True)
        with patch("procurement_management_api.demands.services.pending_round", side_effect=RuntimeError("isolated failure")):
            with self.assertRaises(RuntimeError):
                save_demand(self.ctx(), body.validated_data)
        self.assertFalse(DemandDocument.objects.exists())
        self.assertFalse(ProcurementTask.objects.exists())
        self.assertFalse(IntakeReview.objects.exists())
        self.assertFalse(DemandSubmission.objects.exists())
        self.assertFalse(Item.objects.filter(origin="procurement_manual").exists())

    def test_mixed_approval_separate_buyers_partial_receipt_and_frozen_source(self):
        doc = self.create()
        task = self.approve(doc, ["buyer2", "buyer"])
        task = self.receive(task, "buyer", product_ids=[task["products"][1]["id"]])
        self.assertEqual(task["status"], "partially_received")
        self.flow(task, "direct-purchase", self.purchase_command(task), user="buyer2", status=409)
        body = self.payload(); body.update(expectedVersion=doc["version"], correctionNote="更正")
        self.api("put", f"demands/{doc['id']}", body, status=400)
        task = self.receive(task, "buyer2")
        self.assertEqual(task["status"], "running")
        self.flow(task, "direct-purchase", self.purchase_command(task), user="buyer2")

    def test_only_direct_lines_accept_direct_purchase_and_product_nodes_reject_auxiliary(self):
        task = self.mixed_task()
        command = self.purchase_command(task)
        command["items"][0]["productId"] = task["products"][1]["id"]
        self.flow(task, "direct-purchase", command, status=409)
        aux = task["products"][0]["id"]
        self.flow(task, "technical", {"operationId": str(uuid4()), "expectedVersion": task["version"],
            "productId": aux, "field": "bom", "value": True}, status=409)
        self.api("post", "bom-runs/preview", {"taskProductId": aux, "expectedVersion": task["version"]}, user="buyer", status=409)
        preparation = {"operationId": str(uuid4()), "expectedVersion": task["version"], "productId": aux,
            "action": "production", "quantity": "10", "registeredDate": self.due, "handlerUserId": "buyer"}
        self.flow(task, "preparation", preparation, status=409)
        self.flow(task, "finished-inbound", {**preparation, "operationId": str(uuid4()), "action": "stock",
            "warehouseId": "1", "unitCost": "1"}, status=409)
        self.flow(task, "assembly", {"operationId": str(uuid4()), "expectedVersion": task["version"],
            "productId": aux, "workshopTaskId": str(uuid4()), "workshopVersion": 1, "workerUserId": "production"}, status=409)
        product = task["products"][1]["id"]
        self.flow(task, "technical", {"operationId": str(uuid4()), "expectedVersion": task["version"],
            "productId": product, "field": "drawing", "value": True})
        task = self.task(task["id"])
        self.flow(task, "preparation", {**preparation, "operationId": str(uuid4()), "expectedVersion": task["version"],
            "productId": product, "action": "finished", "supplierProfileId": str(self.profile.pk), "requiredDate": self.due})
        task = self.task(task["id"])
        result = self.flow(task, "direct-purchase", self.purchase_command(task))["item"]
        self.assertTrue(result["purchaseId"])
        from ..bom.models import BomRun
        from ..assembly.models import AssemblyTarget
        from ..production.models import ProductionOrder
        self.assertFalse(BomRun.objects.filter(task_product_id=aux).exists())
        self.assertFalse(AssemblyTarget.objects.filter(task_product_id=aux).exists())
        self.assertFalse(ProductionOrder.objects.exists())

    def test_progress_axis_applicable_averages_and_distinct_schedule_dates(self):
        task = self.mixed_task(); order = self.order(task); self.publish(order)
        flow = self.detail(task)["taskFlow"]
        nodes = {row["id"]: row for row in flow["nodes"]}
        self.assertIn("purchase", nodes); self.assertNotIn("direct_purchase", nodes)
        self.assertEqual(nodes["quality"]["percent"], 0)
        self.assertEqual(nodes["purchase"]["percent"], 0)
        self.warehouse_receipt(order, "4")
        flow = self.detail(task)["taskFlow"]
        nodes = {row["id"]: row for row in flow["nodes"]}
        self.assertEqual(nodes["warehouse"]["percent"], 20)  # 40% auxiliary + 0% product
        self.assertEqual(flow["products"][0]["nodePercents"]["warehouse"], 40)
        self.assertEqual(flow["products"][1]["executionMode"], "product_flow")
        plans = {row.node_key: row for row in ProcurementNodePlan.objects.filter(object_id=task["id"])}
        self.assertIsNone(plans["purchase"].completed_at)
        self.assertNotIn('direct_purchase', plans)
        self.assertLessEqual(plans["pending"].due_date, plans["purchase"].planned_start_date)
        self.assertEqual(nodes['quality']['percent'], 50)

    def test_mixed_lists_include_both_branches_and_count_task_once(self):
        task = self.mixed_task()
        def listing(tab):
            return self.api("post", "workbench/query", {"ledgerId": str(self.ledger.pk), "mode": "workflow", "workflowTab": tab})
        self.assertEqual(listing("all")["total"], 1)
        self.assertEqual(listing("purchase")["total"], 1)
        self.assertEqual(listing("quality")["total"], 1)
        rows = listing("all")["items"]
        self.assertEqual({row["executionMode"] for row in rows}, {"product_flow", "direct_purchase"})
        self.assertTrue(all(row["demandType"] == "混合需求" for row in rows))
        self.assertEqual(listing("all")["summary"]["taskTotal"], 1)
        filtered = self.api("post", "workbench/query", {"mode": "workflow",
            "filters": {"demandType": "混合需求", "executionLabel": "直接采购"}})
        self.assertEqual((filtered["total"], filtered["productTotal"]), (1, 1))
        from django.urls import resolve
        from .base import PREFIX
        request = self.factory.post(PREFIX + "workbench/export", {"mode": "workflow",
            "filters": {"executionLabel": "直接采购"}, "columns": ["demandType", "executionLabel"]}, format="json")
        request.auth_user_id = request.auth_actor_user_id = "manager"
        match = resolve(request.path); response = match.func(request, **match.kwargs)
        self.assertEqual(response.status_code, 200)
        exported = b"".join(response.streaming_content).decode("utf-8-sig")
        self.assertIn("混合需求", exported); self.assertIn("直接采购", exported)
        self.assertNotIn("产品执行", exported)
        technical = self.api("get", "workbench/technical")["items"][0]
        self.assertEqual([row["productId"] for row in technical["products"]], [task["products"][1]["id"]])

    def test_legacy_approval_signature_unchanged_by_new_line_metadata(self):
        for mode in ("product_flow", "direct_purchase"):
            body = self.demand_payload(executionMode=mode, submissionId=str(uuid4()))
            body["lines"][0]["requestedDueDate"] = self.due
            doc = self.create(body)
            task = ProcurementTask.objects.get(pk=doc["taskIds"][0])
            current = source_state(task)
            legacy = deepcopy(current)
            for line in legacy[0]["lines"]:
                line.pop("executionMode", None); line.pop("entrySource", None)
            self.assertEqual(current, legacy)
            approved = self.approve(doc)
            self.receive(approved)

    def test_route_correction_reapproves_and_keeps_catalog_immutable(self):
        body = self.payload(); doc = self.create(body); self.approve(doc)
        body.update(expectedVersion=doc["version"], correctionNote="产品改为直接采购")
        body["lines"][0]["itemId"] = doc["lines"][0]["itemId"]
        body["lines"][1]["executionMode"] = "direct_purchase"
        updated = self.api("put", f"demands/{doc['id']}", body)["item"]
        self.assertEqual(updated["executionMode"], "direct_purchase")
        self.assertEqual(IntakeReview.objects.filter(status="invalidated").count(), 1)
        self.assertEqual(IntakeReview.objects.filter(status="pending").count(), 1)
        self.item.refresh_from_db(); self.assertEqual(self.item.kind, "finished")

    def auxiliary_task(self):
        """Real product delivery facts are independent of auxiliary receipts."""
        task = self.mixed_task()
        for kind in ("finished_receipt", "finished_issue"):
            WarehouseFeedback.objects.create(ledger=self.ledger, task_product_id=task["products"][1]["id"],
                kind=kind, source_app="warehouse-management", external_id=f"mixed-{kind}", source_revision=1,
                received_quantity=10, inspected_quantity=10, qualified_quantity=10, status="completed", as_of=timezone.now(),
                source_snapshot={"postedQuantity": "10"}, created_by_user_id="test")
        return task

    def test_mixed_full_lifecycle_requires_both_delivery_branches_and_finance(self):
        from ..attachments.models import Attachment, AttachmentLink
        from ..tasks.models import TaskArchive
        task = self.auxiliary_task(); order = self.order(task); self.publish(order)
        self.api("get", f"tasks/{task['id']}/execution-detail", user="finance")
        self.warehouse_receipt(order, "0")
        self.assertEqual(next(row for row in self.detail(task)["taskFlow"]["nodes"] if row["id"] == "warehouse")["percent"], 50)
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

    def test_auxiliary_receipt_alone_cannot_close_product_or_archive(self):
        task = self.mixed_task(); order = self.order(task); self.publish(order)
        self.warehouse_receipt(order, "10")
        flow = self.detail(task)["taskFlow"]
        self.assertFalse(flow["closeout"]["operationalComplete"])
        task = self.task(task["id"])
        self.flow(task, "expense-confirmation", {"operationId": str(uuid4()), "expectedVersion": task["version"], "confirmed": True}, status=409)
        from ..tasks.archive_checks import evaluate
        check = evaluate(ProcurementTask.objects.get(pk=task["id"]))[0]
        self.assertFalse(check["done"])
