"""Completion facts shared by the execution axis and its persisted timing.

Keep full precision until presentation: a nearly finished product must not close
an order's node, and progress must not depend on the reader's finance role.
"""
from decimal import Decimal

from ..workshops.progress import product_progress
from ..shared.reading import read_rows
from .archive_checks import evaluate
from .flow_inspection import product_inspections
from .flow_preparation import preparation_summary
from .models import TaskArchive, TaskFlowState
from ..assembly.requirements import target_completion, summarize as assembly_summary

ZERO = Decimal(0)
ONE = Decimal(1)


def percent(ratio):
    return 100 if ratio >= ONE else min(99, round(ratio * 100))


def product_completion(product, *, workshops=None):
    from .execution_modes import is_direct
    if is_direct(product):
        from .direct_purchase_progress import completion
        return completion(product)
    targets = list(product.assembly_targets.all())
    children = [row for row in targets if row.split_key]
    preparations = {child.split_key: preparation_summary(product, child.split_key, child.required_quantity)
                    for child in children} if children else {'': preparation_summary(product)}
    preparation = sum((row['kitRatio'] for row in preparations.values()), ZERO)/len(preparations)
    material_progress = sum((row['progressRatio'] for row in preparations.values()), ZERO)/len(preparations)
    planned_kit = sum((row['plannedKitRatio'] for row in preparations.values()), ZERO)/len(preparations)
    workshops = workshops if workshops is not None else product_progress(product)
    assembly_targets = {target.split_key if target else '': target_completion(product, target, workshops)
                        for target in children or [next((row for row in targets if not row.split_key), None)]}
    assembly = assembly_summary(list(assembly_targets.values()))
    facts = list(read_rows(product, "current_feedbacks", product.warehouse_feedbacks.filter(is_current=True)))
    receipts = [row for row in facts if row.kind == "finished_receipt"]
    issues = [row for row in facts if row.kind == "finished_issue"]
    local_quality = sum((Decimal(row["quantity"]) for row in product_inspections(product)
                         if row["decision"] == "pass"), ZERO)
    quality_total = sum((child.required_quantity for child in children), ZERO) or product.quantity
    return {
        "executionMode": "product_flow",
        "children": children,
        "preparations": preparations,
        "assembly": assembly,
        "assemblyTargets": assembly_targets,
        "materialProgress": material_progress,
        "plannedKit": planned_kit,
        "actualKit": preparation,
        "ratios": {
            # Preparation is arranged once every component is covered. Assembly
            # keeps its own checks against actual material receipts/handoffs.
            "purchase": planned_kit,
            "assembly": assembly['ratio'],
            "quality": min(ONE, sum((row.inspected_quantity if row.inspection_required else row.received_quantity
                                     for row in receipts), ZERO) / product.quantity)
                       if receipts else min(ONE, local_quality / quality_total),
            "warehouse": min(ONE, sum((Decimal(str((row.source_snapshot or {}).get("postedQuantity", row.qualified_quantity)))
                                       for row in receipts), ZERO) / product.quantity),
            "shipping": ONE if product.task.delivered_at else min(ONE, sum((row.qualified_quantity for row in issues), ZERO) / product.quantity),
        },
    }


def task_completion(task, *, products=None, checks=None):
    products = products if products is not None else [
        product_completion(product) for product in task.products.select_related("item", "task")
    ]
    ratios = {}
    for key in ("purchase", "assembly", "quality", "warehouse", "shipping"):
        applicable = [row for row in products if key not in {"purchase", "assembly"}
                      or row.get("executionMode") != "direct_purchase"]
        if key == "assembly":
            required = [row for row in applicable if row["assembly"]["required"]]
            ratios[key] = sum((row["ratios"][key] for row in required), ZERO) / len(required) if required else ONE if applicable else ZERO
        else:
            ratios[key] = sum((row["ratios"].get(key, ZERO) for row in applicable), ZERO) / len(applicable) if applicable else ZERO
    latest = max(read_rows(task, "reviews", task.reviews.all()), key=lambda row: row.round_no, default=None)
    flow = next(iter(read_rows(task, "flow_state", TaskFlowState.objects.filter(task=task))), None)
    expense_done = bool(flow and flow.expense_confirmed_at)
    has_purchases = (task._read_has_active_purchases if hasattr(task, "_read_has_active_purchases")
                     else task.purchase_allocations.exclude(order__status="cancelled").exists()) if expense_done and not flow.no_external_purchase else False
    financial_ready = expense_done and (bool(flow.no_external_purchase) or has_purchases)
    checks = {row["label"]: row["done"] for row in (
        checks if checks is not None else evaluate(task) if financial_ready else [])}
    from .receipts import receipt_summary
    receipts = receipt_summary(task)
    receipt_ratio = Decimal(receipts["received"]) / receipts["total"] if receipts["total"] else ZERO
    if not task.assignments.exists() and task.received_at:
        receipt_ratio = ONE
    ratios.update(
        intake_approval=ONE if task.received_at or latest and latest.status == "approved" else ZERO,
        pending=receipt_ratio,
        expense=ONE if expense_done else ZERO,
        invoice=ONE if financial_ready and checks.get("货款与辅费发票") else ZERO,
        payment=ONE if financial_ready and checks.get("货款与辅费付款") else ZERO,
        archive=ONE if any(read_rows(task, "completed_archives", TaskArchive.objects.filter(task=task, status="completed"))) else ZERO,
    )
    return ratios
