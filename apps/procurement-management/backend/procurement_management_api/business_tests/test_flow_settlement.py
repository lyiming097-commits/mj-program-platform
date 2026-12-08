from uuid import uuid4
from django.utils import timezone
from .test_settlement import SettlementFixtureMixin
from django.test import TestCase
from ..access.models import BusinessRoleRule
from ..purchases.models import PurchaseOrder
from ..settlement.models import PaymentRequest, PayableAdjustment, SettlementCommand


class FlowSettlementTests(SettlementFixtureMixin, TestCase):
    def request_body(self, order, amount="10"):
        body=super().request_body(amount)
        body['lines']=[{'purchaseOrderId':order['id'],'expectedVersion':PurchaseOrder.objects.get(pk=order['id']).row_version,'amount':amount}]
        return body

    def available_order(self):
        self.order.header={'qualifiedAmount':'100'}
        self.order.save(update_fields=['header'])
        return {'id':str(self.order.pk)}

    def test_batch_rolls_back_first_request_when_second_exceeds_balance(self):
        order = self.available_order()
        body = {"operationId": str(uuid4()),"flowVersion":3, "ledgerId": str(self.ledger.pk),
                "requests": [self.request_body(order, "60"), self.request_body(order, "60")]}
        body["previewToken"]=self.api("post","settlement/requests/group-preview",body,user="buyer")["item"]["previewToken"]
        self.api("post", "settlement/requests/batch", body, user="buyer", status=409)
        self.assertFalse(PaymentRequest.objects.exists())
        self.assertFalse(SettlementCommand.objects.filter(operation_id=body["operationId"]).exists())
        body["requests"][1]["amount"] = "40"
        body["requests"][1]["lines"][0]["amount"] = "40"
        body["previewToken"]=self.api("post","settlement/requests/group-preview",body,user="buyer")["item"]["previewToken"]
        one = self.api("post", "settlement/requests/batch", body, user="buyer", status=201)["item"]
        two = self.api("post", "settlement/requests/batch", body, user="buyer", status=201)["item"]
        self.assertEqual(one, two)
        self.assertEqual(PaymentRequest.objects.count(), 1)

    def test_batch_rejects_cross_ledger_and_role(self):
        order = self.available_order()
        body = {"operationId": str(uuid4()),"flowVersion":3, "ledgerId": str(self.ledger.pk), "requests": [self.request_body(order)]}
        self.api("post", "settlement/requests/batch", body, user="outsider", status=403)
        body["requests"][0]["ledgerId"] = str(self.other.pk)
        self.api("post", "settlement/requests/group-preview", body, user="buyer", status=400)
        self.assertFalse(PaymentRequest.objects.exists())

    def test_red_invoice_uses_finance_version_actor_and_retry(self):
        order = self.available_order()
        row = PayableAdjustment.objects.create(ledger=self.ledger, purchase_order_id=order["id"], kind="price_discount",
                amount=5, reference="DISCOUNT-1", reason="供应商折让", confirmed_by_user_id="finance", created_by_user_id="finance")
        body = {"operationId": str(uuid4()), "expectedVersion": row.row_version, "reference": "RED-001"}
        self.api("post", f"settlement/adjustments/{row.pk}/red-invoice", body, user="outsider", status=403)
        one = self.api("post", f"settlement/adjustments/{row.pk}/red-invoice", body, user="finance")["item"]
        self.assertEqual(one, self.api("post", f"settlement/adjustments/{row.pk}/red-invoice", body, user="finance")["item"])
        row.refresh_from_db()
        self.assertEqual(row.red_invoice_recorded_by_user_id, "finance")
        self.api("post", f"settlement/adjustments/{row.pk}/red-invoice", {**body, "operationId": str(uuid4()), "reference": "RED-002"}, user="finance", status=409)

    def test_task_expense_multiple_allocations_rollback_on_invalid_sum(self):
        from ..settlement.models import PurchaseExpense
        from ..settings.policy import options_at
        task = self.received_task()
        orders = [self.purchase(), self.purchase()]
        body = {"operationId": str(uuid4()), "expectedVersion": task["version"], "ledgerId": str(self.ledger.pk),
                "category": options_at({}, "options.purchaseExpenseCategories")[0]["label"],
                "issuerName": "运输单位", "payeeName": "运输单位", "amount": "20", "registeredDate": self.due,
                "allocations": [{"purchaseOrderId": row["id"], "amount": "15"} for row in orders]}
        self.api("post", f"tasks/{task['id']}/flow/expense", body, user="buyer", status=400)
        self.assertFalse(PurchaseExpense.objects.exists())
        self.assertEqual(self.task(task["id"])["version"], task["version"])
        body["allocations"][1]["amount"] = "5"
        result = self.api("post", f"tasks/{task['id']}/flow/expense", body, user="buyer")["item"]
        self.assertEqual(PurchaseExpense.objects.get(pk=result["id"]).allocations.count(), 2)
