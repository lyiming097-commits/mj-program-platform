"""Task-node timing changes only within a real business write transaction."""
from django.db import transaction
from django.utils import timezone

from ..settings.models import ProcurementNodePlan
from ..settings.timing import enter_node
from .archive_checks import evaluate
from .flow_progress import ONE, product_completion, task_completion
from .models import ProcurementTask

NODE_KEYS = {"intake_approval": "approval", **{key: key for key in (
    "pending", "purchase", "assembly", "quality", "warehouse", "shipping",
    "expense", "invoice", "payment", "archive",
)}}
# A first product can enter the next node while other products are still upstream.
NEXT_NODES = {"purchase": "assembly", "assembly": "quality", "quality": "warehouse",
              "warehouse": "shipping", "shipping": "expense", "expense": "invoice",
              "invoice": "payment"}


@transaction.atomic
def sync_task(ctx, task, *, entered=(), at=None):
    from .flow_timing_batch import defer_task_timing
    if at is None and defer_task_timing(task, entered):
        return
    task = ProcurementTask.objects.select_for_update(no_key=True).get(pk=task.pk)
    if not task.received_at or task.status in {"cancelled", "returned"}:
        return
    at = at or timezone.now()
    from .completion_read_model import prepare_task_progress
    task_products = prepare_task_progress(task)
    checks = evaluate(task)
    products = [product_completion(product) for product in task_products]
    ratios = task_completion(task, products=products, checks=checks)
    from .execution_modes import is_direct
    direct = is_direct(task)
    product_rows = [row for row in products if row.get('executionMode') != 'direct_purchase']
    skip_assembly = direct or bool(product_rows) and all(row['assembly']['skipped'] for row in product_rows)
    skipped = ({'purchase'} if direct else set()) | ({'assembly'} if skip_assembly else set())
    node_keys = {key: value for key, value in NODE_KEYS.items() if key not in skipped}
    active = set(entered)
    active.update(key for key, ratio in ratios.items() if ratio > 0 and key != "intake_approval" and key in node_keys)
    active.update(following for key, following in NEXT_NODES.items()
                  if ratios[key] > 0 and key not in skipped and following not in skipped)
    if skip_assembly and not direct:
        active.discard('assembly')
        if ratios['purchase'] > 0:
            active.add('quality')
    if all(row["done"] for row in checks):
        active.add("archive")
    from .flow_schedule import schedule_locked_task
    plan_rows = list(ProcurementNodePlan.objects.filter(
        object_type="procurementtask", object_id=task.pk).order_by("created_at", "id"))
    reviews = list(task.reviews.all())
    schedule_locked_task(ctx, task, progress=ratios, products=task_products, reviews=reviews, all_plans=plan_rows)
    plans = {row.node_key: row for row in sorted(plan_rows, key=lambda row: (row.created_at, row.pk))}
    # Historic receipt dates are known; never use today's date for this fact.
    if "pending" not in plans or not plans["pending"].started_at:
        review = max((row for row in reviews if row.status == "approved" and row.reviewed_at),
                     key=lambda row: row.round_no, default=None)
        plan = enter_node(task, "pending", ctx, at=review.reviewed_at if review else task.received_at)
        if plan:
            plans["pending"] = plan
    for initial in (("quality",) if direct else ("purchase",)):
        if initial in node_keys and (initial not in plans or not plans[initial].started_at):
            plan = enter_node(task, initial, ctx, at=task.received_at)
            if plan:
                plans[initial] = plan
    for key in active:
        current = plans.get(node_keys.get(key))
        if current and current.rules_snapshot.get("historicalCompletionUnknown") and ratios.get(key, 0) >= ONE:
            continue
        if key in node_keys and (node_keys[key] not in plans or not plans[node_keys[key]].started_at):
            plan = enter_node(task, node_keys[key], ctx, at=at)
            if plan:
                plans[node_keys[key]] = plan
    for node_id, key in node_keys.items():
        plan = plans.get(key)
        if not plan or node_id == "intake_approval" or node_id == 'assembly' and skip_assembly:
            continue
        completed = ratios[node_id] >= ONE
        if completed and plan.rules_snapshot.get("historicalCompletionUnknown"):
            continue
        if not completed and plan.rules_snapshot.pop("historicalCompletionUnknown", False):
            plan.save(update_fields=["rules_snapshot", "updated_at"])
        # Rework reopens the original plan without moving its deadline.
        if completed and not plan.completed_at:
            from .receipts import receipt_summary
            plan.completed_at = (receipt_summary(task)["completedAt"] or task.received_at) if node_id == "pending" else at
        elif not completed and plan.completed_at:
            plan.completed_at = None
        else:
            continue
        plan.save(update_fields=["completed_at", "updated_at"])
