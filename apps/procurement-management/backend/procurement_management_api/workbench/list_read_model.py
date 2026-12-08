"""Request-local facts for lists, without document bodies or BOM source snapshots."""
from collections import defaultdict

from django.db.models import Exists, OuterRef, Prefetch, prefetch_related_objects

from ..demands.models import DemandLine
from ..purchases.models import PurchaseAllocation
from ..purchases.finished_allocations import finished_allocations
from ..tasks.models import TaskProduct, TaskSource, IntakeReview
from ..tasks.read_model import task_read_query
from ..tasks.completion_read_model import prepare_bom_progress, prepare_completion
from ..prototype_seed.common import SOURCE
from .list_history import history_projection
from ..warehouse.models import WarehouseFeedback
from ..workshops.models import WorkshopTask


def list_tasks(query):
    tasks = list(task_read_query(query).select_related("ledger").annotate(_read_has_active_purchases=Exists(
        PurchaseAllocation.objects.filter(task_id=OuterRef("pk")).exclude(order__status="cancelled")),
        _read_has_direct_allocations=Exists(finished_allocations().filter(task_id=OuterRef("pk"))))
        .defer("target_date_snapshot","note","received_note").order_by("created_at", "id"))
    if not tasks:
        return tasks
    feedback = WarehouseFeedback.objects.filter(is_current=True)
    products = TaskProduct.objects.select_related("item").defer("custom_requirements", "note").order_by("line_no").prefetch_related(
        "assembly_targets",
        Prefetch("warehouse_feedbacks", queryset=feedback, to_attr="_read_current_feedbacks"))
    # DemandLine bodies and source snapshots are deliberately excluded. Only
    # the historical display projection is read separately below.
    sources = TaskSource.objects.select_related("document").defer(
        "document__source_snapshot", "document__detail_template_snapshot").order_by("document_id")
    prefetch_related_objects(tasks, Prefetch("products", queryset=products),
        Prefetch("sources", queryset=sources), "assignments",
        Prefetch("reviews", queryset=IntakeReview.objects.defer("source_versions","assignment_snapshot","reason","invalidation_reason").order_by("round_no")))
    documents = {source.document_id for task in tasks for source in task.sources.all()}
    from ..demands.models import DemandDocument
    original = {pk:{key:value for key,value in display.items() if value is not None}
        for pk,display in DemandDocument.objects.filter(pk__in=documents,source_app=SOURCE,source_snapshot__has_key="prototype")
        .annotate(_display=history_projection()).values_list("id","_display")}
    source_lines = defaultdict(dict)
    for line in DemandLine.objects.filter(document_id__in=documents).values(
        "document_id", "line_no", "item_code", "item_name", "model", "unit", "quantity",
        "material_attribute", "sales_type", "requested_due_date"):
        source_lines[line["document_id"]][line["line_no"]] = line
    by_product = {p.pk: p for task in tasks for p in task.products.all()}
    prepare_bom_progress(list(by_product.values()))
    for p in by_product.values():
        p._read_workshop_tasks = []
    workshops = WorkshopTask.objects.filter(allocations__task_product_id__in=by_product).distinct().select_related(
        "workshop", "production_line", "assembly_line").prefetch_related("allocations", "production_line__workshop_tasks")
    for workshop in workshops:
        for product_id in {row.task_product_id for row in workshop.allocations.all()}:
            if product_id in by_product:
                by_product[product_id]._read_workshop_tasks.append(workshop)
    for task in tasks:
        for product in task.products.all():
            product.task = task
        first=next(iter(sorted(task.sources.all(),key=lambda source:(source.created_at,source.pk))),None)
        task._list_original = (original.get(first.document_id) if first and first.document.source_app==SOURCE
            and first.document.row_version==1 and task.row_version==1 and not task._read_has_execution
            and all(p.row_version==1 for p in task.products.all()) else None)
        task._list_source_lines = source_lines
    prepare_completion([task for task in tasks if task.received_at])
    return tasks
