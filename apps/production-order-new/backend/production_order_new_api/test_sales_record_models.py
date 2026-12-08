from datetime import date
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from .models import (
    ProductionOrder,
    SalesExpenseAllocation,
    SalesExpenseRecord,
    SalesInvoiceAllocation,
    SalesInvoiceRecord,
    SalesOrderLine,
    SalesOrderRecord,
    SalesPaymentAllocation,
    SalesPaymentRecord,
    SalesRecordAttachment,
    SalesShipmentLine,
    SalesShipmentRecord,
)


class SalesRecordPersistenceTests(TestCase):
    def create_order(self, **overrides):
        values = {
            "order_no": "SO-2026-001",
            "project_name": "智慧教室项目",
            "customer_name": "测试学校",
            "crm_opportunity_id": "CRM-OPP-1",
            "crm_opportunity_snapshot": {"name": "一期商机"},
            "crm_customer_id": "CRM-CUSTOMER-1",
            "crm_customer_snapshot": {"name": "测试学校", "taxNo": "9133"},
            "crm_company_entity_id": "CRM-ENTITY-1",
            "crm_company_entity_snapshot": {"name": "迈杰教育", "bank": "测试银行"},
            "contract_amount": Decimal("120000.00"),
        }
        values.update(overrides)
        return SalesOrderRecord.objects.create(**values)

    def test_sales_order_domain_is_isolated_from_legacy_order_tables(self):
        legacy = ProductionOrder.objects.create(
            order_no="SO-2026-001",
            title="旧订单",
            customer="旧客户",
        )
        order = self.create_order()
        SalesOrderLine.objects.create(
            order=order,
            crm_product_line_id="CRM-LINE-1",
            crm_product_id="CRM-PRODUCT-1",
            kingdee_code="KD-001",
            product_name="教师讲台",
            quantity=Decimal("2.000"),
            unit_price=Decimal("60000.00"),
            amount=Decimal("120000.00"),
        )

        fetched = SalesOrderRecord.objects.prefetch_related("lines").get(pk=order.pk)
        self.assertEqual(legacy.order_no, fetched.order_no)
        self.assertNotEqual(ProductionOrder._meta.db_table, SalesOrderRecord._meta.db_table)
        self.assertEqual(fetched.crm_customer_snapshot["taxNo"], "9133")
        self.assertEqual(fetched.crm_opportunity_snapshot["name"], "一期商机")
        self.assertEqual(fetched.crm_company_entity_snapshot["bank"], "测试银行")
        self.assertEqual(fetched.lines.get().kingdee_code, "KD-001")

    def test_operational_ledgers_keep_relations_and_snapshots_locally(self):
        order = self.create_order()
        line = SalesOrderLine.objects.create(
            order=order,
            crm_product_line_id="CRM-LINE-1",
            crm_product_id="CRM-PRODUCT-1",
            product_name="教师讲台",
            quantity=Decimal("2.000"),
        )
        shipment = SalesShipmentRecord.objects.create(
            order=order,
            shipment_date=date(2026, 9, 2),
            tracking_no="SF001",
        )
        SalesShipmentLine.objects.create(
            shipment=shipment,
            crm_product_line_id="SPLIT-LINE-1",
            crm_product_id="CRM-PRODUCT-1",
            source_contract_line_id="CRM-LINE-1",
            product_name="教师讲台",
            order_quantity_snapshot=Decimal("2.000"),
            shipped_quantity=Decimal("1.000"),
        )
        invoice = SalesInvoiceRecord.objects.create(
            crm_customer_id=order.crm_customer_id,
            crm_customer_snapshot=order.crm_customer_snapshot,
            customer_name=order.customer_name,
            crm_company_entity_id=order.crm_company_entity_id,
            crm_company_entity_snapshot=order.crm_company_entity_snapshot,
            total_amount=Decimal("60000.00"),
        )
        SalesInvoiceAllocation.objects.create(
            invoice=invoice,
            order=order,
            order_no_snapshot=order.order_no,
            project_name_snapshot=order.project_name,
            amount=Decimal("60000.00"),
        )
        payment = SalesPaymentRecord.objects.create(
            crm_customer_id=order.crm_customer_id,
            crm_customer_snapshot=order.crm_customer_snapshot,
            customer_name=order.customer_name,
            total_amount=Decimal("30000.00"),
            payment_date=date(2026, 9, 2),
        )
        SalesPaymentAllocation.objects.create(
            payment=payment,
            order=order,
            order_no_snapshot=order.order_no,
            project_name_snapshot=order.project_name,
            amount=Decimal("30000.00"),
        )
        expense = SalesExpenseRecord.objects.create(
            name="项目差旅费",
            expense_date=date(2026, 9, 2),
            total_amount=Decimal("3000.00"),
        )
        SalesExpenseAllocation.objects.create(
            expense=expense,
            target_level=SalesExpenseAllocation.TARGET_ORDER,
            salesperson_user_id="CRM-USER-1",
            salesperson_name="销售经理",
            crm_customer_id=order.crm_customer_id,
            crm_customer_snapshot=order.crm_customer_snapshot,
            customer_name=order.customer_name,
            order=order,
            order_no_snapshot=order.order_no,
            project_name_snapshot=order.project_name,
            amount=Decimal("3000.00"),
        )
        SalesRecordAttachment.objects.create(
            owner_type=SalesRecordAttachment.OWNER_SHIPMENT,
            shipment=shipment,
            name="发货单.pdf",
            storage_key="shipments/SHIP-001/delivery.pdf",
            content_type="application/pdf",
            size=128,
            sha256="a" * 64,
        )
        SalesRecordAttachment.objects.create(
            owner_type=SalesRecordAttachment.OWNER_ORDER,
            order=order,
            name="销售合同.pdf",
            storage_key="orders/SO-2026-001/contract.pdf",
        )
        SalesRecordAttachment.objects.create(
            owner_type=SalesRecordAttachment.OWNER_INVOICE,
            invoice=invoice,
            name="发票.pdf",
            storage_key="invoices/INV-APP-001/invoice.pdf",
        )
        SalesRecordAttachment.objects.create(
            owner_type=SalesRecordAttachment.OWNER_PAYMENT,
            payment=payment,
            name="银行回单.pdf",
            storage_key="payments/PAY-001/receipt.pdf",
        )
        SalesRecordAttachment.objects.create(
            owner_type=SalesRecordAttachment.OWNER_EXPENSE,
            expense=expense,
            name="费用凭证.pdf",
            storage_key="expenses/EXP-001/voucher.pdf",
        )

        order.deleted_at = timezone.now()
        order.save(update_fields=["deleted_at", "updated_at"])

        self.assertEqual(shipment.lines.get().source_contract_line_id, line.crm_product_line_id)
        self.assertEqual(invoice.allocations.get().order_no_snapshot, "SO-2026-001")
        self.assertEqual(payment.allocations.get().project_name_snapshot, "智慧教室项目")
        self.assertEqual(expense.allocations.get().project_name_snapshot, "智慧教室项目")
        self.assertEqual(expense.allocations.get().crm_customer_id, "CRM-CUSTOMER-1")
        self.assertEqual(expense.allocations.get().salesperson_name, "销售经理")
        self.assertEqual(shipment.stored_attachments.get().sha256, "a" * 64)
        self.assertEqual(SalesRecordAttachment.objects.count(), 5)

    def test_conditional_order_and_finance_numbers_reject_real_duplicates(self):
        SalesOrderRecord.objects.create(order_no="")
        SalesOrderRecord.objects.create(order_no="")
        self.create_order()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.create_order()
        self.create_order(order_no="SO-2026-002", crm_opportunity_id="CRM-OPP-2")

        SalesInvoiceRecord.objects.create(invoice_number="INV-001")
        with self.assertRaises(IntegrityError), transaction.atomic():
            SalesInvoiceRecord.objects.create(invoice_number="INV-001")
        SalesInvoiceRecord.objects.create(
            invoice_number="INV-001",
            status=SalesInvoiceRecord.STATUS_VOID,
        )

    def test_allocation_and_attachment_shapes_are_enforced_by_database(self):
        order = self.create_order()
        invoice = SalesInvoiceRecord.objects.create()
        with self.assertRaises(IntegrityError), transaction.atomic():
            SalesInvoiceAllocation.objects.create(
                invoice=invoice,
                amount=Decimal("1.00"),
            )

        expense = SalesExpenseRecord.objects.create(
            name="测试费用",
            expense_date=date(2026, 9, 2),
            total_amount=Decimal("100.00"),
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            SalesExpenseAllocation.objects.create(
                expense=expense,
                target_level=SalesExpenseAllocation.TARGET_CUSTOMER,
                amount=Decimal("100.00"),
            )

        payment = SalesPaymentRecord.objects.create()
        with self.assertRaises(IntegrityError), transaction.atomic():
            SalesRecordAttachment.objects.create(
                owner_type=SalesRecordAttachment.OWNER_ORDER,
                order=order,
                payment=payment,
                name="非法附件.pdf",
            )

    def test_money_and_quantity_shapes_are_enforced_by_database(self):
        order = self.create_order()
        with self.assertRaises(IntegrityError), transaction.atomic():
            SalesOrderRecord.objects.create(contract_amount=Decimal("-0.01"))
        with self.assertRaises(IntegrityError), transaction.atomic():
            SalesOrderLine.objects.create(
                order=order,
                quantity=Decimal("1.000"),
                unit_price=Decimal("-0.01"),
            )

        shipment = SalesShipmentRecord.objects.create(order=order, shipment_date=date(2026, 9, 2))
        with self.assertRaises(IntegrityError), transaction.atomic():
            SalesShipmentLine.objects.create(
                shipment=shipment,
                shipped_quantity=Decimal("0.000"),
            )

        invoice = SalesInvoiceRecord.objects.create()
        with self.assertRaises(IntegrityError), transaction.atomic():
            SalesInvoiceAllocation.objects.create(
                invoice=invoice,
                order=order,
                amount=Decimal("0.00"),
            )

        expense = SalesExpenseRecord.objects.create(
            name="测试费用",
            expense_date=date(2026, 9, 2),
            total_amount=Decimal("1.00"),
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            SalesExpenseAllocation.objects.create(
                expense=expense,
                target_level=SalesExpenseAllocation.TARGET_SALESPERSON,
                salesperson_user_id="CRM-USER-1",
                amount=Decimal("0.00"),
            )
