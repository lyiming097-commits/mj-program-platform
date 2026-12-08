from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from .models import OrderProduct, ProductionOrder
from .services import DomainError
from .services.finance import create_finance_task, register_order_expense
from .services.orders import create_order, sync_order_stage, update_order
from .services.settings import ensure_default_settings
from .services.shipping import create_shipment


class ServiceCrmAndStageProjectionTests(TestCase):
    actor = {"actor_id": "service-crm-test", "actor_name": "服务层测试员"}

    def setUp(self):
        ensure_default_settings()

    @staticmethod
    def _customer(customer_id="CRM-SERVICE-001", name="服务测试客户"):
        return {
            "crmCustomerId": customer_id,
            "crmCustomerSnapshot": {
                "source": "crm",
                "id": customer_id,
                "customerId": customer_id,
                "name": name,
            },
        }

    def _external_row(self, order_no="LEGACY-SERVICE-001", *, step="warehouse"):
        order = ProductionOrder.objects.create(
            order_no=order_no,
            title="历史外部订单",
            customer="历史自由文本客户",
            order_type=ProductionOrder.TYPE_EXTERNAL,
            stage=ProductionOrder.STAGE_RUNNING,
            current_step=step,
            payment_terms="款到发货",
            total_amount=Decimal("100"),
        )
        product = OrderProduct.objects.create(
            product_no=f"{order_no}-P01",
            order=order,
            name="历史产品",
            quantity=Decimal("1"),
            unit="件",
            unit_price=Decimal("100"),
            current_step=step,
            step_index=4 if step == "warehouse" else 6,
        )
        return order, product

    def _delivered_order(self, order_no="STAGE-PROJECTION-001"):
        order = ProductionOrder.objects.create(
            order_no=order_no,
            title="收尾投影订单",
            customer="内部需求",
            order_type=ProductionOrder.TYPE_INTERNAL,
            internal_attribute="内部研发",
            stage=ProductionOrder.STAGE_RUNNING,
            current_step=ProductionOrder.STEP_SHIPPING,
            payment_terms="款到发货",
            total_amount=Decimal("100"),
        )
        product = OrderProduct.objects.create(
            product_no=f"{order_no}-P01",
            order=order,
            name="收尾产品",
            quantity=Decimal("1"),
            unit="件",
            unit_price=Decimal("100"),
            current_step="delivered",
            step_index=6,
            delivered_quantity=Decimal("1"),
        )
        return order, product

    def test_external_and_preorder_creation_require_crm_customer(self):
        base = {
            "title": "客户订单",
            "customer": "自由文本客户",
            "paymentTerms": "款到发货",
            "products": [{"name": "产品", "quantity": 1, "unit": "件"}],
        }
        for order_type, order_no in (("external", "CRM-GATE-EXTERNAL"), ("preorder", "CRM-GATE-PREORDER")):
            with self.subTest(order_type=order_type):
                with self.assertRaises(DomainError) as caught:
                    create_order(
                        {**base, "orderNo": order_no, "orderType": order_type},
                        **self.actor,
                    )
                self.assertEqual(caught.exception.code, "CRM_CUSTOMER_REQUIRED")

    def test_crm_bound_external_order_uses_snapshot_name(self):
        order = create_order(
            {
                "orderNo": "CRM-GATE-BOUND",
                "title": "订单标题",
                "customer": "伪造名称",
                "orderType": "external",
                "paymentTerms": "款到发货",
                **self._customer(name="CRM权威名称"),
                "products": [{"name": "产品", "quantity": 1, "unit": "件"}],
            },
            **self.actor,
        )
        self.assertEqual(order.customer, "CRM权威名称")
        self.assertEqual(order.crm_customer_id, "CRM-SERVICE-001")

    def test_bound_external_order_rejects_free_text_customer_update(self):
        order = create_order(
            {
                "orderNo": "CRM-UPDATE-FREE-TEXT",
                "title": "客户订单",
                "customer": "伪造名称",
                "orderType": "external",
                "paymentTerms": "款到发货",
                **self._customer(name="CRM原始名称"),
                "products": [{"name": "产品", "quantity": 1, "unit": "件"}],
            },
            **self.actor,
        )
        with self.assertRaises(DomainError) as caught:
            update_order(order.order_no, {"customer": "浏览器伪造名称"}, **self.actor)
        self.assertEqual(caught.exception.code, "CRM_CUSTOMER_REQUIRED")
        order.refresh_from_db()
        self.assertEqual(order.customer, "CRM原始名称")

    def test_bound_external_order_update_uses_same_crm_snapshot_name(self):
        order = create_order(
            {
                "orderNo": "CRM-UPDATE-SNAPSHOT",
                "title": "客户订单",
                "customer": "伪造名称",
                "orderType": "external",
                "paymentTerms": "款到发货",
                **self._customer(name="CRM原始名称"),
                "products": [{"name": "产品", "quantity": 1, "unit": "件"}],
            },
            **self.actor,
        )
        update_order(
            order.order_no,
            {
                "customer": "浏览器伪造名称",
                "crmCustomerId": "CRM-SERVICE-001",
                "crmCustomerSnapshot": {
                    "source": "crm",
                    "id": "CRM-SERVICE-001",
                    "customerId": "CRM-SERVICE-001",
                    "name": "CRM更新后的权威名称",
                },
            },
            **self.actor,
        )
        order.refresh_from_db()
        self.assertEqual(order.customer, "CRM更新后的权威名称")
        self.assertEqual(order.crm_customer_id, "CRM-SERVICE-001")
        self.assertEqual(order.crm_customer_snapshot["name"], "CRM更新后的权威名称")

    def test_contract_stage_legacy_external_order_keeps_free_text_compatibility(self):
        order = ProductionOrder.objects.create(
            order_no="CRM-UPDATE-LEGACY-CONTRACT",
            title="历史合同订单",
            customer="历史客户名称",
            order_type=ProductionOrder.TYPE_EXTERNAL,
            stage=ProductionOrder.STAGE_CONTRACT,
            current_step=ProductionOrder.STEP_CONTRACT,
            payment_terms="款到发货",
            total_amount=Decimal("100"),
        )
        update_order(order.order_no, {"customer": "历史客户更正名称"}, **self.actor)
        order.refresh_from_db()
        self.assertEqual(order.customer, "历史客户更正名称")
        self.assertEqual(order.crm_customer_id, "")

    def test_contract_stage_legacy_external_order_allows_unbound_order_expense(self):
        order = ProductionOrder.objects.create(
            order_no="CRM-EXPENSE-LEGACY-CONTRACT",
            title="历史合同费用订单",
            customer="历史客户名称",
            order_type=ProductionOrder.TYPE_EXTERNAL,
            stage=ProductionOrder.STAGE_CONTRACT,
            current_step=ProductionOrder.STEP_CONTRACT,
            payment_terms="款到发货",
            total_amount=Decimal("100"),
        )
        product = OrderProduct.objects.create(
            product_no="CRM-EXPENSE-LEGACY-CONTRACT-P01",
            order=order,
            name="历史产品",
            quantity=Decimal("1"),
            unit="件",
            unit_price=Decimal("100"),
            cost_price=Decimal("50"),
        )
        expense = register_order_expense(
            order.order_no,
            {
                "category": "运输费用",
                "subject": "物流运费",
                "productNo": product.product_no,
                "amount": 10,
                "incurredAt": "2026-08-20T10:00:00+00:00",
            },
            **self.actor,
        )
        self.assertEqual(expense.customer, order.customer)
        self.assertEqual(expense.crm_customer_id, "")
        self.assertEqual(expense.allocations.get().order_id, order.order_no)

    def test_finance_task_rejects_new_work_on_unbound_external_order(self):
        order, product = self._external_row("CRM-GATE-FINANCE")
        with self.assertRaises(DomainError) as caught:
            create_finance_task(
                "invoice",
                {
                    "items": [{
                        "orderNo": order.order_no,
                        "productNo": product.product_no,
                        "amount": 10,
                    }],
                },
                **self.actor,
            )
        self.assertEqual(caught.exception.code, "CRM_CUSTOMER_REQUIRED")

    def test_shipment_rejects_new_work_on_unbound_external_order(self):
        order, product = self._external_row("CRM-GATE-SHIPMENT")
        with self.assertRaises(DomainError) as caught:
            create_shipment(
                {
                    "kind": "order",
                    "orderNo": order.order_no,
                    "shippingAddress": "收货地址",
                    "items": [{"productNo": product.product_no, "quantity": 1}],
                },
                **self.actor,
            )
        self.assertEqual(caught.exception.code, "CRM_CUSTOMER_REQUIRED")

    def test_sync_order_stage_projects_every_closing_gate(self):
        order, product = self._delivered_order()

        sync_order_stage(order)
        order.refresh_from_db()
        self.assertEqual(order.stage, ProductionOrder.STAGE_CLOSING)
        self.assertEqual(order.current_step, ProductionOrder.STEP_INVOICE)
        self.assertFalse(order.extra["closureChecklist"]["invoiceComplete"])

        order.invoice_status = "已开票"
        order.save(update_fields=["invoice_status", "updated_at"])
        sync_order_stage(order)
        order.refresh_from_db()
        self.assertEqual(order.current_step, ProductionOrder.STEP_PAYMENT)

        order.payment_status = "全款已收"
        order.save(update_fields=["payment_status", "updated_at"])
        sync_order_stage(order)
        order.refresh_from_db()
        self.assertEqual(order.current_step, ProductionOrder.STEP_EXPENSE)

        order.expenses_confirmed_at = timezone.now()
        order.save(update_fields=["expenses_confirmed_at", "updated_at"])
        sync_order_stage(order)
        order.refresh_from_db()
        self.assertEqual(order.current_step, ProductionOrder.STEP_ARCHIVE)
        self.assertFalse(order.extra["closureChecklist"]["archiveEvidenceComplete"])

        order.archive_evidence = {
            key: f"{key}.pdf"
            for key in ("contract", "inspection", "logistics", "invoice", "payment", "acceptance")
        }
        order.save(update_fields=["archive_evidence", "updated_at"])
        sync_order_stage(order)
        order.refresh_from_db()
        self.assertEqual(order.current_step, ProductionOrder.STEP_ARCHIVE)
        self.assertTrue(order.extra["closureChecklist"]["archiveEvidenceComplete"])
