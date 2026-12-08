from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, close_old_connections, transaction
from django.test import RequestFactory, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from .api.finance import (
    expenses_collection,
    finance_attachment_detail,
    finance_attachments,
    finance_tasks,
    receipts_collection,
)
from .models import (
    Expense,
    ExpenseAllocation,
    FinanceAttachment,
    FinanceTask,
    OrderProduct,
    PaymentReceipt,
    ProductionOrder,
)
from .serializers import serialize_expense, serialize_finance_task, serialize_receipt
from .services import DomainError
from .services.finance import (
    create_expense_with_allocations,
    create_finance_task,
    create_receipt_with_allocations,
    delete_expense,
    delete_receipt,
    issue_finance_task,
    update_expense_with_allocations,
    update_receipt_with_allocations,
)
from .services.settings import ensure_default_settings


class FinanceCrmWorkflowTests(TestCase):
    actor = {"actor_id": "finance-user", "actor_name": "财务测试员"}

    def setUp(self):
        ensure_default_settings()
        self.order_a = self._order("FIN-CRM-A", "CRM客户", [("A-1", 100), ("A-2", 100)])
        self.order_b = self._order("FIN-CRM-B", "CRM客户", [("B-1", 80)])

    @staticmethod
    def _order(order_no, customer, products):
        order = ProductionOrder.objects.create(
            order_no=order_no,
            title=f"{order_no}项目",
            customer=customer,
            order_type=ProductionOrder.TYPE_INTERNAL,
            stage=ProductionOrder.STAGE_CLOSING,
            current_step=ProductionOrder.STEP_INVOICE,
            total_amount=sum((Decimal(str(amount)) for _, amount in products), Decimal("0")),
        )
        for sequence, (product_no, amount) in enumerate(products):
            OrderProduct.objects.create(
                order=order,
                product_no=product_no,
                name=product_no,
                sequence=sequence,
                quantity=1,
                unit="件",
                unit_price=amount,
            )
        return order

    def _company(self):
        return {
            "companyEntityId": "7",
            "companyEntitySnapshot": {"id": "7", "companyEntityId": "7", "companyName": "测试主体"},
        }

    def test_issue_is_atomic_and_order_scope_preserves_exact_reservations(self):
        exact = create_finance_task("invoice", {
            "items": [{"orderNo": self.order_a.order_no, "productNo": "A-1", "amount": 30}],
        }, **self.actor)
        issued = create_finance_task("invoice", {
            **self._company(),
            "nonOrderAmount": 20,
            "items": [{"orderNo": self.order_a.order_no, "productNo": "", "amount": 170}],
        }, **self.actor)
        FinanceAttachment.objects.create(
            owner_type=FinanceAttachment.OWNER_FINANCE_TASK,
            finance_task=issued,
            name="invoice.pdf",
            stored_name="invoice-main.pdf",
            content_type="application/pdf",
            size=1,
            sha256="a" * 64,
        )
        issued = issue_finance_task(issued.task_no, {
            "invoiceNo": "INV-DIRECT-001",
            "invoiceDate": "2026-08-30",
            "directIssue": True,
        }, **self.actor)
        issued.refresh_from_db()
        products = {item.product_no: item for item in self.order_a.products.all()}
        self.assertEqual(issued.status, "completed")
        self.assertEqual(products["A-1"].invoice_completed_amount, Decimal("70"))
        self.assertEqual(products["A-2"].invoice_completed_amount, Decimal("100"))
        payload = serialize_finance_task(issued)
        self.assertEqual(payload["invoiceNo"], "INV-DIRECT-001")
        self.assertEqual(payload["nonOrderAmount"], 20.0)
        self.assertEqual(payload["companyName"], "测试主体")

        FinanceAttachment.objects.create(
            owner_type=FinanceAttachment.OWNER_FINANCE_TASK,
            finance_task=exact,
            name="invoice-2.pdf",
            stored_name="invoice-exact.pdf",
            content_type="application/pdf",
            size=1,
            sha256="b" * 64,
        )
        issue_finance_task(exact.task_no, {
            "invoiceNo": "INV-DIRECT-002",
            "invoiceDate": "2026-08-30",
        }, **self.actor)
        products["A-1"].refresh_from_db()
        self.assertEqual(products["A-1"].invoice_completed_amount, Decimal("100"))

    def test_receipt_allocation_edit_replaces_and_delete_reverses(self):
        receipt = create_receipt_with_allocations({
            "customer": "CRM客户",
            "amount": 180,
            "allocations": [
                {"orderNo": self.order_a.order_no, "amount": 100},
                {"orderNo": self.order_b.order_no, "amount": 80},
            ],
        }, **self.actor)
        receipt = update_receipt_with_allocations(receipt.receipt_no, {
            "customer": "CRM客户",
            "amount": 150,
            "allocations": [
                {"orderNo": self.order_a.order_no, "amount": 70},
                {"orderNo": self.order_b.order_no, "amount": 80},
            ],
        }, **self.actor)
        receipt.refresh_from_db()
        self.order_a.refresh_from_db()
        self.order_b.refresh_from_db()
        self.assertEqual(receipt.allocated_amount, Decimal("150"))
        self.assertEqual(receipt.allocations.count(), 2)
        self.assertEqual(sum((p.payment_completed_amount for p in self.order_a.products.all())), Decimal("70"))
        self.assertEqual(sum((p.payment_completed_amount for p in self.order_b.products.all())), Decimal("80"))
        self.assertEqual(serialize_receipt(receipt)["nonOrderAmount"], 0.0)

        delete_receipt(receipt.receipt_no, **self.actor)
        self.assertEqual(sum((p.payment_completed_amount for p in self.order_a.products.all())), Decimal("0"))
        self.assertEqual(sum((p.payment_completed_amount for p in self.order_b.products.all())), Decimal("0"))

    def test_legacy_contract_targets_resolve_to_production_order_relations(self):
        task = create_finance_task("invoice", {
            "items": [{
                "targetLevel": "contract",
                "targetId": self.order_a.order_no,
                "productNo": "A-1",
                "amount": 10,
            }],
        }, **self.actor)
        task_item = task.items.get()
        self.assertEqual(task_item.order_id, self.order_a.order_no)
        self.assertIsInstance(task_item.order, ProductionOrder)

        receipt = create_receipt_with_allocations({
            "customer": self.order_a.customer,
            "amount": 10,
            "allocations": [{
                "targetLevel": "contract",
                "targetId": self.order_a.order_no,
                "amount": 10,
            }],
        }, **self.actor)
        receipt_allocation = receipt.allocations.get()
        self.assertEqual(receipt_allocation.order_id, self.order_a.order_no)
        self.assertIsInstance(receipt_allocation.order, ProductionOrder)

        expense = create_expense_with_allocations({
            "category": "其他订单费用",
            "amount": 10,
            "allocations": [{
                "targetLevel": "contract",
                "targetId": self.order_a.order_no,
                "amount": 10,
            }],
        }, **self.actor)
        expense_allocation = expense.allocations.get()
        self.assertEqual(expense_allocation.target_level, "order")
        self.assertEqual(expense_allocation.order_id, self.order_a.order_no)
        self.assertIsInstance(expense_allocation.order, ProductionOrder)

    @patch("production_order_new_api.services.finance.validate_active_employee", return_value=("sales-1", "销售一"))
    def test_expense_three_target_levels_replace_without_accumulation(self, _employee):
        expense = create_expense_with_allocations({
            **self._company(),
            "name": "渠道活动费",
            "category": "其他订单费用",
            "amount": 300,
            "allocations": [
                {"targetLevel": "salesperson", "targetId": "sales-1", "amount": 100},
                {"targetLevel": "customer", "targetId": "crm-customer-1", "targetSnapshot": {"name": "客户一"}, "amount": 80},
                {"targetLevel": "order", "targetId": self.order_a.order_no, "amount": 120},
            ],
        }, **self.actor)
        self.assertEqual(expense.allocations.count(), 3)

        expense = update_expense_with_allocations(expense.expense_no, {
            **self._company(),
            "name": "渠道活动费调整",
            "category": "其他订单费用",
            "amount": 220,
            "allocations": [
                {"targetLevel": "salesperson", "targetId": "sales-1", "amount": 40},
                {"targetLevel": "order", "targetId": self.order_b.order_no, "amount": 180},
            ],
        }, **self.actor)
        expense.refresh_from_db()
        self.assertEqual(expense.allocated_amount, Decimal("220"))
        self.assertEqual(expense.status, "allocated")
        self.assertEqual(expense.allocations.count(), 2)
        self.assertEqual(set(expense.allocations.values_list("target_level", flat=True)), {"salesperson", "order"})
        self.assertEqual(serialize_expense(expense)["name"], "渠道活动费调整")

        expense = update_expense_with_allocations(expense.expense_no, {
            "note": "保留现有分摊，仅更新备注",
        }, **self.actor)
        self.assertEqual(expense.status, "allocated")

        delete_expense(expense.expense_no, **self.actor)
        self.assertFalse(ExpenseAllocation.objects.filter(expense_id=expense.expense_no).exists())

        order_only = create_expense_with_allocations({
            "name": "订单归集费用",
            "category": "其他订单费用",
            "amount": 50,
            "allocations": [{
                "targetLevel": "order",
                "targetId": self.order_a.order_no,
                "amount": 50,
            }],
        }, **self.actor)
        self.assertEqual(order_only.status, "allocated")

    @patch("production_order_new_api.services.finance.validate_active_employee", return_value=("sales-1", "销售一"))
    def test_named_targets_drive_sales_visibility_and_statistics(self, _employee):
        salesperson_expense = create_expense_with_allocations({
            "name": "业务员活动费",
            "category": "其他订单费用",
            "amount": 40,
            "allocations": [{
                "targetLevel": "salesperson",
                "targetId": "sales-1",
                "amount": 40,
            }],
        }, **self.actor)
        customer_expense = create_expense_with_allocations({
            "name": "客户活动费",
            "category": "其他订单费用",
            "amount": 30,
            "allocations": [{
                "targetLevel": "customer",
                "targetId": "crm-customer-1",
                "targetSnapshot": {
                    "name": "客户一",
                    "ownerUserId": "sales-1",
                },
                "amount": 30,
            }],
        }, **self.actor)

        def sales_request(path, user_id="sales-1", user_name="销售一"):
            request = RequestFactory().get(path)
            request.auth_user_id = user_id
            request.auth_user_name = user_name
            request.auth_actor_user_id = user_id
            request.auth_actor_name = user_name
            request.auth_token_claims = {"productionOrderRoles": ["sales"]}
            request.auth_introspection = {}
            request.auth_is_proxy = False
            request.auth_can_use_system_admin = False
            return request

        response = expenses_collection(sales_request("/expenses?pageSize=20"))
        self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
        payload = json.loads(response.content)
        self.assertEqual(
            {item["expenseNo"] for item in payload["items"]},
            {salesperson_expense.expense_no, customer_expense.expense_no},
        )

        outsider = expenses_collection(sales_request(
            "/expenses?pageSize=20",
            user_id="sales-2",
            user_name="销售二",
        ))
        self.assertEqual(json.loads(outsider.content)["items"], [])

        sales_stats = expenses_collection(sales_request("/expenses?statsSales=销售一"))
        self.assertEqual(json.loads(sales_stats.content)["statistics"]["allocationCount"], 1)
        self.assertEqual(json.loads(sales_stats.content)["statistics"]["totalAmount"], 40.0)

        customer_stats = expenses_collection(sales_request("/expenses?statsCustomer=客户一"))
        self.assertEqual(json.loads(customer_stats.content)["statistics"]["allocationCount"], 1)
        self.assertEqual(json.loads(customer_stats.content)["statistics"]["totalAmount"], 30.0)

        customer_scope = expenses_collection(sales_request(
            "/expenses?crmCustomerId=crm-customer-1",
        ))
        customer_scope_payload = json.loads(customer_scope.content)
        self.assertEqual(
            [item["expenseNo"] for item in customer_scope_payload["items"]],
            [customer_expense.expense_no],
        )
        self.assertEqual(customer_scope_payload["statistics"]["allocationCount"], 1)


class FinanceAttachmentTests(TransactionTestCase):
    def setUp(self):
        ensure_default_settings()
        self.order = FinanceCrmWorkflowTests._order("FIN-ATTACH", "附件客户", [("ATT-1", 10)])
        self.expense = create_expense_with_allocations({
            "category": "其他订单费用",
            "amount": 10,
        }, actor_id="manager-1", actor_name="管理员")

    @staticmethod
    def _auth(request):
        request.auth_user_id = "manager-1"
        request.auth_user_name = "管理员"
        request.auth_actor_user_id = "manager-1"
        request.auth_actor_name = "管理员"
        request.auth_token_claims = {"productionOrderRoles": ["manager"]}
        request.auth_introspection = {}
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = False
        return request

    def test_upload_download_soft_delete_and_owner_constraint(self):
        with TemporaryDirectory() as directory, override_settings(FINANCE_ATTACHMENT_ROOT=directory):
            request = self._auth(RequestFactory().post(
                "/api/production-order-new/finance-attachments",
                {
                    "ownerType": "expense",
                    "ownerId": self.expense.expense_no,
                    "file": SimpleUploadedFile("凭证.pdf", b"finance-proof", content_type="application/pdf"),
                },
            ))
            response = finance_attachments(request)
            self.assertEqual(response.status_code, 201, response.content.decode("utf-8"))
            attachment = FinanceAttachment.objects.get()
            download = finance_attachment_detail(
                self._auth(RequestFactory().get(f"/finance-attachments/{attachment.id}")),
                attachment.id,
            )
            self.assertEqual(download.status_code, 200)
            download.close()
            # Calling the view directly bypasses Django's normal next-request
            # connection reset. Recreate that boundary after closing the
            # streaming response before exercising the following API call.
            close_old_connections()
            deleted = finance_attachment_detail(
                self._auth(RequestFactory().delete(f"/finance-attachments/{attachment.id}")),
                attachment.id,
            )
            self.assertEqual(deleted.status_code, 200)
            attachment.refresh_from_db()
            self.assertIsNotNone(attachment.deleted_at)

            task = create_finance_task("invoice", {
                "items": [{"orderNo": self.order.order_no, "productNo": "ATT-1", "amount": 1}],
            }, actor_id="manager-1", actor_name="管理员")
            uploaded_invoice = finance_attachments(self._auth(RequestFactory().post(
                "/api/production-order-new/finance-attachments",
                {
                    "ownerType": "finance_task",
                    "ownerId": task.task_no,
                    "file": SimpleUploadedFile("invoice.pdf", b"issued-proof", content_type="application/pdf"),
                },
            )))
            self.assertEqual(uploaded_invoice.status_code, 201)
            issued = issue_finance_task(
                task.task_no,
                {},
                actor_id="manager-1",
                actor_name="管理员",
            )
            self.assertEqual(issued.status, "completed")
            self.assertEqual(issued.attachments[0]["name"], "invoice.pdf")
            self.assertEqual(issued.detail["invoiceNo"], "")
            self.assertEqual(issued.detail["invoiceDate"], "")

        with self.assertRaises(IntegrityError), transaction.atomic():
            FinanceAttachment.objects.create(
                owner_type="expense",
                expense=self.expense,
                finance_task=create_finance_task("invoice", {
                    "items": [{"orderNo": self.order.order_no, "productNo": "ATT-1", "amount": 1}],
                }),
                name="invalid.pdf",
                stored_name="invalid.pdf",
                size=1,
                sha256="0" * 64,
            )

    def test_upload_failures_return_json_and_remove_partial_files(self):
        def upload_request():
            return self._auth(RequestFactory().post(
                "/api/production-order-new/finance-attachments",
                {
                    "ownerType": "expense",
                    "ownerId": self.expense.expense_no,
                    "file": SimpleUploadedFile(
                        "凭证.pdf",
                        b"finance-proof",
                        content_type="application/pdf",
                    ),
                },
            ))

        with TemporaryDirectory() as directory, override_settings(FINANCE_ATTACHMENT_ROOT=directory):
            with patch(
                "production_order_new_api.api.finance.Path.mkdir",
                side_effect=OSError("directory unavailable"),
            ):
                response = finance_attachments(upload_request())
            self.assertEqual(response.status_code, 500)
            self.assertEqual(json.loads(response.content)["code"], "ATTACHMENT_UPLOAD_FAILED")

        with TemporaryDirectory() as directory, override_settings(FINANCE_ATTACHMENT_ROOT=directory):
            with patch(
                "production_order_new_api.api.finance.Path.open",
                side_effect=OSError("write unavailable"),
            ):
                response = finance_attachments(upload_request())
            self.assertEqual(response.status_code, 500)
            self.assertEqual(json.loads(response.content)["code"], "ATTACHMENT_UPLOAD_FAILED")
            self.assertEqual(list(Path(directory).iterdir()), [])

        with TemporaryDirectory() as directory, override_settings(FINANCE_ATTACHMENT_ROOT=directory):
            with patch(
                "production_order_new_api.api.finance.FinanceAttachment.objects.create",
                side_effect=RuntimeError("database unavailable"),
            ):
                response = finance_attachments(upload_request())
            self.assertEqual(response.status_code, 500)
            self.assertEqual(json.loads(response.content)["code"], "ATTACHMENT_UPLOAD_FAILED")
            self.assertEqual(list(Path(directory).iterdir()), [])
        self.assertFalse(FinanceAttachment.objects.exists())

    def test_issue_rejects_legacy_or_deleted_attachment_without_real_evidence(self):
        order = FinanceCrmWorkflowTests._order("FIN-NO-EVIDENCE", "无附件客户", [("NO-EVIDENCE-1", 10)])
        task = create_finance_task("invoice", {
            "attachments": ["legacy-name-only.pdf"],
            "items": [{
                "orderNo": order.order_no,
                "productNo": "NO-EVIDENCE-1",
                "amount": 10,
            }],
        }, actor_id="manager-1", actor_name="管理员")
        FinanceAttachment.objects.create(
            owner_type=FinanceAttachment.OWNER_FINANCE_TASK,
            finance_task=task,
            name="deleted.pdf",
            stored_name="deleted.pdf",
            content_type="application/pdf",
            size=1,
            sha256="d" * 64,
            deleted_at=timezone.now(),
        )

        with self.assertRaises(DomainError) as caught:
            issue_finance_task(
                task.task_no,
                {"attachments": ["another-legacy-name.pdf"]},
                actor_id="manager-1",
                actor_name="管理员",
            )
        self.assertEqual(caught.exception.code, "FINANCE_EVIDENCE_REQUIRED")
        task.refresh_from_db()
        self.assertEqual(task.status, "pending")
        self.assertEqual(task.items.get().completed_amount, Decimal("0"))


class FinancePaginationContractTests(TestCase):
    @staticmethod
    def _request(path):
        request = RequestFactory().get(path)
        request.auth_user_id = "pagination-manager"
        request.auth_user_name = "分页管理员"
        request.auth_actor_user_id = "pagination-manager"
        request.auth_actor_name = "分页管理员"
        request.auth_token_claims = {"productionOrderRoles": ["manager"]}
        request.auth_introspection = {}
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = False
        return request

    def _collect(self, path, endpoint, *, kind=None):
        page = 1
        identifiers = []
        first_payload = None
        while True:
            separator = "&" if "?" in path else "?"
            request = self._request(f"{path}{separator}page={page}&pageSize=100")
            response = endpoint(request, kind) if kind else endpoint(request)
            self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
            payload = json.loads(response.content)
            first_payload = first_payload or payload
            identifiers.extend(
                item.get("taskNo") or item.get("receiptNo") or item.get("expenseNo")
                for item in payload["items"]
            )
            if page >= payload["totalPages"]:
                break
            page += 1
        return first_payload, identifiers

    def test_finance_tasks_paginate_beyond_three_hundred_rows(self):
        now = timezone.now()
        FinanceTask.objects.bulk_create([
            FinanceTask(
                task_no=f"PAGE-TASK-{index:04d}",
                kind="invoice",
                customer="分页客户",
                crm_customer_id="PAGE-TASK-CUSTOMER",
                amount=Decimal("1"),
                requested_at=now,
            )
            for index in range(305)
        ])
        first, identifiers = self._collect(
            "/finance/invoice/tasks?crmCustomerId=PAGE-TASK-CUSTOMER",
            finance_tasks,
            kind="invoice",
        )
        self.assertEqual(first["total"], 305)
        self.assertEqual(first["pageSize"], 100)
        self.assertEqual(first["totalPages"], 4)
        self.assertEqual(len(identifiers), 305)
        self.assertEqual(len(set(identifiers)), 305)

    def test_payment_receipts_paginate_beyond_two_hundred_rows(self):
        now = timezone.now()
        PaymentReceipt.objects.bulk_create([
            PaymentReceipt(
                receipt_no=f"PAGE-RECEIPT-{index:04d}",
                customer="分页客户",
                crm_customer_id="PAGE-RECEIPT-CUSTOMER",
                amount=Decimal("1"),
                received_at=now,
            )
            for index in range(205)
        ])
        first, identifiers = self._collect(
            "/payment-receipts?crmCustomerId=PAGE-RECEIPT-CUSTOMER",
            receipts_collection,
        )
        self.assertEqual(first["total"], 205)
        self.assertEqual(first["pageSize"], 100)
        self.assertEqual(first["totalPages"], 3)
        self.assertEqual(len(identifiers), 205)
        self.assertEqual(len(set(identifiers)), 205)

    def test_expenses_paginate_beyond_three_hundred_rows(self):
        now = timezone.now()
        Expense.objects.bulk_create([
            Expense(
                expense_no=f"PAGE-EXPENSE-{index:04d}",
                name="分页费用",
                category="其他订单费用",
                customer="分页客户",
                crm_customer_id="PAGE-EXPENSE-CUSTOMER",
                amount=Decimal("1"),
                incurred_at=now,
            )
            for index in range(305)
        ])
        first, identifiers = self._collect(
            "/expenses?crmCustomerId=PAGE-EXPENSE-CUSTOMER",
            expenses_collection,
        )
        self.assertEqual(first["total"], 305)
        self.assertEqual(first["pageSize"], 100)
        self.assertEqual(first["totalPages"], 4)
        self.assertEqual(len(identifiers), 305)
        self.assertEqual(len(set(identifiers)), 305)
