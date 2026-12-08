"""Resolve domain writes to their affected procurement tasks, never on GET."""
from django.db.models import Q

from ..settings.timing import enter_node, finish_node
from .flow_timing import sync_task
from .models import ProcurementTask


def related_tasks(obj):
    model = obj._meta.model_name
    if model == "procurementtask":
        return ProcurementTask.objects.filter(pk=obj.pk)
    if model == "purchaseorder":
        return ProcurementTask.objects.filter(purchase_allocations__order=obj).distinct()
    if model == "purchaseexpense":
        return ProcurementTask.objects.filter(Q(expense_allocations__expense=obj)
            | Q(purchase_allocations__order__expense_allocations__expense=obj)).distinct()
    if model == "inputinvoice":
        return ProcurementTask.objects.filter(
            Q(purchase_allocations__order__invoice_allocations__invoice=obj)
            | Q(expense_allocations__expense__invoice_allocations__invoice=obj)
            | Q(purchase_allocations__order__expense_allocations__expense__invoice_allocations__invoice=obj)).distinct()
    if model == "paymentrequest":
        condition = (
            Q(purchase_allocations__order__payment_request_lines__request=obj)
            | Q(expense_allocations__expense__payment_request_lines__request=obj)
            | Q(purchase_allocations__order__expense_allocations__expense__payment_request_lines__request=obj)
        )
        if obj.purchase_order_id:
            condition |= Q(purchase_allocations__order_id=obj.purchase_order_id)
        if obj.expense_id:
            condition |= Q(expense_allocations__expense_id=obj.expense_id) | Q(purchase_allocations__order__expense_allocations__expense_id=obj.expense_id)
        return ProcurementTask.objects.filter(condition).distinct()
    if model in {"workshoptask", "assemblysheet"}:
        return ProcurementTask.objects.filter(pk=obj.procurement_task_id if model == "workshoptask" else obj.task_id)
    return ProcurementTask.objects.none()


def sync_related(ctx, obj, *, entered=()):
    for task in related_tasks(obj).order_by("pk"):
        sync_task(ctx, task, entered=entered)


def on_action(ctx, obj, action, detail):
    model = obj._meta.model_name
    if model == "procurementtask":
        if action in {"intake_approve", "intake_return"}:
            review = obj.reviews.order_by("-round_no").first()
            if review and review.reviewed_at:
                # Imported/repaired rounds may not have a started approval plan.
                enter_node(obj, "approval", ctx, cycle=review.round_no, at=review.created_at)
                finish_node(obj, "approval", cycle=review.round_no, at=review.reviewed_at)
                if action == "intake_approve":
                    enter_node(obj, "pending", ctx, cycle=review.round_no, at=review.reviewed_at)
        if action in {"intake_return", "source_change_request", "assignments_changed"}:
            finish_node(obj, "pending")
        entered = {"receive": ("purchase",), "task_flow_technical": ("purchase",),
                   "task_flow_preparation": ("purchase",), "task_flow_finished-inbound": ("purchase",), "task_flow_assembly": ("assembly", "quality"),
                   "task_flow_preparation-update": ("purchase",), "task_flow_split": ("purchase",),
                   'manual_production_completion': ('purchase',),
                   'task_flow_assembly-completion': ('assembly', 'quality'),
                   "task_flow_assembly-inspection": ("quality",), "task_flow_expense": ("expense",),
                   "task_flow_expense-confirmation": ("expense",), "task_flow_no-external-purchase": (),
                   "archive": ("archive",)}.get(action)
        if entered is not None:
            sync_task(ctx, obj, entered=entered)
    elif model == "assemblysheet" and action == "dispatch_assembly":
        sync_related(ctx, obj, entered=("assembly",))
    elif model == "workshoptask" and action in {"issue", "report", "handoff"}:
        sync_related(ctx, obj, entered=("assembly",) if obj.assembly_line_id else ("purchase",))
    # These transitions change the contract/approval records, not product,
    # arrival or settlement completion. Order-level plans are handled above
    # by settings.timing; keep task recalculation for fact-changing actions.
    elif model == "purchaseorder" and action not in {"generate_contract", "submit_contract"}:
        sync_related(ctx, obj, entered=("purchase",))


def sync_warehouse(ctx, feedback):
    if feedback.order_line_id:
        sync_related(ctx, feedback.order_line.order, entered=("purchase",))
    elif feedback.production_line_id:
        sync_task(ctx, feedback.production_line.order.task, entered=("purchase",))
    elif feedback.task_product_id:
        node = "shipping" if feedback.kind == "finished_issue" else "quality"
        sync_task(ctx, feedback.task_product.task, entered=(node,))
    elif feedback.task_id:
        sync_task(ctx, feedback.task, entered=("shipping",))
