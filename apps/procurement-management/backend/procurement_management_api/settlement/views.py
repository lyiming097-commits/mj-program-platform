from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.response import Response

from ..access.queries import context
from ..shared.errors import require
from ..shared.serializers import record
from ..shared.views import validated, item_response, page_response
from ..attachments.models import AttachmentLink
from . import serializers as inputs
from .models import InputInvoice, PaymentBatch, PaymentDraft, PaymentRequest, PaymentTransaction, PurchaseExpense, PayableAdjustment
from .flow_services import create_request_batch, record_red_invoice
from .queries import (expense_ledger_row as expense_row, invoice_ledger_row as invoice_row,
                      request_ledger_row as request_row, payment_overview)
from .read_models import purchase_row, purchase_detail, request_history
from .editor_services import save_invoice, save_expense, provide_invoices
from .invoice_associations import associate_expense_invoices
from .services import (
    add_adjustment, allocate_expense, allocate_invoice, create_expense, create_invoice,
    create_request, correct_transaction, execute, order_for, policy_for, policy_result,
    receive_refund, register_transaction, review_invoice, settlement_orders,
    settlement_ledgers, summary, transition_request, expense_for, invoice_for, request_for, requests_for, drafts_for, draft_for, transaction_for, review_expense_invoice_later,
    create_draft, update_draft, submit_draft, cancel_draft, update_expense, void_expense, update_invoice, void_invoice,
)


class Overview(APIView):
    def get(self, request):
        ctx = context(request); ledger_id = request.query_params.get("ledgerId")
        ctx.require_settlement()
        return Response(payment_overview(ctx, ledger_id))


class PurchaseList(APIView):
    def get(self, request):
        if request.query_params.get("flowVersion") == "3":
            from .v3_reads import page
            return page(context(request), "purchases", request.query_params)
        ctx = context(request); ctx.require_settlement()
        from .terms import annotate_terms
        query = annotate_terms(settlement_orders(ctx))
        if request.query_params.get("ledgerId"): query = query.filter(ledger_id=request.query_params["ledgerId"])
        return page_response(request, query, purchase_row)


class PurchaseDetail(APIView):
    def get(self, request, pk):
        ctx = context(request); order = order_for(ctx, pk)
        return item_response(purchase_detail(ctx, order))


class Policy(APIView):
    def get(self, request, pk):
        ctx = context(request); return item_response(policy_result(policy_for(order_for(ctx, pk))))

    def put(self, request, pk):
        ctx, data = context(request), validated(inputs.PolicyInput, request); order = order_for(ctx, pk); ctx.require_business()
        def save():
            from ..tasks.mutation_guards import require_mutable
            require_mutable(order=order)
            row = policy_for(order)
            from ..shared.services import check_version
            check_version(row, data.get("expectedVersion"))
            require(data["prepayPercent"] + data["retentionPercent"] <= 100, "预付比例和质保比例合计不能超过 100%")
            if data['maturityBasis']=='monthly':
                from .v3_terms import due_date
                data['contractDueDate'] = due_date(data.get('monthlyBaseDate'), data['monthlyRule'], data.get('monthlyDays'), data.get('monthlyDay'), data.get('contractDueDate'))
            from .services import contract_total,money
            require(data.get('prepayAmount') is None or data['prepayAmount']<=money(contract_total(order)*(100-data['retentionPercent'])/100),'预付额度超过扣除质保金后的合同金额')
            require(data.get("note", "").strip(), "请填写结算约定依据或调整原因")
            require(data["maturityBasis"] != "contract" or data.get("contractDueDate"), "按合同付款须填写有效到期日")
            if data["maturityBasis"] == "contract":
                ctx.require_settlement()
            for key, field in [("prepayAmount", "prepay_amount"), ("prepayPercent", "prepay_percent"), ("retentionPercent", "retention_percent"), ("retentionReleaseDate", "retention_release_date"), ("maturityBasis", "maturity_basis"), ("contractDueDate", "contract_due_date"), ("settlementText", "settlement_text"), ("monthlyDays", "monthly_days"), ("note", "note")]: setattr(row, field, data.get(key))
            row.terms_confirmed_at = timezone.now()
            row.monthly_base_date=data.get('monthlyBaseDate')
            row.monthly_rule=data['monthlyRule'];row.monthly_day=data.get('monthlyDay')
            row.row_version += 1; row.updated_by_user_id = ctx.user_id; row.save(); return policy_result(row)
        return item_response(execute(ctx, order.ledger_id, data["operationId"], data, save))


class ExpenseCollection(APIView):
    def get(self, request):
        if request.query_params.get("flowVersion") == "3":
            from .v3_reads import page
            return page(context(request), "expenses", request.query_params)
        ctx = context(request); ctx.require_settlement(); query = PurchaseExpense.objects.filter(ledger_id__in=settlement_ledgers(ctx))
        if request.query_params.get("ledgerId"): query = query.filter(ledger_id=request.query_params["ledgerId"])
        return page_response(request, query, expense_row)

    def post(self, request):
        ctx, data = context(request), validated(inputs.ExpenseEditorInput, request)
        return item_response(execute(ctx, data["ledgerId"], data["operationId"], data, lambda: save_expense(ctx, data)), status=201)


class ExpenseDetail(APIView):
    def get(self, request, pk):
        ctx = context(request)
        ctx.require_settlement()
        return item_response(expense_row(expense_for(ctx, pk)))

    def put(self, request, pk):
        ctx, data = context(request), validated(inputs.ExpenseEditorInput, request)
        expense = expense_for(ctx, pk)
        require(str(expense.ledger_id) == str(data["ledgerId"]), "不允许跨账套修改费用", code="CROSS_LEDGER")
        return item_response(execute(ctx, expense.ledger_id, data["operationId"], data, lambda: save_expense(ctx, data, expense_for(ctx, pk, lock=True))))


class ExpenseVoidView(APIView):
    def post(self, request, pk):
        ctx, data = context(request), validated(inputs.ExpenseVoidInput, request)
        expense = expense_for(ctx, pk)
        return item_response(execute(ctx, expense.ledger_id, data["operationId"], data, lambda: void_expense(ctx, expense_for(ctx, pk, lock=True), data["reason"], data.get("expectedVersion"))))


class ExpenseAllocationView(APIView):
    def post(self, request, pk):
        ctx, data = context(request), validated(inputs.ExpenseAllocationInput, request); data["expenseId"] = pk
        expense = expense_for(ctx, pk)
        return item_response(execute(ctx, expense.ledger_id, data["operationId"], data, lambda: allocate_expense(ctx, data)), status=201)


class ExpenseInvoiceLaterReviewView(APIView):
    def post(self, request, pk):
        ctx = context(request)
        ctx.require_finance()
        data = validated(inputs.ExpenseInvoiceLaterReviewInput, request)
        expense = expense_for(ctx, pk)
        return item_response(execute(ctx, expense.ledger_id, data["operationId"], data, lambda: review_expense_invoice_later(ctx, expense, data)))


class ExpenseInvoicesView(APIView):
    def post(self, request, pk):
        ctx, data = context(request), validated(inputs.ExpenseInvoicesInput, request)
        expense = expense_for(ctx, pk)
        return item_response(execute(ctx, expense.ledger_id, data["operationId"], data,
                                     lambda: associate_expense_invoices(ctx, expense_for(ctx, pk, lock=True), data)))


class InvoiceCollection(APIView):
    def get(self, request):
        if request.query_params.get("flowVersion") == "3":
            from .v3_reads import page
            return page(context(request), "invoices", request.query_params)
        ctx = context(request); ctx.require_settlement(); query = InputInvoice.objects.filter(ledger_id__in=settlement_ledgers(ctx))
        if request.query_params.get("ledgerId"): query = query.filter(ledger_id=request.query_params["ledgerId"])
        return page_response(request, query, invoice_row)

    def post(self, request):
        ctx, data = context(request), validated(inputs.InvoiceInput, request)
        return item_response(execute(ctx, data["ledgerId"], data["operationId"], data, lambda: save_invoice(ctx, data)), status=201)


class InvoiceDetail(APIView):
    def get(self, request, pk):
        ctx = context(request)
        ctx.require_settlement()
        return item_response(invoice_row(invoice_for(ctx, pk)))

    def put(self, request, pk):
        ctx, data = context(request), validated(inputs.InvoiceInput, request)
        invoice = invoice_for(ctx, pk)
        require(str(invoice.ledger_id) == str(data["ledgerId"]), "不允许跨账套修改发票", code="CROSS_LEDGER")
        return item_response(execute(ctx, invoice.ledger_id, data["operationId"], data, lambda: save_invoice(ctx, data, invoice_for(ctx, pk, lock=True))))


class InvoiceVoidView(APIView):
    def post(self, request, pk):
        ctx, data = context(request), validated(inputs.InvoiceVoidInput, request)
        invoice = invoice_for(ctx, pk)
        return item_response(execute(ctx, invoice.ledger_id, data["operationId"], data, lambda: void_invoice(ctx, invoice_for(ctx, pk, lock=True), data["reason"], data.get("expectedVersion"))))


class InvoiceAllocationView(APIView):
    def post(self, request, pk):
        ctx, data = context(request), validated(inputs.InvoiceAllocationInput, request); data["invoiceId"] = pk
        invoice = invoice_for(ctx, pk)
        return item_response(execute(ctx, invoice.ledger_id, data["operationId"], data, lambda: allocate_invoice(ctx, data)), status=201)


class InvoiceReviewView(APIView):
    def post(self, request, pk):
        ctx = context(request)
        ctx.require_finance()
        data = validated(inputs.ReviewInput, request); invoice = invoice_for(ctx, pk)
        return item_response(execute(ctx, invoice.ledger_id, data["operationId"], data, lambda: review_invoice(ctx, invoice_for(ctx, pk, lock=True), data)))


class RequestCollection(APIView):
    def get(self, request):
        if request.query_params.get("flowVersion") == "3":
            from .v3_reads import page
            return page(context(request), "requests", request.query_params)
        ctx = context(request); ctx.require_settlement(); query = requests_for(ctx).order_by('-created_at','id')
        if request.query_params.get("ledgerId"): query = query.filter(ledger_id=request.query_params["ledgerId"])
        queue = request.query_params.get("queue")
        if queue == "mine":
            query = query.filter(status="pool")
        elif queue == "returned": query = query.filter(status="returned")
        elif queue == "due": query = query.filter(status__in=["pool", "running", "partial"], expected_payment_date__range=(timezone.localdate(), timezone.localdate() + timedelta(days=3)))
        elif queue == "overdue": query = query.filter(status__in=["pool", "running", "partial"], expected_payment_date__lt=timezone.localdate())
        elif queue == "invoice":
            from django.db.models import Sum, F
            from django.db.models import Q
            query = query.exclude(status__in=["withdrawn", "returned", "cancelled"]).filter(invoice_due_date__lt=timezone.localdate()).annotate(evidence=Sum("invoice_usages__amount", filter=Q(invoice_usages__invoice__status="verified")))
            query = query.filter(Q(evidence__isnull=True) | Q(evidence__lt=F("amount")))
        return page_response(request, query, request_row)

    def post(self, request):
        ctx, data = context(request), validated(inputs.RequestInput, request)
        return item_response(execute(ctx, data["ledgerId"], data["operationId"], data, lambda: create_request(ctx, data)), status=201)


class RequestDetail(APIView):
    def get(self, request, pk):
        ctx = context(request)
        ctx.require_settlement()
        row = request_for(ctx, pk)
        return item_response({**request_row(row), "history": request_history(row)})


class RequestInvoices(APIView):
    def post(self, request, pk):
        ctx, data = context(request), validated(inputs.ProvideInvoiceInput, request)
        row = request_for(ctx, pk)
        return item_response(execute(ctx, row.ledger_id, data["operationId"], data,
                                     lambda: provide_invoices(ctx, request_for(ctx, pk, lock=True), data)))


class DraftCollection(APIView):
    def get(self, request):
        if request.query_params.get("flowVersion") == "3":
            from .v3_reads import page
            return page(context(request), "drafts", request.query_params)
        ctx = context(request); ctx.require_settlement()
        query = drafts_for(ctx)
        if request.query_params.get("ledgerId"):
            query = query.filter(ledger_id=request.query_params["ledgerId"])
        return page_response(request, query, record)

    def post(self, request):
        ctx, data = context(request), validated(inputs.DraftInput, request)
        return item_response(execute(ctx, data["ledgerId"], data["operationId"], data, lambda: create_draft(ctx, data)), status=201)


class DraftDetail(APIView):
    def get(self, request, pk):
        ctx = context(request)
        return item_response(record(draft_for(ctx, pk)))

    def put(self, request, pk):
        ctx, data = context(request), validated(inputs.DraftInput, request)
        draft = draft_for(ctx, pk)
        require(str(draft.ledger_id) == str(data["ledgerId"]), "不允许跨账套修改草稿", code="CROSS_LEDGER")
        return item_response(execute(ctx, draft.ledger_id, data["operationId"], data, lambda: update_draft(ctx, draft_for(ctx, pk, lock=True), data)))


class DraftActionView(APIView):
    def post(self, request, pk):
        ctx, data = context(request), validated(inputs.DraftActionInput, request)
        draft = draft_for(ctx, pk)
        from .v3_payments import draft_action
        callback = lambda: draft_action(ctx, draft_for(ctx, pk, lock=True), data)
        return item_response(execute(ctx, draft.ledger_id, data["operationId"], data, callback))


class RequestTransitionView(APIView):
    def post(self, request, pk):
        ctx = context(request)
        data = validated(inputs.TransitionInput, request)
        if data["action"] in {"accept", "return", "confirm-invoice-later"}:
            ctx.require_finance()
        row = request_for(ctx, pk)
        return item_response(execute(ctx, row.ledger_id, data["operationId"], data, lambda: transition_request(ctx, request_for(ctx, pk, lock=True), data)))


class TransactionCollection(APIView):
    def post(self, request, pk):
        ctx, data = context(request), validated(inputs.TransactionInput, request); row = request_for(ctx, pk)
        return item_response(execute(ctx, row.ledger_id, data["operationId"], data, lambda: register_transaction(ctx, request_for(ctx, pk, lock=True), data)), status=201)


class TransactionCorrectionView(APIView):
    def post(self, request, pk):
        ctx, data = context(request), validated(inputs.CorrectionInput, request); tx = transaction_for(ctx, pk)
        return item_response(execute(ctx, tx.ledger_id, data["operationId"], data, lambda: correct_transaction(ctx, transaction_for(ctx, pk, lock=True), data)), status=201)


class AdjustmentCollection(APIView):
    def post(self, request):
        ctx, data = context(request), validated(inputs.AdjustmentInput, request); order = order_for(ctx, data["purchaseOrderId"])
        return item_response(execute(ctx, order.ledger_id, data["operationId"], data, lambda: add_adjustment(ctx, data)), status=201)


class RefundCollection(APIView):
    def post(self, request):
        ctx, data = context(request), validated(inputs.RefundInput, request); order = order_for(ctx, data["purchaseOrderId"])
        return item_response(execute(ctx, order.ledger_id, data["operationId"], data, lambda: receive_refund(ctx, data)), status=201)


class RequestBatchView(APIView):
    def post(self, request):
        ctx, data = context(request), validated(__import__(__package__+".v3_inputs",fromlist=["GroupInput"]).GroupInput, request)
        ctx.require_settlement()
        return item_response(execute(ctx, data["ledgerId"], data["operationId"], data, lambda: __import__(__package__+".v3_groups",fromlist=["submit"]).submit(ctx, data)), status=201)


class RedInvoiceView(APIView):
    def post(self, request, pk):
        ctx, data = context(request), validated(inputs.RedInvoiceInput, request)
        row = PayableAdjustment.objects.filter(pk=pk).first()
        require(row is not None, "扣减记录不存在", code="NOT_FOUND", status=404)
        order = order_for(ctx, row.purchase_order_id)
        return item_response(execute(ctx, order.ledger_id, data["operationId"], data, lambda: record_red_invoice(ctx, pk, data)))


class BatchCollection(APIView):
    def get(self, request):
        ctx = context(request); ctx.require_settlement()
        query = PaymentBatch.objects.filter(ledger_id__in=settlement_ledgers(ctx))
        if request.query_params.get("ledgerId"):
            query = query.filter(ledger_id=request.query_params["ledgerId"])
        return page_response(request, query, lambda row: {**record(row), "requestIds": [str(item.pk) for item in row.requests.all()]})

    def post(self, request):
        ctx, data = context(request), validated(inputs.BatchInput, request)
        ctx.require_settlement()

        def create():
            rows = list(requests_for(ctx).select_for_update().filter(pk__in=data["requestIds"], ledger_id=data["ledgerId"]))
            require(len(rows) == len(set(data["requestIds"])), "付款申请不存在、跨账套或无权访问", code="NOT_FOUND", status=404)
            require(all(row.status == "pool" for row in rows), "只有待财务核对申请可以组合批次")
            number = f"MJ-FK-BATCH-{timezone.localdate():%Y%m%d}-{PaymentBatch.objects.filter(ledger_id=data['ledgerId']).count()+1:03d}"
            batch = PaymentBatch.objects.create(ledger_id=data["ledgerId"], number=number, submitted_by_user_id=ctx.user_id, note=data.get("note", ""), created_by_user_id=ctx.user_id)
            for row in rows:
                row.batch = batch
                row.row_version += 1
                row.updated_by_user_id = ctx.user_id
                row.save(update_fields=["batch", "row_version", "updated_by_user_id", "updated_at"])
            return {"id": str(batch.pk), "number": batch.number, "requestIds": [str(row.pk) for row in rows], "version": str(batch.row_version)}

        return item_response(execute(ctx, data["ledgerId"], data["operationId"], data, create), status=201)


class BatchDetail(APIView):
    def get(self, request, pk):
        ctx = context(request); ctx.require_settlement()
        batch = PaymentBatch.objects.filter(pk=pk, ledger_id__in=settlement_ledgers(ctx)).first()
        require(batch is not None, "付款批次不存在或无权访问", code="NOT_FOUND", status=404)
        return item_response({**record(batch), "requests": [request_row(row) for row in batch.requests.all()]})
