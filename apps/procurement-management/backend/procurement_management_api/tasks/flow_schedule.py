"""Task plans count backwards from archive, independently of execution."""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from ..settings.models import ProcurementNodePlan
from ..settings.resolver import resolve
from .models import ProcurementTask

# Parallel material purchasing/production remain inside the preparation stage;
# their lead times must not be summed as additional sequential task stages.
PRODUCT_DELIVERY_NODES = ("approval", "pending", "purchase", "assembly", "quality", "warehouse", "shipping",
                  "expense", "invoice", "payment", "archive")

DELIVERY_NODES = PRODUCT_DELIVERY_NODES
SCHEDULE_NODES = PRODUCT_DELIVERY_NODES
DIRECT_DELIVERY_NODES = tuple(key for key in PRODUCT_DELIVERY_NODES if key not in {"purchase", "assembly"})


def delivery_anchor(task, *, products=None):
    dates = [task.required_delivery_date, task.confirmed_delivery_date]
    dates.extend((product.required_date for product in products) if products is not None else
                 task.products.exclude(required_date=None).values_list("required_date", flat=True))
    return min((date for date in dates if date), default=None)


def delivery_dates(anchor, days, nodes=PRODUCT_DELIVERY_NODES):
    dates = {}
    deadline = anchor
    for key in reversed(nodes):
        start = deadline - timedelta(days=days[key])
        dates[key] = (start, deadline)
        deadline = start
    return dates


def _duration_baseline(task, existing, review_cycle):
    baseline_nodes = DIRECT_DELIVERY_NODES if task.execution_mode == "direct_purchase" else DELIVERY_NODES
    snapshots = [row.rules_snapshot for row in existing.values()
                 if row.rules_snapshot.get("scheduleDirection") == "backward"]
    # An earlier review round may still carry the old seven-node baseline.
    # Prefer the full archive baseline so later settings cannot move any stage.
    complete = next((snapshot for snapshot in snapshots
                     if all(key in snapshot.get("deliveryNodeDays", {}) for key in baseline_nodes)), None)
    if complete:
        return {key: complete["deliveryNodeDays"][key] for key in baseline_nodes}, complete["globalVersion"]
    baseline = snapshots[0] if snapshots else {}
    frozen = baseline.get("deliveryNodeDays", {})
    settings = resolve(task.ledger_id)
    days = {}
    for key in baseline_nodes:
        legacy = existing.get((key, review_cycle if key in {"approval", "pending"} else "initial"))
        days[key] = frozen.get(key, legacy.standard_days if legacy else settings["data"]["workflow"]["nodeDays"][key])
    return days, baseline.get("globalVersion", settings["globalVersion"])


@transaction.atomic
def schedule_delivery(ctx, task, *, apply=True, cycle=None, progress=None):
    """Freeze the whole delivery baseline on a write; optionally preview repair.

    A changed requirement moves the baseline using its original duration
    snapshot. Starting late, rework and changes to defaults never move it.
    """
    task = ProcurementTask.objects.select_for_update(no_key=True).get(pk=task.pk)
    return schedule_locked_task(ctx, task, apply=apply, cycle=cycle, progress=progress)


def schedule_locked_task(ctx, task, *, apply=True, cycle=None, progress=None,
                         products=None, reviews=None, all_plans=None):
    """Schedule with the task lock already held, reusing fresh progress data."""
    from .execution_modes import is_direct
    nodes = DIRECT_DELIVERY_NODES if is_direct(task) else PRODUCT_DELIVERY_NODES
    anchor = delivery_anchor(task, products=products)
    if not anchor:
        return {}, []
    review = (max(reviews, key=lambda row: row.round_no, default=None) if reviews is not None
              else task.reviews.order_by("-round_no").first())
    review_cycle = str(cycle if cycle and cycle != "initial" else review.round_no if review else "initial")
    candidates = all_plans if all_plans is not None else ProcurementNodePlan.objects.filter(
        object_type="procurementtask", object_id=task.pk, node_key__in=SCHEDULE_NODES).order_by("created_at", "id")
    existing = {(row.node_key, row.cycle_key): row for row in candidates if row.node_key in SCHEDULE_NODES}
    days, version = _duration_baseline(task, existing, review_cycle)
    dates = delivery_dates(anchor, days, nodes)
    completion = {}
    if apply and task.received_at and any(
        (key, review_cycle if key in {"approval", "pending"} else "initial") not in existing
        for key in nodes
    ):
        from .flow_progress import task_completion
        completion = progress if progress is not None else task_completion(task)
    plans, changed = {}, []
    for key in nodes:
        cycle_key = review_cycle if key in {"approval", "pending"} else "initial"
        plan = existing.get((key, cycle_key))
        start, deadline = dates[key]
        plans[key] = plan
        if (plan and plan.rules_snapshot.get("scheduleDirection") == "backward"
                and plan.rules_snapshot.get("scheduleEnd") == "archive"
                and plan.rules_snapshot.get("deliveryNodeDays") == days
                and plan.rules_snapshot.get("deliveryAnchor") == anchor.isoformat()
                and plan.planned_start_date == start and plan.due_date == deadline):
            continue
        changed.append(key)
        if not apply:
            continue
        rules = dict(plan.rules_snapshot) if plan else {}
        if plan and "previousPlan" not in rules:
            rules["previousPlan"] = {"dueDate": plan.due_date.isoformat(),
                                     "plannedStart": plan.planned_start_date.isoformat() if plan.planned_start_date else None,
                                     "standardDays": plan.standard_days}
        rules.update(scheduleDirection="backward", scheduleEnd="archive", deliveryAnchor=anchor.isoformat(),
                     deliveryNodeDays=dict(days), globalVersion=version, standardDays=days[key], explicitDate=False)
        if not plan:
            if key not in {"approval", "pending"} and completion.get(key, 0) >= 1:
                rules["historicalCompletionUnknown"] = True
            plan = ProcurementNodePlan.objects.create(
                ledger_id=task.ledger_id, object_type="procurementtask", object_id=task.pk,
                node_key=key, cycle_key=cycle_key, planned_start_date=start, due_date=deadline,
                standard_days=days[key], rules_snapshot=rules, created_by_user_id=ctx.user_id)
            if all_plans is not None:
                all_plans.append(plan)
        else:
            plan.planned_start_date, plan.due_date = start, deadline
            plan.standard_days, plan.rules_snapshot = days[key], rules
            plan.save(update_fields=["planned_start_date", "due_date", "standard_days", "rules_snapshot", "updated_at"])
        plans[key] = plan
    return plans, changed


@transaction.atomic
def start_delivery_node(ctx, task, key, *, cycle="initial", at=None):
    plans, _ = schedule_delivery(ctx, task, cycle=cycle)
    plan = plans.get(key)
    if plan and not plan.started_at:
        plan.started_at = at or timezone.now()
        plan.save(update_fields=["started_at", "updated_at"])
    return plan
