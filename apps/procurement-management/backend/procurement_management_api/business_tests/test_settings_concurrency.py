from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless

from django.db import close_old_connections, connection, connections, transaction
from django.test import TransactionTestCase

from .base import ProcurementMixin
from ..settings.defaults import default_data
from ..settings.models import GlobalProcurementSettings
from ..settings.services import save_global
from ..shared.errors import DomainError


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locks")
class SettingsConcurrencyTests(ProcurementMixin, TransactionTestCase):
    def race(self, callbacks):
        barrier = Barrier(len(callbacks))
        def run(callback):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                with transaction.atomic():
                    callback()
                return "ok"
            except DomainError as error:
                return error.code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=len(callbacks)) as pool:
            return list(pool.map(run, callbacks))

    def test_legacy_ledger_settings_are_not_written_anymore(self):
        self.assertFalse(hasattr(__import__("procurement_management_api.settings.models", fromlist=["ProcurementSettings"]), "ProcurementSettings"))

    def test_first_global_save_is_atomic_without_an_existing_singleton(self):
        GlobalProcurementSettings.objects.all().delete()
        ctx = self.ctx("manager")
        payload = {"expectedVersion": 0, "data": default_data()}
        results = self.race([lambda: save_global(ctx, payload)] * 2)
        self.assertCountEqual(results, ["ok", "SETTINGS_REVISION_CONFLICT"])
        self.assertEqual(GlobalProcurementSettings.objects.count(), 1)

    def test_competing_expense_batches_cannot_exceed_the_same_expense(self):
        from decimal import Decimal
        from ..settlement.allocation_services import allocate_expense
        from ..settlement.models import PurchaseExpense, ExpenseAllocation
        order = self.purchase()
        expense = PurchaseExpense.objects.create(ledger=self.ledger, number="CONCURRENT-EXPENSE", category="运输费用",
            issuer_name="物流公司", payee_name="物流公司", amount=100, registered_date="2026-11-03", created_by_user_id="manager")
        ctx = self.ctx("manager")
        payload = {"expenseId": expense.pk, "items": [{"purchaseOrderId": order["id"], "amount": Decimal("70")}]}
        results = self.race([lambda: allocate_expense(ctx, payload)] * 2)
        self.assertEqual(results.count("ok"), 1)
        self.assertEqual(ExpenseAllocation.objects.count(), 1)

    def test_competing_invoices_share_the_targets_remaining_capacity(self):
        from decimal import Decimal
        from ..settlement.services import allocate_invoice
        from ..settlement.models import InputInvoice, InvoiceAllocation
        order = self.purchase()
        amount = sum(Decimal(row["lineAmount"]) for row in order["lines"]) * Decimal("0.7")
        invoices = [InputInvoice.objects.create(ledger=self.ledger, invoice_number=f"CONCURRENT-{index}", issuer_name="供应商",
            invoice_type="增值税专用发票", invoice_date="2026-11-03", purpose="goods", total_amount=amount,
            created_by_user_id="manager") for index in range(2)]
        ctx = self.ctx("manager")
        results = self.race([lambda invoice=invoice: allocate_invoice(ctx, {
            "invoiceId": invoice.pk, "purchaseOrderId": order["id"], "amount": amount}) for invoice in invoices])
        self.assertCountEqual(results, ["ok", "INVOICE_TARGET_AMOUNT_EXCEEDED"])
        self.assertEqual(InvoiceAllocation.objects.count(), 1)
