"""Explicit repair from saved events; never invoked by a read request."""
from django.db import transaction

from ..settings.models import ProcurementNodePlan
from ..settings.timing import enter_node
from ..workshops.models import ProductionReport
from .closeout_projection import facts
from .flow_progress import ONE, task_completion
from .models import ProcurementTask, TaskArchive


def candidates(task):
    starts, finishes = {}, {}

    def add(key, *values):
        dates = [value for value in values if value]
        if dates:
            starts[key] = min([starts[key], *dates]) if key in starts else min(dates)

    review = task.reviews.order_by("-round_no").first()
    if review:
        add("approval", review.created_at)
        if review.reviewed_at and review.status in {"approved", "returned"}:
            finishes["approval"] = review.reviewed_at
        if review.status == "approved":
            add("pending", review.reviewed_at)
    if not task.received_at:
        return starts, finishes, str(review.round_no) if review else "initial"
    add("pending", task.received_at if "pending" not in starts else None)
    finishes["pending"] = task.received_at
    add("purchase", task.received_at)
    for at in task.assembly_sheets.exclude(issued_at=None).values_list("issued_at", flat=True):
        add("assembly", at)
    for at in ProductionReport.objects.filter(task__procurement_task=task,
            task__assembly_line__isnull=False).values_list("created_at", flat=True):
        add("quality", at)
    data = facts(task)
    for row in data["warehouse"]:
        if row.kind == "finished_receipt" and row.received_quantity > 0:
            add("quality", row.as_of)
            if row.inspected_quantity or not row.inspection_required:
                add("warehouse", row.as_of)
            if row.qualified_quantity > 0:
                add("shipping", row.as_of)
        elif row.kind == "finished_issue" and row.qualified_quantity > 0:
            add("shipping", row.as_of)
            add("expense", row.as_of)
    if task.delivered_at:
        add("shipping", task.delivered_at)
        add("expense", task.delivered_at)
        finishes["shipping"] = task.delivered_at
    for expense in data["expenses"]:
        add("expense", expense.created_at)
    if data["flow"] and data["flow"].expense_confirmed_at:
        add("expense", data["flow"].expense_confirmed_at)
        add("invoice", data["flow"].expense_confirmed_at)
        finishes["expense"] = data["flow"].expense_confirmed_at
    for invoice in data["invoices"]:
        for at in invoice.allocations.values_list("created_at", flat=True):
            add("invoice", at)
        for at in invoice.reviews.filter(result="verified").values_list("created_at", flat=True):
            add("payment", at)
    for request in data["requests"]:
        add("payment", request.created_at)
    archive = TaskArchive.objects.filter(task=task).first()
    if archive:
        add("archive", archive.created_at)
        if archive.status == "completed":
            finishes["archive"] = archive.archived_at
    return starts, finishes, str(review.round_no) if review else "initial"


@transaction.atomic
def backfill(ctx, task, *, apply=False):
    task = ProcurementTask.objects.select_for_update(no_key=True).get(pk=task.pk)
    starts, finishes, review_cycle = candidates(task)
    from .flow_schedule import DELIVERY_NODES, delivery_anchor
    if not delivery_anchor(task):
        starts = {key: at for key, at in starts.items() if key not in DELIVERY_NODES}
    existing = {row.node_key: row for row in ProcurementNodePlan.objects.filter(
        object_type="procurementtask", object_id=task.pk).order_by("created_at", "id")}
    missing = {key: at for key, at in starts.items() if key not in existing or not existing[key].started_at}
    if not apply or not missing:
        return sorted(missing)
    ratios = task_completion(task)
    for key, at in missing.items():
        plan = enter_node(task, key, ctx, cycle=review_cycle if key in {"approval", "pending"} else "initial", at=at)
        if not plan:
            continue
        plan.completed_at = plan.completed_at or finishes.get(key)
        node_id = "intake_approval" if key == "approval" else key
        plan.rules_snapshot.update(backfilledFromEvent=True,
            historicalCompletionUnknown=ratios[node_id] >= ONE and not plan.completed_at)
        plan.save(update_fields=["completed_at", "rules_snapshot", "updated_at"])
    return sorted(missing)
