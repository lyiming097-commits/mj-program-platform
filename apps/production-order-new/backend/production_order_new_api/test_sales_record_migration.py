from datetime import date
from decimal import Decimal

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class SalesRecordStorageMigrationTests(TransactionTestCase):
    migrate_from = [("production_order_new_api", "0036_salesshipmentrecord_fields")]
    migrate_to = [("production_order_new_api", "0040_remove_order_customer_name_snapshots")]

    def setUp(self):
        super().setUp()
        executor = MigrationExecutor(connection)
        executor.migrate(self.migrate_from)
        old_apps = executor.loader.project_state(self.migrate_from).apps
        self._seed_legacy_data(old_apps)

        executor = MigrationExecutor(connection)
        executor.migrate(self.migrate_to)
        self.apps = executor.loader.project_state(self.migrate_to).apps

    def tearDown(self):
        # Migration targets describe the scenario under test, not the schema
        # that current models and later test classes expect.
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
        super().tearDown()

    def _seed_legacy_data(self, apps):
        Order = apps.get_model("production_order_new_api", "SalesOrderRecord")
        OrderLine = apps.get_model("production_order_new_api", "SalesOrderLine")
        Shipment = apps.get_model("production_order_new_api", "SalesShipmentRecord")
        ShipmentLine = apps.get_model("production_order_new_api", "SalesShipmentLine")
        Invoice = apps.get_model("production_order_new_api", "SalesInvoiceRecord")
        InvoiceAllocation = apps.get_model("production_order_new_api", "SalesInvoiceAllocation")
        Payment = apps.get_model("production_order_new_api", "SalesPaymentRecord")
        PaymentAllocation = apps.get_model("production_order_new_api", "SalesPaymentAllocation")
        Expense = apps.get_model("production_order_new_api", "SalesExpenseRecord")
        ExpenseAllocation = apps.get_model("production_order_new_api", "SalesExpenseAllocation")
        Attachment = apps.get_model("production_order_new_api", "SalesRecordAttachment")
        Revision = apps.get_model("production_order_new_api", "AppConfigurationRevision")

        Revision.objects.filter(key="sales-record-cutover-ready").delete()
        buyer_business = {
            "fullName": "测试客户有限公司",
            "taxNumber": "BUYER-TAX",
        }
        details = {
            "contractNo": "HT-LEGACY-001",
            "buyerName": "测试客户有限公司",
            "buyerType": "终端用户",
            "buyerSourceId": "CUSTOMER-1",
            "buyerBusinessInfo": buyer_business,
            "sellerBusinessInfo": {
                "fullName": "杭州迈杰教育科技有限公司",
                "taxNumber": "SELLER-TAX",
            },
            "warrantyYears": 3,
            "amountUppercase": "错误的历史大写金额",
            "sectionOverrides": {"section2": "保留条款", "unknown": "删除条款"},
            "payment": {
                "mode": "manual",
                "advancePercent": 30,
                "manualTerm": "手工约定",
                "obsolete": "删除",
            },
            "delivery": {
                "date": "2026-09-30",
                "standardLeadDays": 15,
                "leadTimeText": "分批交付",
                "address": "杭州市测试地址",
                "packageRequirement": "木箱",
                "transportRequirement": "防雨",
                "obsolete": "删除",
            },
            "internal": {
                "reviewNote": "内部补充说明",
                "otherNote": "其他说明",
                "grossMargin": "删除",
            },
            "productLines": [
                {
                    "id": "LINE-EXISTING",
                    "productId": "PRODUCT-1",
                    "productName": "已存在产品",
                    "quantity": 1,
                    "unitPrice": 10,
                    "amount": 999,
                },
                {
                    "id": "LINE-NEW",
                    "productId": "PRODUCT-2",
                    "kingdeeCode": "KD-002",
                    "productName": "迁移补齐产品",
                    "specModel": "86英寸",
                    "brandModel": "迈杰",
                    "unit": "台",
                    "quantity": "2.3456",
                    "unitPrice": "99.999",
                    "amount": "888.88",
                    "taxRate": 13,
                    "remark": "历史备注",
                },
            ],
            "splitProductLines": [{
                "id": "SPLIT-1",
                "sourceContractLineId": "LINE-NEW",
                "productName": "拆单产品",
            }],
            "removedTopLevel": "删除",
        }
        order = Order.objects.create(
            project_name="历史项目",
            customer_name="测试客户",
            crm_customer_id="CUSTOMER-1",
            crm_customer_snapshot={
                "name": "测试客户",
                "shortName": "测试客户简称",
                "customerName": "测试客户缓存名",
                "fullName": "测试客户工商全称",
            },
            crm_opportunity_id="OPPORTUNITY-1",
            crm_opportunity_snapshot={
                "id": "OPPORTUNITY-1",
                "name": "历史商机",
                "amount": 9988,
                "customerId": "CUSTOMER-1",
                "customerName": "测试客户",
                "customerShortName": "测试客户简称",
                "customerFullName": "测试客户有限公司",
                "dealerCustomerId": "DEALER-1",
                "dealerCustomerName": "历史经销商",
                "dealerCustomerFullName": "历史经销商有限公司",
            },
            crm_company_entity_id="ENTITY-1",
            crm_company_entity_snapshot={"bankName": "历史开户行"},
            contract_amount="7777.77",
            details=details,
            split_product_lines=[],
        )
        self.order_id = order.pk
        existing_line = OrderLine.objects.create(
            order=order,
            sort_order=0,
            crm_product_line_id="LINE-EXISTING",
            crm_product_id="PRODUCT-1",
            product_name="已存在产品",
            quantity=1,
            unit_price=10,
            amount=666,
        )

        shipment = Shipment.objects.create(
            order=order,
            shipment_date=date(2026, 9, 1),
            created_by_name="登记员",
        )
        shipment_line = ShipmentLine.objects.create(
            shipment=shipment,
            order_line=existing_line,
            crm_product_line_id="SHIP-LINE-1",
            product_name="已存在产品",
            order_quantity_snapshot=1,
            shipped_quantity=1,
        )
        self.shipment_line_id = shipment_line.pk

        invoice = Invoice.objects.create(total_amount=100)
        invoice_allocation = InvoiceAllocation.objects.create(
            invoice=invoice,
            order=order,
            amount=100,
        )
        InvoiceAllocation.objects.create(
            invoice=invoice,
            crm_contract_id="CRM-ORPHAN-INVOICE",
            amount=1,
        )
        self.invoice_allocation_id = invoice_allocation.pk

        payment = Payment.objects.create(total_amount=80)
        payment_allocation = PaymentAllocation.objects.create(
            payment=payment,
            order=order,
            amount=80,
        )
        PaymentAllocation.objects.create(
            payment=payment,
            crm_contract_id="CRM-ORPHAN-PAYMENT",
            amount=1,
        )
        self.payment_allocation_id = payment_allocation.pk

        expense = Expense.objects.create(
            name="历史费用",
            expense_date=date(2026, 9, 2),
            total_amount=60,
            created_by_id="legacy-expense-owner",
            created_by_name="历史费用登记人",
        )
        self.expense_id = expense.pk
        expense_allocation = ExpenseAllocation.objects.create(
            expense=expense,
            target_level="order",
            order=order,
            order_snapshot={"orderNo": "OLD-NO", "projectName": "旧项目名"},
            amount=60,
        )
        ExpenseAllocation.objects.create(
            expense=expense,
            target_level="order",
            crm_contract_id="CRM-ORPHAN-EXPENSE",
            order_snapshot={"contractNo": "CRM-ONLY"},
            amount=1,
        )
        self.expense_allocation_id = expense_allocation.pk

        kept_attachment = Attachment.objects.create(
            owner_type="order",
            order=order,
            name="本地合同.pdf",
            storage_key="orders/local-contract.pdf",
        )
        Attachment.objects.create(
            owner_type="order",
            order=order,
            name="旧 CRM 合同.pdf",
            external_attachment_id="CRM-FILE-1",
            external_url="/api/crm/contracts/file/1",
        )
        self.kept_attachment_id = kept_attachment.pk

    def test_legacy_rows_are_normalized_without_losing_partial_product_data(self):
        Order = self.apps.get_model("production_order_new_api", "SalesOrderRecord")
        OrderLine = self.apps.get_model("production_order_new_api", "SalesOrderLine")
        ShipmentLine = self.apps.get_model("production_order_new_api", "SalesShipmentLine")
        InvoiceAllocation = self.apps.get_model("production_order_new_api", "SalesInvoiceAllocation")
        PaymentAllocation = self.apps.get_model("production_order_new_api", "SalesPaymentAllocation")
        ExpenseAllocation = self.apps.get_model("production_order_new_api", "SalesExpenseAllocation")
        Expense = self.apps.get_model("production_order_new_api", "SalesExpenseRecord")
        Attachment = self.apps.get_model("production_order_new_api", "SalesRecordAttachment")
        Revision = self.apps.get_model("production_order_new_api", "AppConfigurationRevision")

        order = Order.objects.get(pk=self.order_id)
        self.assertEqual(order.order_no, "HT-LEGACY-001")
        self.assertEqual(order.buyer_name, "测试客户有限公司")
        self.assertEqual(order.split_product_lines[0]["id"], "SPLIT-1")
        self.assertNotIn("name", order.crm_customer_snapshot)
        self.assertNotIn("shortName", order.crm_customer_snapshot)
        self.assertNotIn("customerName", order.crm_customer_snapshot)
        self.assertEqual(order.crm_customer_snapshot["fullName"], "测试客户工商全称")
        self.assertEqual(
            order.crm_customer_snapshot["businessInfo"]["fullName"],
            "测试客户有限公司",
        )
        self.assertEqual(order.customer_name, "测试客户")
        self.assertEqual(order.crm_opportunity_snapshot["id"], "OPPORTUNITY-1")
        self.assertEqual(order.crm_opportunity_snapshot["name"], "历史商机")
        self.assertEqual(order.crm_opportunity_snapshot["amount"], 9988)
        self.assertEqual(order.crm_opportunity_snapshot["customerId"], "CUSTOMER-1")
        self.assertEqual(order.crm_opportunity_snapshot["dealerCustomerId"], "DEALER-1")
        for key in (
            "customerName",
            "customerShortName",
            "customerFullName",
            "dealerCustomerName",
            "dealerCustomerFullName",
        ):
            self.assertNotIn(key, order.crm_opportunity_snapshot)
        self.assertEqual(order.crm_company_entity_snapshot["bankName"], "历史开户行")
        self.assertEqual(order.crm_company_entity_snapshot["taxNumber"], "SELLER-TAX")
        self.assertEqual(order.details, {
            "buyerType": "终端用户",
            "buyerSourceId": "CUSTOMER-1",
            "buyerBusinessInfo": {
                "fullName": "测试客户有限公司",
                "taxNumber": "BUYER-TAX",
            },
            "warrantyYears": 3,
            "amountUppercase": "贰佰肆拾肆元陆角",
            "sectionOverrides": {"section2": "保留条款"},
            "payment": {
                "mode": "manual",
                "advancePercent": 30,
                "manualTerm": "手工约定",
            },
            "delivery": {
                "date": "2026-09-30",
                "standardLeadDays": 15,
                "leadTimeText": "分批交付",
                "address": "杭州市测试地址",
                "packageRequirement": "木箱",
                "transportRequirement": "防雨",
            },
            "internal": {
                "reviewNote": "内部补充说明",
                "otherNote": "其他说明",
            },
        })

        lines = list(OrderLine.objects.filter(order_id=self.order_id).order_by("sort_order"))
        self.assertEqual([row.crm_product_line_id for row in lines], ["LINE-EXISTING", "LINE-NEW"])
        self.assertEqual(lines[0].amount, Decimal("10.00"))
        self.assertEqual(lines[1].crm_product_id, "PRODUCT-2")
        self.assertEqual(lines[1].kingdee_code, "KD-002")
        self.assertEqual(lines[1].quantity, Decimal("2.346"))
        self.assertEqual(lines[1].unit_price, Decimal("100.00"))
        self.assertEqual(lines[1].amount, Decimal("234.60"))
        self.assertEqual(lines[1].other_note, "历史备注")
        self.assertEqual(order.contract_amount, Decimal("244.60"))

        shipment_line = ShipmentLine.objects.get(pk=self.shipment_line_id)
        self.assertEqual(shipment_line.source_contract_line_id, "LINE-EXISTING")
        invoice_allocation = InvoiceAllocation.objects.get(pk=self.invoice_allocation_id)
        self.assertEqual(invoice_allocation.order_no_snapshot, "HT-LEGACY-001")
        self.assertEqual(invoice_allocation.project_name_snapshot, "历史项目")
        self.assertEqual(InvoiceAllocation.objects.count(), 1)
        payment_allocation = PaymentAllocation.objects.get(pk=self.payment_allocation_id)
        self.assertEqual(payment_allocation.order_no_snapshot, "HT-LEGACY-001")
        self.assertEqual(payment_allocation.project_name_snapshot, "历史项目")
        self.assertEqual(PaymentAllocation.objects.count(), 1)
        expense_allocation = ExpenseAllocation.objects.get(pk=self.expense_allocation_id)
        self.assertEqual(expense_allocation.order_no_snapshot, "HT-LEGACY-001")
        self.assertEqual(expense_allocation.project_name_snapshot, "历史项目")
        self.assertEqual(ExpenseAllocation.objects.count(), 1)
        expense = Expense.objects.get(pk=self.expense_id)
        self.assertEqual(expense.owner_user_id, "legacy-expense-owner")
        self.assertEqual(expense.owner_name, "历史费用登记人")
        self.assertEqual(list(Attachment.objects.values_list("id", flat=True)), [self.kept_attachment_id])
        self.assertTrue(Revision.objects.filter(key="sales-record-cutover-ready").exists())

        removed_order_fields = {
            "assigned_people_snapshot",
            "contract_stage",
            "crm_contract_id",
            "crm_contract_snapshot",
            "external_updated_at",
            "order_source",
            "project_total_amount",
            "signing_company",
            "status",
            "version",
            "workflow_stage",
        }
        self.assertTrue(removed_order_fields.isdisjoint(
            {field.name for field in Order._meta.get_fields()},
        ))
