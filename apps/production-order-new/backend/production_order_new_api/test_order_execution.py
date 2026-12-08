"""Regression coverage for one opportunity/order and independent fulfillment."""
import json
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.db import IntegrityError, transaction
from django.test import RequestFactory, TestCase
from django.utils import timezone

from .api.contract_register import contract_register, contract_register_detail, contract_order_binding
from .api.opportunity_workflow import opportunity_workflow
from .api.order_execution import order_execution
from .api.sales_records import handle_local_sales_resource, _workflow_in_progress_order_ids
from .models import (
    ContractRegister, OpportunityWorkflow, SalesOrderRecord, SalesOrderLine,
    SalesInvoiceRecord, SalesInvoiceAllocation, SalesPaymentRecord, SalesPaymentAllocation,
)
from .services.opportunity_bindings import annotate_contract_bindings


class OrderExecutionTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.enterContext(patch("production_order_new_api.api.contract_register.get_request_app_permission", return_value="user"))
        self.enterContext(patch("production_order_new_api.api.opportunity_contracts.get_crm_opportunity", return_value={"item": {
            "id": "OPP-1", "name": "设备订单", "customerId": "C-1", "customerName": "学校",
        }}))
        self.order = None

    def call(self, view, method="GET", data=None, user="sales", roles=("sales",), actor=None, **kwargs):
        request = self.factory.get("/") if method == "GET" else getattr(self.factory, method.lower())("/", json.dumps(data or {}), content_type="application/json")
        request.auth_user_id = user; request.auth_user_name = user
        request.auth_actor_user_id = actor or user; request.auth_actor_name = actor or user
        request.auth_is_proxy = bool(actor and actor != user)
        request.auth_token_claims = {"businessRoles": list(roles)}
        response = view(request, **kwargs)
        return response.status_code, json.loads(response.content)

    def convert(self, **payload):
        status, result = self.call(opportunity_workflow, "PUT", {"action": "create_order", "updatedAt": "", **payload}, opportunity_id="OPP-1")
        if status == 200:
            self.order = SalesOrderRecord.objects.get(pk=result["item"]["order"]["id"])
        return status, result

    def execute(self, action, **payload):
        self.order.refresh_from_db()
        return self.call(order_execution, "PUT", {"action": action, "updatedAt": self.order.updated_at.isoformat(), **payload}, order_id=self.order.pk)

    def contract(self, **payload):
        # These execution tests start after the order's historical review.
        self.order.refresh_from_db()
        if not self.order.locked_at:
            self.order.locked_at = timezone.now()
            self.order.save(update_fields=["locked_at"])
        data = {"contractNo": f"HT-{ContractRegister.objects.count() + 1}", "name": "设备合同", "contractType": "sales", "status": "signed", "signingDate": "2026-11-16", "partyA": "学校", "partyB": "供应商", "amount": "100", "orderId": str(self.order.pk), **payload}
        return self.call(contract_register, "POST", data)

    def business(self, method, resource, data=None):
        return self.call(handle_local_sales_resource, method, data, roles=("sales", "handler") if method == "PUT" and resource.startswith("contracts/") else ("sales",), resource=resource)

    def finance(self, resource="payment-records", amount="100"):
        return self.business("POST", resource, {"customerId": "C-1", "customerName": "学校", "companyEntityId": "ENTITY-1", "companyName": "供应商", "paymentMethod": "银行转账", "paymentDate": "2026-11-16", "invoiceType": "增值税专用发票", "contractItems": [{"contractId": str(self.order.pk), "amount": amount}]})

    def formal(self):
        self.assertEqual(self.convert()[0], 200)
        self.assertEqual(self.contract()[0], 200)
        self.assertEqual(self.execute("confirm")[0], 200)

    def test_read_does_not_create_and_retries_return_same_order_with_actor_audit(self):
        result = self.call(opportunity_workflow, opportunity_id="OPP-1")[1]["item"]
        self.assertTrue(result["orderCentric"])
        self.assertFalse(result["orderLinked"])
        self.assertEqual(SalesOrderRecord.objects.count(), 0)
        first = self.call(opportunity_workflow, "PUT", {"action": "create_order"}, actor="operator", opportunity_id="OPP-1")
        self.assertEqual(first[0], 200, first)
        order = SalesOrderRecord.objects.get()
        self.assertEqual(order.created_by_id, "operator")
        self.assertEqual(order.owner_user_id, "sales")
        self.assertEqual(order.crm_customer_id, "C-1")
        self.assertTrue(order.business_no.startswith("DD-"))
        second = self.convert(updatedAt="stale")
        self.assertEqual(second[1]["item"]["order"]["id"], str(order.pk))
        self.assertEqual(SalesOrderRecord.objects.count(), 1)
        self.assertEqual(OpportunityWorkflow.objects.get().events.count(), 1)

    def test_conversion_reuses_existing_order_and_keeps_legacy_finance(self):
        existing = SalesOrderRecord.objects.create(crm_opportunity_id="OPP-1", owner_user_id="sales", contract_amount=123)
        payment = SalesPaymentRecord.objects.create(total_amount=20)
        SalesPaymentAllocation.objects.create(payment=payment, order=existing, amount=20)
        self.assertEqual(self.convert()[1]["item"]["order"]["id"], str(existing.pk))
        self.assertEqual(self.order.contract_amount, 123)
        self.assertFalse(self.order.contract_register_mode)
        self.assertEqual(payment.allocations.get().order_id, existing.pk)

    def test_invalid_bind_and_other_owners_do_not_create_or_link_orders(self):
        self.assertEqual(self.convert(action="bind_order")[0], 400)
        self.assertEqual(self.convert(orderId="bad-uuid")[0], 400)
        self.assertFalse(OpportunityWorkflow.objects.exists())
        foreign = SalesOrderRecord.objects.create(owner_user_id="other")
        self.assertEqual(self.convert(action="bind_order", orderId=str(foreign.pk))[0], 404)
        foreign.crm_opportunity_id = "OPP-1"; foreign.save()
        self.assertEqual(self.convert()[0], 403)
        self.assertFalse(OpportunityWorkflow.objects.exists())

    def test_explicit_binding_checks_source_and_preserves_order_number(self):
        existing = SalesOrderRecord.objects.create(owner_user_id="sales", crm_opportunity_id="OPP-2")
        self.assertEqual(self.convert(action="bind_order", orderId=str(existing.pk))[0], 409)
        existing.crm_opportunity_id = ""; existing.save()
        self.assertEqual(self.convert(action="bind_order", orderId=str(existing.pk))[0], 200)
        self.assertEqual(self.order.business_no, existing.business_no)
        another = SalesOrderRecord.objects.create(owner_user_id="sales")
        self.assertEqual(self.convert(action="bind_order", orderId=str(another.pk))[0], 409)

    def test_unique_opportunity_enforced_but_blank_sources_allowed(self):
        self.convert()
        with self.assertRaises(IntegrityError), transaction.atomic():
            SalesOrderRecord.objects.create(crm_opportunity_id="OPP-1")
        SalesOrderRecord.objects.create(); SalesOrderRecord.objects.create()

    def test_hidden_contracts_are_not_adopted_or_disclosed_by_conversion(self):
        hidden = ContractRegister.objects.create(contract_no="PRIVATE", owner_user_id="other", crm_opportunity_id="OPP-1", status="signed", amount=500)
        self.convert()
        hidden.refresh_from_db()
        self.assertIsNone(hidden.order_id)
        status, result = self.call(order_execution, order_id=self.order.pk)
        self.assertEqual(status, 200)
        self.assertEqual(result["item"]["contracts"], [])
        self.assertEqual(self.execute("confirm")[0], 400)
        self.assertEqual(self.call(order_execution, user="other", order_id=self.order.pk)[0], 404)
        self.assertEqual(self.call(order_execution, "PUT", {"action": "confirm"}, roles=("finance",), order_id=self.order.pk)[0], 403)

    def test_only_signed_revenue_base_confirms_and_confirmation_keeps_identity(self):
        self.convert(); identity = (self.order.pk, self.order.business_no)
        for fields in ({"status": "draft"}, {"contractType": "purchase"}, {"orderEffect": "reference"}):
            self.assertEqual(self.contract(**fields)[0], 200)
            self.assertEqual(self.execute("confirm")[0], 400)
        self.assertEqual(self.contract()[0], 200)
        self.assertEqual(self.execute("confirm")[0], 200)
        self.order.refresh_from_db()
        self.assertEqual((self.order.pk, self.order.business_no), identity)
        self.assertEqual(self.order.contract_amount, 100)
        self.assertIsNone(self.order.archived_at)

    def test_contracts_sum_deltas_not_agreement_face_value(self):
        self.formal()
        self.assertEqual(self.contract(orderEffect="adjustment", amount="120", adjustmentAmount="20")[0], 200)
        self.assertEqual(self.contract(orderEffect="adjustment", amount="110", adjustmentAmount="-10")[0], 200)
        self.assertEqual(self.contract(orderEffect="reference", amount="110")[0], 200)
        self.order.refresh_from_db(); self.assertEqual(self.order.contract_amount, 110)
        self.assertEqual(self.contract(partyA="其他客户")[0], 400)
        self.assertEqual(ContractRegister.objects.count(), 4)
        self.assertEqual(self.contract(orderEffect="adjustment", adjustmentAmount="-111")[0], 409)
        self.order.refresh_from_db(); self.assertEqual(self.order.contract_amount, 110)

    def test_amount_reduction_below_pending_invoices_or_receipts_rolls_back(self):
        self.formal()
        self.assertEqual(self.finance("invoice-applications", "80")[0], 201)
        self.assertEqual(self.contract(orderEffect="adjustment", adjustmentAmount="-21")[0], 409)
        self.assertEqual(self.finance(amount="90")[0], 201)
        self.assertEqual(self.contract(orderEffect="adjustment", adjustmentAmount="-11")[0], 409)
        self.order.refresh_from_db(); self.assertEqual(self.order.contract_amount, 100)
        self.assertEqual(ContractRegister.objects.count(), 1)
        record = ContractRegister.objects.get()
        self.assertEqual(self.call(contract_register_detail, "DELETE", {"updatedAt": record.updated_at.isoformat()}, record_id=record.pk)[0], 409)
        record.refresh_from_db(); self.assertIsNone(record.deleted_at)

    def test_contract_unlink_persists_and_stale_or_malformed_requests_are_safe(self):
        self.convert(); _, created = self.contract(status="draft")
        row = created["item"]
        self.assertEqual(self.call(contract_order_binding, "PUT", {"orderId": "bad", "updatedAt": row["updatedAt"]}, record_id=row["id"])[0], 400)
        self.assertEqual(self.call(contract_register_detail, "PUT", {**row, "orderId": "bad"}, record_id=row["id"])[0], 400)
        status, unbound = self.call(contract_order_binding, "PUT", {"orderId": "", "updatedAt": row["updatedAt"]}, record_id=row["id"])
        self.assertEqual(status, 200)
        self.assertEqual(self.call(contract_register_detail, "PUT", row, record_id=row["id"])[0], 409)
        payload = {**unbound["item"], "notes": "普通编辑"}; payload.pop("orderId")
        self.assertEqual(self.call(contract_register_detail, "PUT", payload, record_id=row["id"])[0], 200)
        self.assertIsNone(ContractRegister.objects.get(pk=row["id"]).order_id)

    def test_invalid_crm_reference_does_not_partially_switch_legacy_order_mode(self):
        self.order = SalesOrderRecord.objects.create(owner_user_id="sales", contract_amount=999, locked_at=timezone.now())
        with patch("production_order_new_api.api.contract_register.get_crm_opportunity", return_value={"item": {"id": "wrong"}}):
            self.assertEqual(self.contract(opportunityId="UNKNOWN")[0], 400)
        self.order.refresh_from_db()
        self.assertFalse(self.order.contract_register_mode)
        self.assertEqual(self.order.contract_amount, 999)
        self.assertFalse(ContractRegister.objects.exists())

    def test_editing_historical_contract_notes_keeps_legacy_pricing(self):
        self.order = SalesOrderRecord.objects.create(owner_user_id="sales", contract_amount=999, locked_at=timezone.now())
        record = ContractRegister.objects.create(order=self.order, contract_no="OLD", name="历史合同", owner_user_id="sales", party_a="学校", party_b="供应商", amount=100)
        row = self.call(contract_register_detail, record_id=record.pk)[1]["item"]
        status, result = self.call(contract_register_detail, "PUT", {**row, "notes": "补备注"}, record_id=record.pk)
        self.assertEqual(status, 200, result)
        self.order.refresh_from_db()
        self.assertFalse(self.order.contract_register_mode)
        self.assertEqual(self.order.contract_amount, 999)

    def test_payments_and_invoices_precede_shipping_and_production_independently(self):
        self.formal()
        self.assertEqual(self.finance()[0], 201)
        self.assertEqual(self.finance("invoice-applications")[0], 201)
        status, result = self.execute("production", productionStatus="producing")
        self.assertEqual(status, 200)
        business = result["item"]["business"]
        self.assertEqual(business["paymentCompletedAmount"], 100)
        self.assertEqual(business["invoicePendingAmount"], 100)
        self.assertEqual(business["invoiceCompletedAmount"], 0)
        self.assertEqual(business["shipmentCount"], 0)
        overview = _workflow_in_progress_order_ids(None)
        self.assertIn(self.order.pk, overview["production"])
        self.assertIn(self.order.pk, overview["invoice"])
        self.assertNotIn(self.order.pk, overview["contract"])
        self.assertEqual(self.execute("complete")[0], 409)
        self.assertEqual(self.business("PUT", f"contracts/{self.order.pk}", {"action": "archive_contract", "updatedAt": result["item"]["updatedAt"]})[0], 200)
        self.order.refresh_from_db(); self.assertEqual(self.order.lifecycle, "confirmed")
        self.assertIsNotNone(self.order.archived_at)

    def test_cancel_reopen_reason_and_stale_versions(self):
        self.convert()
        self.assertEqual(self.execute("cancel")[0], 400)
        self.assertEqual(self.execute("production", productionStatus="producing")[0], 200)
        status, cancelled = self.execute("cancel", reason="客户暂缓")
        self.assertEqual(status, 200)
        self.assertEqual(self.contract()[0], 409)
        self.assertEqual(self.finance()[0], 409)
        self.assertEqual(self.execute("production", productionStatus="preparing")[0], 409)
        self.assertEqual(self.execute("reopen", updatedAt="stale", reason="客户恢复")[0], 409)
        self.assertEqual(self.execute("reopen", reason="客户恢复")[0], 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.lifecycle, "preorder")
        self.assertEqual([row["action"] for row in self.order.execution_history], ["production", "cancel", "reopen"])
        self.assertIsNone(self.order.archived_at)

    def test_complete_requires_actual_delivery_invoice_payment_and_blocks_corrections_until_reopened(self):
        self.formal()
        SalesOrderLine.objects.create(order=self.order, crm_product_line_id="P-1", product_name="设备", quantity=2, unit_price=50, amount=100)
        self.assertEqual(self.finance()[0], 201)
        invoice = SalesInvoiceRecord.objects.create(status="已开票", total_amount=100)
        SalesInvoiceAllocation.objects.create(invoice=invoice, order=self.order, amount=100)
        self.assertEqual(self.execute("production", productionStatus="completed")[0], 200)
        self.assertEqual(self.execute("complete")[0], 409)
        detail = self.business("GET", f"contracts/{self.order.pk}")[1]["item"]
        shipment_data = {"contractId": str(self.order.pk), "shipmentDate": "2026-11-16", "items": [{"splitProductLineId": detail["shipmentProducts"][0]["splitProductLineId"], "quantity": 2}]}
        status, shipment = self.business("POST", "shipments", shipment_data)
        self.assertEqual(status, 201, shipment)
        with patch("production_order_new_api.api.sales_records._company_reference", return_value=("ENTITY-1", "供应商", {})):
            status, rejected = self.business("PUT", f"contracts/{self.order.pk}", {
                "name": self.order.project_name, "customerId": "C-1", "companyEntityId": "ENTITY-1",
                "contractNo": "HT-ORDER-1",
                "contractDetails": {"productLines": [{"id": "P-1", "productName": "设备", "unit": "台", "quantity": 1, "salePrice": 50, "taxRate": 13}]},
            })
        self.assertEqual(status, 409, rejected)
        self.assertEqual(SalesOrderLine.objects.get(order=self.order).quantity, 2)
        self.assertEqual(self.execute("complete")[0], 200)
        self.order.refresh_from_db(); self.assertIsNone(self.order.archived_at)
        payment = SalesPaymentRecord.objects.get()
        self.assertEqual(self.business("PUT", f"payment-records/{payment.pk}", {"status": "已作废", "updatedAt": payment.updated_at.isoformat()})[0], 409)
        self.assertEqual(self.business("DELETE", f"shipments/{shipment['item']['id']}")[0], 409)
        self.assertEqual(self.execute("reopen", reason="核对物流记录")[0], 200)
        self.assertEqual(self.business("DELETE", f"shipments/{shipment['item']['id']}")[0], 200)

    def test_verified_order_basics_reject_changes_to_amount_source_and_products(self):
        self.formal()
        SalesOrderLine.objects.create(
            order=self.order, crm_product_line_id="P-1", crm_product_id="CAT-OLD",
            product_name="原设备", quantity=2, unit_price=50, amount=100, kingdee_code="KD-OLD",
        )
        fields = ("project_name", "crm_opportunity_id", "crm_opportunity_snapshot", "contract_amount", "order_no", "details", "updated_at")
        original = SalesOrderRecord.objects.filter(pk=self.order.pk).values(*fields).get()
        with patch("production_order_new_api.api.sales_records._company_reference", return_value=("ENTITY-1", "供应商", {"id": "ENTITY-1"})):
            status, result = self.business("PUT", f"contracts/{self.order.pk}", {
                "name": "订单的新名称", "customerId": "C-1", "companyEntityId": "ENTITY-1",
                "contractNo": "HT-ORDER-1",
                "contractDetails": {"productLines": [{"id": "P-1", "productId": "CAT-1", "productName": "设备", "unit": "台", "quantity": 3, "salePrice": 200, "taxRate": 13, "kingdeeCode": "KD-1"}], "delivery": {"address": "测试路"}},
            })
        self.assertEqual(status, 409, result)
        self.assertEqual(result["code"], "ORDER_REVIEW_LOCKED")
        self.assertEqual(SalesOrderRecord.objects.filter(pk=self.order.pk).values(*fields).get(), original)
        line = SalesOrderLine.objects.get(order=self.order)
        self.assertEqual(line.product_name, "原设备")
        self.assertEqual(line.quantity, 2)
        self.assertEqual(line.unit_price, 50)
        self.assertEqual(line.kingdee_code, "KD-OLD")
        self.assertEqual(line.crm_product_id, "CAT-OLD")

    def test_old_manual_formal_phase_is_not_reported_as_real_order(self):
        OpportunityWorkflow.objects.create(crm_opportunity_id="OLD", stage="formal_order")
        rows = annotate_contract_bindings([{"id": "OLD"}])
        self.assertFalse(rows[0]["localOrderLinked"])
