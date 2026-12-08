"""Original display facts are valid only until the seeded aggregate changes."""
from .common import SOURCE
from ..shared.reading import read_rows


def task_view(task, ctx):
    if task.row_version != 1:
        return None
    source = next(iter(read_rows(task, "prototype_sources", task.sources.select_related("document"))), None)
    if source is None or source.document.source_app != SOURCE or source.document.row_version != 1:
        return None
    if any(product.row_version != 1 for product in read_rows(task, "products", task.products.all())):
        return None
    if hasattr(task, "_read_has_execution"):
        return None if task._read_has_execution else source.document.source_snapshot.get("prototype")
    if task.workshop_tasks.exists() or task.assembly_sheets.exists():
        return None
    if task.purchase_allocations.exists() or task.production_orders.exists() or task.warehouse_feedbacks.exists():
        return None
    return source.document.source_snapshot.get("prototype")


def purchase_view(order):
    if order.row_version != 1 or order.header.get("source") != SOURCE:
        return None
    cached = getattr(order, "_prefetched_objects_cache", {})
    lines, returns = cached.get("lines"), cached.get("returns")
    changed_lines = (any(line.row_version != 1 for line in lines) if lines is not None
                     else order.lines.exclude(row_version=1).exists())
    if changed_lines or order.followups.count() != 1:
        return None
    changed_feedback = (any(fact.source_revision > 1 for line in lines for fact in line.warehouse_feedbacks.all())
                        if lines is not None else order.lines.filter(warehouse_feedbacks__source_revision__gt=1).exists())
    if changed_feedback:
        return None
    changed_returns = (any(row.created_by_user_id != "prototype-seed:v2.3" or row.row_version != 1 for row in returns)
                       if returns is not None else order.returns.exclude(created_by_user_id="prototype-seed:v2.3").exists()
                       or order.returns.exclude(row_version=1).exists())
    if changed_returns:
        return None
    return order.header.get("prototype")
