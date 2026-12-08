from django.test import TestCase

from decimal import Decimal

from .models import OrderProduct, ProductionOrder
from .services import DomainError
from .services.finance import register_order_expense
from .services.orders import create_order, update_order
from .services.settings import ensure_default_settings


class CrmConstraintTests(TestCase):
    actor = {"actor_id": "crm-constraint-user", "actor_name": "CRM约束测试"}

    def setUp(self):
        ensure_default_settings()

    def _internal_order(self, order_no):
        return create_order({
            "orderNo": order_no,
            "title": "内部需求测试",
            "customer": "伪造外部客户",
            "orderType": "internal",
            "internalAttribute": "内部研发",
            "sales": "测试销售",
            "owner": "测试经办",
            "paymentTerms": "按合同节点付款",
            "products": [{
                "productNo": f"{order_no}-P01",
                "name": "测试产品",
                "quantity": 1,
                "unit": "件",
                "unitPrice": 100,
                "costPrice": 50,
            }],
        }, **self.actor)

    def test_internal_order_customer_is_fixed_at_service_boundary(self):
        order = self._internal_order("CRM-CONSTRAINT-INTERNAL")
        self.assertEqual(order.customer, "内部需求")

        update_order(order.order_no, {"customer": "再次伪造客户"}, **self.actor)
        order.refresh_from_db()
        self.assertEqual(order.customer, "内部需求")

    def test_order_expense_rejects_unbound_external_order(self):
        # This is deliberately a legacy row, so create it at the persistence
        # boundary instead of using the strict new-order service.
        order = ProductionOrder.objects.create(
            order_no="CRM-CONSTRAINT-EXTERNAL",
            title="外部订单测试",
            customer="历史自由文本",
            order_type=ProductionOrder.TYPE_EXTERNAL,
            payment_terms="按合同节点付款",
            total_amount=Decimal("100"),
        )
        OrderProduct.objects.create(
            product_no="CRM-CONSTRAINT-EXTERNAL-P01",
            order=order,
            name="测试产品",
            quantity=Decimal("1"),
            unit="件",
            unit_price=Decimal("100"),
            cost_price=Decimal("50"),
        )
        with self.assertRaises(DomainError) as caught:
            register_order_expense(order.order_no, {
                "category": "运输费用",
                "amount": 10,
                "incurredAt": "2026-08-20T10:00:00+00:00",
            }, **self.actor)
        self.assertEqual(caught.exception.code, "CRM_CUSTOMER_REQUIRED")
