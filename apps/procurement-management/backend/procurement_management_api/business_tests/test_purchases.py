from datetime import timedelta
from django.utils import timezone
from ..access.models import BusinessRoleRule
from ..purchases.models import PurchaseOrder, PurchaseContractVersion, ReturnRequest
from .base import ProcurementTests


class PurchaseFlowTests(ProcurementTests):
    def test_contract_rounds_once_and_generation_is_idempotent(self):
        order = self.generated()
        self.assertEqual(order["contracts"][0]["totalAmount"], "123.456000")
        header = order["contracts"][0]["headerSnapshot"]["header"]
        self.assertEqual(header["buyerSubject"], self.ledger.name)
        self.assertEqual(header["buyerSubjectId"], self.ledger.subject_id)
        bad = self.purchase_payload(header={"buyerSubject": "伪造主体"})
        self.api("post", "purchases", bad, user="buyer", status=400)
        again = self.generated(order)
        self.assertEqual(again["generatedContractId"], order["generatedContractId"])
        self.assertEqual(PurchaseContractVersion.objects.count(), 1)

    def test_edit_invalidates_generated_contract_and_requires_new_version(self):
        order = self.generated()
        previous = order["generatedContractId"]
        order = self.api(
            "put",
            f"purchases/{order['id']}/contract-draft",
            {'expectedVersion': order['version'], 'approverUserId': 'manager', 'header': {'deliveryTerms': '新交付要求'}},
            user="buyer",
        )["item"]
        self.api(
            "post",
            f"purchases/{order['id']}/submit",
            {"expectedVersion": order["version"], "contractId": previous},
            user="buyer",
            status=409,
        )
        order = self.generated(order)
        self.assertNotEqual(order["generatedContractId"], previous)
        self.assertEqual(len(order["contracts"]), 2)

    def test_other_admin_can_approve_and_order(self):
        order = self.submitted()
        order = self.api("post", f"purchases/{order['id']}/review", {
            "expectedVersion": order["version"], "contractId": order["generatedContractId"], "decision": "approve",
        }, user="manager2", system_admin=True)["item"]
        self.assertEqual(order["reviews"][-1]["reviewedByUserId"], "manager2")
        order = self.api("post", f"purchases/{order['id']}/order", {
            "expectedVersion": order["version"], "contractId": order["generatedContractId"],
        }, user="manager", system_admin=True)["item"]
        self.assertEqual(order["orderedContractId"], order["generatedContractId"])

    def test_purchaser_cannot_be_new_designated_approver(self):
        self.api("post", "purchases", self.purchase_payload(approverUserId="buyer"), user="buyer", status=400)

    def test_submitter_can_approve_own_contract(self):
        order = self.generated()
        order = self.api(
            "post",
            f"purchases/{order['id']}/submit",
            {
                "expectedVersion": order["version"],
                "contractId": order["generatedContractId"],
            },
        )["item"]
        self.assertEqual(order["status"], "pending")
        self.assertEqual(order["reviews"][-1]["submittedByUserId"], "manager")
        self.assertEqual(order["reviews"][-1]["approverUserId"], "manager")
        order = self.api(
            "post",
            f"purchases/{order['id']}/review",
            {
                "expectedVersion": order["version"],
                "contractId": order["generatedContractId"],
                "decision": "approve",
            },
        )["item"]
        self.assertEqual(order["status"], "approved")
        self.assertIsNotNone(order["reviews"][-1]["reviewedAt"])

    def test_buyer_submits_supervisor_approves_and_direct_outsource_is_rejected(self):
        for kind in ["purchase", "outsource"]:
            with self.subTest(kind=kind):
                if kind == 'outsource':
                    result = self.api('post', 'purchases', self.purchase_payload(kind=kind), user='buyer', status=409)
                    self.assertEqual(result['code'], 'PRE_OUTSOURCE_REQUIRED')
                    continue
                order = self.api(
                    "post", "purchases",
                    self.purchase_payload(kind=kind, approverUserId="supervisor"),
                    user="buyer", status=201,
                )["item"]
                for action in ["generate-contract", "submit", "review", "order"]:
                    payload = {"expectedVersion": order["version"]}
                    if action != "generate-contract":
                        payload["contractId"] = order["generatedContractId"]
                    if action == "review":
                        payload["decision"] = "approve"
                    order = self.api(
                        "post", f"purchases/{order['id']}/{action}",
                        payload, user="supervisor" if action == "review" else "buyer",
                    )["item"]
                self.assertEqual(order["status"], "ordered")
                self.assertEqual(order["buyerUserId"], "buyer")
                self.assertEqual(order["approverUserId"], "supervisor")
                self.assertEqual(order["reviews"][-1]["submittedByUserId"], "buyer")
                self.assertEqual(order["reviews"][-1]["status"], "approved")

    def test_pending_contract_cannot_be_edited(self):
        order = self.submitted()
        self.api(
            "put",
            f"purchases/{order['id']}",
            self.purchase_payload(expectedVersion=order["version"]),
            user="buyer",
            status=400,
        )

    def test_returned_contract_keeps_review_history(self):
        order = self.submitted()
        order = self.api(
            "post",
            f"purchases/{order['id']}/review",
            {
                "expectedVersion": order["version"],
                "contractId": order["generatedContractId"],
                "decision": "return",
                "note": "补合同条款",
            },
        )["item"]
        order = self.api(
            "put",
            f"purchases/{order['id']}/contract-draft",
            {'expectedVersion': order['version'], 'approverUserId': 'manager', 'header': {'otherTerms': '补充条款'}},
            user="buyer",
        )["item"]
        order = self.submitted(order)
        self.assertEqual(
            [x["status"] for x in order["reviews"]], ["returned", "pending"]
        )

    def test_warehouse_fields_are_not_editable_and_delay_reason_required(self):
        order = self.ordered()
        self.api(
            "post",
            f"purchases/{order['id']}/followups",
            {
                "expectedVersion": order["version"],
                "orderLineId": order["lines"][0]["id"],
                "receivedQuantity": "9",
            },
            user="buyer",
            status=400,
        )
        payload = {
            "expectedVersion": order["version"],
            "orderLineId": order["lines"][0]["id"],
            "expectedArrivalDate": (
                timezone.localdate() + timedelta(days=30)
            ).isoformat(),
        }
        self.api(
            "post",
            f"purchases/{order['id']}/followups",
            payload,
            user="buyer",
            status=400,
        )
        payload["delayReason"] = "供方延期"
        result = self.api(
            "post", f"purchases/{order['id']}/followups", payload, user="buyer"
        )["item"]
        self.assertEqual(result["followups"][0]["delayReason"], "供方延期")
        self.assertIsNone(result["lines"][0]["warehouse"])

    def test_exact_decimals_must_use_strings(self):
        payload = self.purchase_payload()
        payload["lines"][0]["quantity"] = 10.1
        self.api("post", "purchases", payload, user="buyer", status=400)

    def test_shared_supplier_keeps_purchase_ledger(self):
        payload = self.purchase_payload(ledgerId=str(self.other.pk))
        saved = self.api("post", "purchases", payload, user="buyer", status=201)["item"]
        order = PurchaseOrder.objects.get(pk=saved["id"])
        self.assertEqual(order.ledger_id, self.other.pk)
        self.assertEqual(order.supplier_profile_id, self.profile.pk)
        self.assertEqual(set(order.lines.values_list('ledger_id', flat=True)), {self.other.pk})


class ReturnFlowTests(ProcurementTests):
    def new_return(self, order, qty="3"):
        order = self.api("get", f"purchases/{order['id']}", user="buyer")["item"]
        return self.api(
            "post",
            f"purchases/{order['id']}/returns",
            {
                "expectedVersion": order["version"],
                "orderLineId": order["lines"][0]["id"],
                "quantity": qty,
                "reason": "仓库异常",
            },
            user="buyer",
        )["item"]

    def test_abnormal_quota_cancel_releases_and_completed_keeps_occupancy(self):
        order = self.ordered()
        self.warehouse(order)
        row = self.new_return(order)
        order = self.api("get", f"purchases/{order['id']}", user="buyer")["item"]
        self.api(
            "post",
            f"purchases/{order['id']}/returns",
            {
                "expectedVersion": order["version"],
                "orderLineId": order["lines"][0]["id"],
                "quantity": "2",
                "reason": "超额",
            },
            user="buyer",
            status=409,
        )
        row = self.api(
            "post",
            f"purchase-returns/{row['id']}/cancel",
            {"expectedVersion": row["version"], "note": "无需退回"},
            user="buyer",
        )["item"]
        row = self.new_return(order, "4")
        self.api(
            "post",
            f"purchase-returns/{row['id']}/resolutions",
            {
                "expectedVersion": row["version"],
                "method": "refund",
                "note": "供方同意退款",
                "close": True,
            },
            user="buyer",
        )
        current = self.api("get", f"purchases/{order['id']}", user="buyer")["item"]
        self.assertEqual(current["lines"][0]["returnAvailable"], "0")
        self.assertEqual(ReturnRequest.objects.filter(status="completed").count(), 1)

    def test_shipped_return_cannot_cancel_and_non_refund_waits_for_warehouse(self):
        order = self.ordered()
        self.warehouse(order)
        row = self.new_return(order)
        row = self.api(
            "post",
            f"purchase-returns/{row['id']}/logistics",
            {
                "expectedVersion": row["version"],
                "transport": "carrier",
                "carrier": "物流公司",
                "trackingNumber": "TRK",
                "shippedAt": timezone.now().isoformat(),
            },
            user="buyer",
        )["item"]
        self.api(
            "post",
            f"purchase-returns/{row['id']}/cancel",
            {"expectedVersion": row["version"], "note": "撤销"},
            user="buyer",
            status=400,
        )
        self.api(
            "post",
            f"purchase-returns/{row['id']}/resolutions",
            {
                "expectedVersion": row["version"],
                "method": "exchange",
                "note": "换货完成",
                "close": True,
            },
            user="buyer",
            status=400,
        )
        self.warehouse(order, revision=2, qualified="10", abnormal="0")
        result = self.api(
            "post",
            f"purchase-returns/{row['id']}/resolutions",
            {
                "expectedVersion": row["version"],
                "method": "exchange",
                "note": "已合格入库",
                "close": True,
            },
            user="buyer",
        )["item"]
        self.assertEqual(result["status"], "completed")
