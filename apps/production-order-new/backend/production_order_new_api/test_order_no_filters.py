"""Focused regression tests for exact order-detail collection filters."""

import json
from decimal import Decimal
from unittest.mock import patch

from django.test import RequestFactory, TestCase
from django.utils import timezone

from .api.finance import bonuses, finance_tasks, receipts_collection
from .api.shipping import shipment_orders_collection, shipments_collection
from .models import (
    BonusSettlement,
    BonusSettlementItem,
    FinanceTask,
    FinanceTaskItem,
    PaymentAllocation,
    PaymentReceipt,
    ProductionOrder,
    Shipment,
    ShipmentItem,
)


class ExactOrderNumberFilterTests(TestCase):
    target_order_no = "ORDER-FILTER-01"
    other_order_no = "ORDER-FILTER-010"

    def setUp(self):
        self.factory = RequestFactory()
        self.target_order = self._order(self.target_order_no)
        self.other_order = self._order(self.other_order_no)

    @staticmethod
    def _order(order_no):
        return ProductionOrder.objects.create(
            order_no=order_no,
            title=f"测试订单 {order_no}",
            customer="同一客户",
            order_type=ProductionOrder.TYPE_INTERNAL,
            stage=ProductionOrder.STAGE_RUNNING,
            current_step=ProductionOrder.STEP_SHIPPING,
        )

    def _request(self, path):
        request = self.factory.get(path)
        request.auth_user_id = "order-filter-manager"
        request.auth_user_name = "订单筛选管理员"
        request.auth_actor_user_id = "order-filter-manager"
        request.auth_actor_name = "订单筛选管理员"
        return request

    @staticmethod
    def _payload(response):
        return json.loads(response.content.decode("utf-8"))

    def _manager_roles(self):
        return (
            patch("production_order_new_api.api.common.resolved_business_roles", return_value={"manager"}),
            patch("production_order_new_api.api.finance.resolved_business_roles", return_value={"manager"}),
            patch("production_order_new_api.api.shipping.resolved_business_roles", return_value={"manager"}),
        )

    def test_shipments_use_exact_order_id_for_list_total_and_statistics(self):
        for index, order in enumerate((self.target_order, self.other_order), start=1):
            shipment = Shipment.objects.create(
                shipment_no=f"SHIP-FILTER-{index}",
                order=order,
                customer=order.customer,
                shipping_address="测试收货地址",
                freight_amount=Decimal(index * 10),
            )
            ShipmentItem.objects.create(
                shipment=shipment,
                product_name="测试产品",
                quantity=Decimal(index),
            )

        common_roles, _finance_roles, shipping_roles = self._manager_roles()
        with common_roles, shipping_roles:
            response = shipments_collection(self._request(
                f"/api/production-order-new/shipments?orderNo={self.target_order_no}",
            ))

        payload = self._payload(response)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["orderNo"] for item in payload["items"]], [self.target_order_no])
        self.assertEqual(payload["total"], 1)
        self.assertEqual(payload["statistics"]["batchCount"], 1)
        self.assertEqual(payload["statistics"]["orderCount"], 1)
        self.assertEqual(payload["statistics"]["totalQuantity"], 1.0)
        self.assertEqual(payload["statistics"]["totalFreight"], 10.0)

    def test_shipment_order_summaries_use_exact_order_number(self):
        common_roles, _finance_roles, shipping_roles = self._manager_roles()
        with common_roles, shipping_roles:
            response = shipment_orders_collection(self._request(
                f"/api/production-order-new/shipment-orders?orderNo={self.target_order_no}",
            ))

        payload = self._payload(response)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["orderNo"] for item in payload["items"]], [self.target_order_no])
        self.assertEqual(payload["total"], 1)

    def test_finance_tasks_scope_rows_nested_items_and_statistics(self):
        target_task = FinanceTask.objects.create(
            task_no="INV-FILTER-TARGET",
            kind="invoice",
            customer="同一客户",
            amount=Decimal("100"),
            requested_at=timezone.now(),
        )
        FinanceTaskItem.objects.create(
            task=target_task,
            order=self.target_order,
            amount=Decimal("100"),
            completed_amount=Decimal("25"),
        )
        other_task = FinanceTask.objects.create(
            task_no="INV-FILTER-OTHER",
            kind="invoice",
            customer="同一客户",
            amount=Decimal("900"),
            requested_at=timezone.now(),
        )
        FinanceTaskItem.objects.create(
            task=other_task,
            order=self.other_order,
            amount=Decimal("900"),
            completed_amount=Decimal("300"),
        )
        mixed_task = FinanceTask.objects.create(
            task_no="INV-FILTER-MIXED",
            kind="invoice",
            customer="同一客户",
            amount=Decimal("100"),
            requested_at=timezone.now(),
        )
        FinanceTaskItem.objects.create(
            task=mixed_task,
            order=self.target_order,
            amount=Decimal("40"),
            completed_amount=Decimal("10"),
        )
        FinanceTaskItem.objects.create(
            task=mixed_task,
            order=self.other_order,
            amount=Decimal("60"),
            completed_amount=Decimal("20"),
        )

        common_roles, finance_roles, _shipping_roles = self._manager_roles()
        with common_roles, finance_roles:
            response = finance_tasks(self._request(
                f"/api/production-order-new/finance/invoice/tasks?orderNo={self.target_order_no}",
            ), "invoice")

        payload = self._payload(response)
        self.assertEqual(response.status_code, 200)
        self.assertEqual({item["taskNo"] for item in payload["items"]}, {
            target_task.task_no,
            mixed_task.task_no,
        })
        self.assertEqual(payload["total"], 2)
        self.assertTrue(all(
            detail["orderNo"] == self.target_order_no
            for item in payload["items"]
            for detail in item["items"]
        ))
        mixed_payload = next(item for item in payload["items"] if item["taskNo"] == mixed_task.task_no)
        self.assertEqual(mixed_payload["amount"], 40.0)
        self.assertEqual(payload["statistics"]["taskCount"], 2)
        self.assertEqual(payload["statistics"]["orderCount"], 1)
        self.assertEqual(payload["statistics"]["requestedAmount"], 140.0)
        self.assertEqual(payload["statistics"]["completedAmount"], 35.0)
        self.assertEqual(len(payload["statistics"]["byCustomer"]), 1)
        self.assertEqual(payload["statistics"]["byCustomer"][0]["requestedAmount"], 140.0)

    def test_bonus_history_hides_unauthorized_rows_and_recalculates_totals(self):
        self.target_order.sales_id = "sales-visible"
        self.target_order.sales = "可见销售"
        self.target_order.save(update_fields=["sales_id", "sales"])
        self.other_order.sales_id = "sales-hidden"
        self.other_order.sales = "隐藏销售"
        self.other_order.customer = "隐藏客户"
        self.other_order.title = "隐藏订单标题"
        self.other_order.save(update_fields=["sales_id", "sales", "customer", "title"])
        settlement = BonusSettlement.objects.create(
            settlement_no="BONUS-MIXED-SCOPE",
            sales="可见销售",
            period_start="2026-01-01",
            period_end="2026-12-31",
            status="settled",
            sales_amount=Decimal("1000"),
            cost_amount=Decimal("400"),
            own_factory_amount=Decimal("300"),
            expense_amount=Decimal("100"),
            total_bonus=Decimal("66"),
        )
        BonusSettlementItem.objects.create(
            settlement=settlement,
            order=self.target_order,
            order_label="可见订单",
            amount=Decimal("100"),
            cost_amount=Decimal("40"),
            own_factory_amount=Decimal("30"),
            expense_amount=Decimal("10"),
            net_profit_amount=Decimal("20"),
            sales_bonus=Decimal("1"),
            own_product_bonus=Decimal("2"),
            net_profit_bonus=Decimal("3"),
        )
        BonusSettlementItem.objects.create(
            settlement=settlement,
            order=self.other_order,
            order_label="隐藏订单",
            amount=Decimal("900"),
            cost_amount=Decimal("360"),
            own_factory_amount=Decimal("270"),
            expense_amount=Decimal("90"),
            net_profit_amount=Decimal("180"),
            sales_bonus=Decimal("10"),
            own_product_bonus=Decimal("20"),
            net_profit_bonus=Decimal("30"),
        )
        request = self._request("/api/production-order-new/bonuses")
        request.auth_user_id = "sales-visible"
        request.auth_user_name = "可见销售"
        request.auth_actor_user_id = "sales-visible"
        request.auth_actor_name = "可见销售"

        with (
            patch("production_order_new_api.api.common.resolved_business_roles", return_value={"sales"}),
            patch("production_order_new_api.api.finance.resolved_business_roles", return_value={"sales"}),
        ):
            response = bonuses(request)

        payload = self._payload(response)
        self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
        self.assertEqual(len(payload["history"]), 1)
        history = payload["history"][0]
        self.assertEqual([row["orderNo"] for row in history["items"]], [self.target_order_no])
        self.assertEqual(history["salesAmount"], 100.0)
        self.assertEqual(history["costAmount"], 40.0)
        self.assertEqual(history["expenseAmount"], 10.0)
        self.assertEqual(history["ownFactoryAmount"], 30.0)
        self.assertEqual(history["totalBonus"], 6.0)
        serialized = json.dumps(payload, ensure_ascii=False)
        self.assertNotIn(self.other_order_no, serialized)
        self.assertNotIn("隐藏客户", serialized)
        self.assertNotIn("隐藏订单标题", serialized)

    def test_receipts_use_exact_allocation_order_and_hide_other_allocations(self):
        mixed_receipt = PaymentReceipt.objects.create(
            receipt_no="RECEIPT-FILTER-MIXED",
            customer="同一客户",
            amount=Decimal("500"),
            allocated_amount=Decimal("300"),
            received_at=timezone.now(),
            status="partial",
        )
        PaymentAllocation.objects.create(
            receipt=mixed_receipt,
            order=self.target_order,
            amount=Decimal("100"),
        )
        PaymentAllocation.objects.create(
            receipt=mixed_receipt,
            order=self.other_order,
            amount=Decimal("200"),
        )
        other_receipt = PaymentReceipt.objects.create(
            receipt_no="RECEIPT-FILTER-OTHER",
            customer="同一客户",
            amount=Decimal("200"),
            allocated_amount=Decimal("200"),
            received_at=timezone.now(),
            status="claimed",
        )
        PaymentAllocation.objects.create(
            receipt=other_receipt,
            order=self.other_order,
            amount=Decimal("200"),
        )

        common_roles, finance_roles, _shipping_roles = self._manager_roles()
        with common_roles, finance_roles:
            response = receipts_collection(self._request(
                f"/api/production-order-new/payment-receipts?orderNo={self.target_order_no}",
            ))

        payload = self._payload(response)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["total"], 1)
        self.assertEqual([item["receiptNo"] for item in payload["items"]], [mixed_receipt.receipt_no])
        self.assertEqual(
            [allocation["orderNo"] for allocation in payload["items"][0]["allocations"]],
            [self.target_order_no],
        )
