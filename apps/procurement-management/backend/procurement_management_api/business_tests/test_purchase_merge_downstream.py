"""Exercise merged stable line identities through warehouse and settlement APIs."""
from decimal import Decimal
from uuid import uuid4

from django.utils import timezone

from .base import ProcurementTests
from .test_purchase_merge import historical_purchase
from ..attachments.models import Attachment, AttachmentLink
from ..purchases.models import PurchaseAllocation, PurchaseOrder
from ..tasks.closeout_projection import project
from ..tasks.models import ProcurementTask, TaskPreparationRegistration
from ..warehouse.collaboration_models import WarehousePublication
from ..warehouse.feedback import receive_feedback
from ..warehouse.publications import source_payload


class PurchaseMergeDownstreamTests(ProcurementTests):
    def merged_tasks(self, kind="purchase"):
        tasks, orders = [], []
        for price in ("10", "20"):
            task = self.received_task()
            payload = self.purchase_payload(purpose="task")
            payload["lines"][0]["unitPrice"] = price
            order = self.api("post", "purchases", payload, user="buyer", status=201)["item"]
            if kind != 'purchase':
                # Load a legacy source; new outsourcing uses register-then-make.
                PurchaseOrder.objects.filter(pk=order['id']).update(kind=kind)
                order = self.api('get', f"purchases/{order['id']}", user='buyer')['item']
            order = self.api("post", f"purchases/{order['id']}/allocations", {
                "expectedVersion": order["version"], "items": [{
                    "orderLineId": order["lines"][0]["id"], "taskId": task["id"],
                    "taskProductId": task["products"][0]["id"], "quantity": "10",
                }],
            }, user="buyer")["item"]
            TaskPreparationRegistration.objects.create(
                ledger=self.ledger, task_id=task["id"], task_product_id=task["products"][0]["id"],
                action="finished", quantity=10, registered_date=self.due,
                handler_user_id="buyer", created_by_user_id="buyer",
                execution_refs=[{"type": "purchase", "id": order["id"],
                                 "lineId": order["lines"][0]["id"], "number": order["number"]}],
            )
            tasks.append(task)
            orders.append(order)
        allocation_ids = set(PurchaseAllocation.objects.values_list("pk", flat=True))
        merged = historical_purchase(self, orders)
        self.assertEqual(set(PurchaseAllocation.objects.values_list("pk", flat=True)), allocation_ids)
        for row in TaskPreparationRegistration.objects.all():
            self.assertEqual(row.execution_refs[0]["id"], merged["id"])
        return tasks, orders, merged

    def approve_and_order(self, order):
        order = self.submitted(order)
        self.assertFalse(WarehousePublication.objects.exists())
        order = self.api("post", f"purchases/{order['id']}/review", {
            "expectedVersion": order["version"], "contractId": order["generatedContractId"],
            "decision": "approve",
        })["item"]
        return self.api("post", f"purchases/{order['id']}/order", {
            "expectedVersion": order["version"], "contractId": order["generatedContractId"],
        }, user="buyer")["item"]

    def feedback(self, order, line_id, *, outsource=False):
        common = {"orderId": order["id"], "ledgerId": str(self.ledger.pk), "companyId": "1"}
        receive_feedback({"kind": "ack", "key": order["id"], "revision": 1,
                          "payload": {**common, "status": "ready"}})
        payload = {**common, "orderLineId": line_id, "asOf": timezone.now().isoformat(),
                   "registeredQuantity": "10", "receivedQuantity": "10", "postedQuantity": "7",
                   "inspectedQuantity": "0" if outsource else "10",
                   "acceptedQuantity": "0" if outsource else "10", "rejectedQuantity": "0",
                   "returnedPostedQuantity": "0", "returnedUnpostedQuantity": "0"}
        message = {"kind": "receipt", "key": line_id, "revision": 1, "payload": payload}
        receive_feedback(message)
        self.assertEqual(receive_feedback(message)["result"], "replayed")

    def test_partial_dispatch_and_receipts_remain_scoped_to_each_source_task(self):
        tasks, sources, order = self.merged_tasks()
        order = self.approve_and_order(order)
        for index, source in enumerate(sources):
            line_id = source["lines"][0]["id"]
            current = self.api("get", f"purchases/{order['id']}", user="buyer")["item"]
            self.api("post", "purchases/warehouse-dispatches", {
                "key": str(uuid4()), "items": [{"orderId": order["id"],
                    "expectedVersion": current["version"], "contractId": order["orderedContractId"],
                    "lineIds": [line_id]}],
            }, user="buyer")
            publication = WarehousePublication.objects.get(order_id=order["id"])
            self.assertEqual(set(publication.line_ids), {row["lines"][0]["id"] for row in sources[:index+1]})
            self.feedback(order, line_id)
            for task_index, task in enumerate(tasks):
                detail = project(ProcurementTask.objects.get(pk=task["id"]), self.ctx("buyer"))
                self.assertEqual(len(detail["purchases"]), 1)
                own = detail["purchases"][0]
                self.assertEqual(own["id"], order["id"])
                self.assertEqual(own["lineId"], sources[task_index]["lines"][0]["id"])
                self.assertEqual(Decimal(own["quantity"]), 10)
                receipts = [row["receipt"] for row in detail["documents"] if row["type"] == "仓库回执"]
                self.assertEqual([row["orderLineId"] for row in receipts],
                                 [own["lineId"]] if task_index <= index else [])
                if receipts:
                    self.assertEqual(Decimal(receipts[0]["qualifiedQuantity"]), 7)
        self.assertEqual(PurchaseOrder.objects.filter(status="merged").count(), 2)

    def test_outsource_merge_publishes_all_stable_lines_after_order(self):
        tasks, sources, order = self.merged_tasks(kind="outsource")
        order = self.approve_and_order(order)
        publication = WarehousePublication.objects.get(order_id=order["id"])
        self.assertEqual(set(publication.line_ids), {row["lines"][0]["id"] for row in sources})
        self.assertEqual(len(source_payload(publication)["lines"]), 2)
        for source in sources:
            self.feedback(order, source["lines"][0]["id"], outsource=True)
        for task in tasks:
            detail = project(ProcurementTask.objects.get(pk=task["id"]), self.ctx("buyer"))
            receipts = [row["receipt"] for row in detail["documents"] if row["type"] == "仓库回执"]
            self.assertEqual(len(receipts), 1)
            self.assertFalse(receipts[0]["inspectionRequired"])
            self.assertEqual(Decimal(receipts[0]["qualifiedQuantity"]), 7)

    def test_invoice_payment_use_new_contract_and_attribute_source_task_costs(self):
        tasks, sources, order = self.merged_tasks()
        order = self.approve_and_order(order)
        self.api("put", f"settlement/purchases/{order['id']}/policy", {
            "operationId": str(uuid4()), "purchaseOrderId": order["id"], "prepayPercent": "100",
            "note": "合单采购按合同约定全额预付",
        }, user="finance")
        invoice = self.api("post", "settlement/invoices", {
            "operationId": str(uuid4()), "ledgerId": str(self.ledger.pk),
            "invoiceNumber": "MERGED-INVOICE", "issuerName": self.profile.supplier.name,
            "invoiceType": "增值税专用发票", "invoiceDate": timezone.localdate().isoformat(),
            "purpose": "goods", "totalAmount": "300.00",
        }, user="buyer", status=201)["item"]
        allocation = self.api("post", f"settlement/invoices/{invoice['id']}/allocations", {
            "operationId": str(uuid4()), "purchaseOrderId": order["id"],
            "contractVersionId": order["orderedContractId"], "amount": "300.00",
        }, user="buyer", status=201)["item"]
        attachment = Attachment.objects.create(ledger=self.ledger, storage_key="merge-test/invoice.pdf",
            filename="invoice.pdf", size=1, sha256="b"*64, created_by_user_id="buyer")
        AttachmentLink.objects.create(ledger=self.ledger, attachment=attachment, object_type="invoice",
                                     object_id=invoice["id"], created_by_user_id="buyer")
        self.api("post", f"settlement/invoices/{invoice['id']}/review", {
            "operationId": str(uuid4()), "expectedVersion": allocation["version"], "result": "verified",
        }, user="finance")
        request = self.api("post", "settlement/requests", {
            "operationId": str(uuid4()), "ledgerId": str(self.ledger.pk), "kind": "goods",
            "scenario": "prepay", "purchaseOrderId": order["id"],
            "supplierName": self.profile.supplier.name, "payeeName": self.profile.supplier.name,
            "bankAccount": "62220000", "amount": "90.00",
            "expectedPaymentDate": timezone.localdate().isoformat(), "paymentMethod": "银行转账",
            "lines": [{"amount": "90.00", "purchaseOrderId": order["id"]}],
        }, user="buyer", status=201)["item"]
        self.api("post", f"settlement/requests/{request['id']}/transition", {
            "operationId": str(uuid4()), "action": "accept",
        }, user="finance")
        self.api("post", f"settlement/requests/{request['id']}/transactions", {
            "operationId": str(uuid4()), "amount": "90.00", "paymentDate": timezone.localdate().isoformat(),
            "paymentMethod": "银行转账", "bankVoucher": "MERGE-PAYMENT-1",
        }, user="finance", status=201)
        overview = self.api("get", f"settlement/overview?ledgerId={self.ledger.pk}", user="finance")
        self.assertEqual([row["purchaseOrderId"] for row in overview["purchases"]], [order["id"]])
        self.assertEqual(Decimal(overview["purchases"][0]["paid"]), 90)
        for index, task in enumerate(tasks):
            detail = project(ProcurementTask.objects.get(pk=task["id"]), self.ctx("finance"))
            self.assertEqual(Decimal(detail["metrics"]["purchaseTotal"]), 100*(index+1))
            self.assertEqual(Decimal(detail["metrics"]["invoiceVerified"]), 100*(index+1))
            self.assertEqual(Decimal(detail["metrics"]["paid"]), 30*(index+1))
