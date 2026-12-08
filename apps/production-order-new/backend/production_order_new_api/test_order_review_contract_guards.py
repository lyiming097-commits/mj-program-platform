import json
from decimal import Decimal
from unittest.mock import patch

from django.test import RequestFactory, TestCase
from django.utils import timezone

from .api.contract_register import contract_order_binding, contract_register, contract_register_detail
from .api.opportunity_contracts import contract_opportunity_binding
from .api.opportunity_workflow import opportunity_workflow
from .models import ContractRegister, OpportunityWorkflow, SalesOrderRecord


class OrderReviewContractGuardTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.enterContext(patch("production_order_new_api.api.contract_register.get_request_app_permission", return_value="user"))
        self.enterContext(patch("production_order_new_api.api.opportunity_contracts.extract_request_auth_token", return_value="effective-token"))
        self.crm = self.enterContext(patch("production_order_new_api.api.opportunity_contracts.get_crm_opportunity"))
        self.crm.side_effect = lambda opportunity_id, *args, **kwargs: {
            "item": {"id": opportunity_id, "name": "CRM 最新项目", "customerId": "customer-new", "customerName": "CRM 最新客户"}
        }
        self.payload = {
            "contractNo": "REVIEW-NEW", "name": "核验后合同", "contractType": "sales",
            "status": "draft", "partyA": "客户", "partyB": "我司", "amount": "100.00",
        }

    def call(self, view, method="PUT", data=None, *, user="sales", roles=("sales",), **kwargs):
        request = getattr(self.factory, method.lower())(
            "/review-contract-guard", json.dumps(data or {}), content_type="application/json",
        )
        request.auth_user_id = user
        request.auth_user_name = user
        request.auth_actor_user_id = user
        request.auth_actor_name = user
        request.auth_is_proxy = False
        request.auth_token_claims = {"businessRoles": list(roles)}
        response = view(request, **kwargs)
        return response.status_code, json.loads(response.content)

    def order(self, *, verified=False, opportunity_id="", **kwargs):
        return SalesOrderRecord.objects.create(
            owner_user_id="sales", business_user_id="handler", crm_opportunity_id=opportunity_id,
            locked_at=timezone.now() if verified else None, **kwargs,
        )

    def contract(self, *, order=None, opportunity_id="", **kwargs):
        return ContractRegister.objects.create(
            contract_no=f"REVIEW-{ContractRegister.objects.count()}", name="原合同",
            amount="100.00", party_a="客户", party_b="我司", owner_user_id="sales",
            order=order, crm_opportunity_id=opportunity_id, **kwargs,
        )

    def test_unverified_order_accepts_draft_and_signed_contracts(self):
        order = self.order(contract_amount="60.00")
        for state in ("draft", "signed"):
            status, body = self.call(contract_register, "POST", {
                **self.payload, "contractNo": f"INDEPENDENT-{state}", "orderId": str(order.pk),
                "status": state, "signingDate": "2026-11-24",
            })
            self.assertEqual(status, 200, body)
            self.assertEqual(body["item"]["orderId"], str(order.pk))
        order.refresh_from_db()
        self.assertTrue(order.contract_register_mode)
        self.assertEqual(order.contract_amount, Decimal("100.00"))
        self.assertIsNone(order.locked_at)

    def test_implicit_opportunity_order_link_is_independent_of_review(self):
        order = self.order(opportunity_id="OPP-1")
        status, body = self.call(contract_register, "POST", {**self.payload, "opportunityId": "OPP-1"})
        self.assertEqual(status, 200, body)
        self.assertEqual(body["item"]["orderId"], str(order.pk))
        order.refresh_from_db()
        self.assertIsNone(order.locked_at)

    def test_unverified_order_contract_can_be_edited_unlinked_and_deleted(self):
        order = self.order()
        contract = self.contract(order=order)
        for method, payload in (
            ("PUT", {**self.payload, "name": "独立合同修改"}),
            ("PUT", {**self.payload, "orderId": ""}),
            ("DELETE", {}),
        ):
            contract.refresh_from_db()
            status, body = self.call(contract_register_detail, method, {
                **payload, "updatedAt": contract.updated_at.isoformat(),
            }, record_id=contract.pk)
            self.assertEqual(status, 200, body)
        contract.refresh_from_db()
        self.assertIsNone(contract.order_id)
        self.assertIsNotNone(contract.deleted_at)
        order.refresh_from_db()
        self.assertIsNone(order.locked_at)

    def test_revision_and_object_permissions_remain_authoritative(self):
        order = self.order()
        contract = self.contract(order=order)
        status, body = self.call(contract_register_detail, "PUT", {
            **self.payload, "updatedAt": "stale",
        }, record_id=contract.pk)
        self.assertEqual(status, 409)
        self.assertEqual(body["code"], "CONTRACT_CONFLICT")
        status, _ = self.call(contract_register_detail, "DELETE", {
            "updatedAt": contract.updated_at.isoformat(),
        }, record_id=contract.pk, user="unrelated")
        self.assertEqual(status, 404)

    def test_order_binding_and_unbinding_do_not_require_review(self):
        target = self.order()
        contract = self.contract()
        for order_id in (str(target.pk), ""):
            contract.refresh_from_db()
            status, body = self.call(contract_order_binding, data={
                "orderId": order_id, "updatedAt": contract.updated_at.isoformat(),
            }, record_id=contract.pk)
            self.assertEqual(status, 200, body)
            self.assertEqual(body["item"]["orderId"], order_id)
        target.refresh_from_db()
        self.assertIsNone(target.locked_at)

    def test_contract_opportunity_binding_is_independent_of_order_review(self):
        target = self.order(opportunity_id="OPP-1")
        contract = self.contract()
        for opportunity_id in ("OPP-1", ""):
            contract.refresh_from_db()
            status, body = self.call(contract_opportunity_binding, data={
                "opportunityId": opportunity_id, "updatedAt": contract.updated_at.isoformat(),
            }, record_id=contract.pk)
            self.assertEqual(status, 200, body)
            self.assertEqual(body["item"]["orderId"], str(target.pk) if opportunity_id else "")
        target.refresh_from_db()
        self.assertIsNone(target.locked_at)

    def test_verified_contract_writes_keep_existing_amount_aggregation(self):
        order = self.order(verified=True)
        payload = {**self.payload, "status": "signed", "signingDate": "2026-11-24", "orderId": str(order.pk)}
        status, body = self.call(contract_register, "POST", payload)
        self.assertEqual(status, 200, body)
        order.refresh_from_db()
        self.assertTrue(order.contract_register_mode)
        self.assertEqual(order.contract_amount, Decimal("100.00"))
        record_id = body["item"]["id"]
        status, body = self.call(contract_register_detail, "PUT", {
            **payload, "amount": "150.00", "updatedAt": body["item"]["updatedAt"],
        }, record_id=record_id)
        self.assertEqual(status, 200, body)
        order.refresh_from_db()
        self.assertEqual(order.contract_amount, Decimal("150.00"))
        status, body = self.call(contract_register_detail, "DELETE", {
            "updatedAt": body["item"]["updatedAt"],
        }, record_id=record_id)
        self.assertEqual(status, 200, body)
        order.refresh_from_db()
        self.assertEqual(order.contract_amount, Decimal("0.00"))

    def test_verified_order_and_opportunity_binding_remain_available(self):
        target = self.order(verified=True, opportunity_id="OPP-1")
        contract = self.contract()
        status, body = self.call(contract_order_binding, data={
            "orderId": str(target.pk), "updatedAt": contract.updated_at.isoformat(),
        }, record_id=contract.pk)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["item"]["orderId"], str(target.pk))
        status, body = self.call(contract_opportunity_binding, data={
            "opportunityId": "", "updatedAt": body["item"]["updatedAt"],
        }, record_id=contract.pk)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["item"]["orderId"], "")

    def test_independent_contract_without_order_keeps_existing_write_behavior(self):
        status, body = self.call(contract_register, "POST", self.payload)
        self.assertEqual(status, 200, body)
        status, body = self.call(contract_register_detail, "PUT", {
            **self.payload, "notes": "独立台账", "updatedAt": body["item"]["updatedAt"],
        }, record_id=body["item"]["id"])
        self.assertEqual(status, 200, body)
        self.assertEqual(body["item"]["notes"], "独立台账")

    def test_workflow_preserves_verified_source_customer_and_crm_snapshot(self):
        snapshot = {"id": "OPP-1", "name": "审核项目", "customerId": "customer-old", "customerName": "审核客户"}
        order = self.order(
            verified=True, opportunity_id="OPP-1", crm_opportunity_snapshot=snapshot,
            crm_customer_id="customer-old", customer_name="审核客户", crm_customer_snapshot={"name": "审核客户"},
        )
        status, body = self.call(opportunity_workflow, data={
            "stage": "preorder", "updatedAt": "",
        }, opportunity_id="OPP-1")
        self.assertEqual(status, 200, body)
        order.refresh_from_db()
        self.assertEqual(order.crm_opportunity_id, "OPP-1")
        self.assertEqual(order.crm_opportunity_snapshot, snapshot)
        self.assertEqual(order.crm_customer_id, "customer-old")
        self.assertEqual(order.customer_name, "审核客户")
        self.assertEqual(order.crm_customer_snapshot, {"name": "审核客户"})

    def test_workflow_cannot_add_source_to_verified_order(self):
        order = self.order(verified=True)
        status, body = self.call(opportunity_workflow, data={
            "action": "bind_order", "orderId": str(order.pk), "updatedAt": "",
        }, opportunity_id="OPP-1")
        self.assertEqual(status, 409, body)
        self.assertEqual(body["code"], "ORDER_REVIEW_LOCKED")
        self.assertFalse(OpportunityWorkflow.objects.exists())
        order.refresh_from_db()
        self.assertEqual(order.crm_opportunity_id, "")
        self.assertEqual(order.crm_opportunity_snapshot, {})

    def test_workflow_repeated_binding_returns_existing_order_without_rewriting_snapshot(self):
        snapshot = {"id": "OPP-1", "name": "审核项目"}
        order = self.order(verified=True, opportunity_id="OPP-1", crm_opportunity_snapshot=snapshot)
        workflow = OpportunityWorkflow.objects.create(crm_opportunity_id="OPP-1", owner_user_id="sales", order=order)
        revision = workflow.updated_at
        contract = self.contract(opportunity_id="OPP-1")
        for action in ("bind_order", "create_order"):
            status, body = self.call(opportunity_workflow, data={
                "action": action, "orderId": str(order.pk), "updatedAt": "stale-idempotent-retry",
            }, opportunity_id="OPP-1")
            self.assertEqual(status, 200, body)
            self.assertEqual(body["item"]["order"]["id"], str(order.pk))
        order.refresh_from_db()
        workflow.refresh_from_db()
        contract.refresh_from_db()
        self.assertEqual(order.crm_opportunity_snapshot, snapshot)
        self.assertEqual(workflow.updated_at, revision)
        self.assertIsNone(contract.order_id)

    def test_workflow_can_adopt_contract_before_order_review(self):
        contract = self.contract(opportunity_id="OPP-1")
        status, body = self.call(opportunity_workflow, data={
            "action": "create_order", "updatedAt": "",
        }, opportunity_id="OPP-1")
        self.assertEqual(status, 200, body)
        contract.refresh_from_db()
        self.assertIsNotNone(contract.order_id)
        self.assertIsNone(contract.order.locked_at)
        self.assertEqual(OpportunityWorkflow.objects.get().order_id, contract.order_id)
