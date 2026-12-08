"""Batch the complete task projection for the current authorized page only.

Prepared objects are local to this read. Never pass them into command services:
approval and receipt must compute their signatures from fresh locked objects.
"""
from collections import defaultdict

from django.db.models import Exists, OuterRef, Prefetch, prefetch_related_objects

from ..assembly.models import AssemblySheet
from ..attachments.models import AttachmentLink
from ..bom.models import BomRun, BomRunLine, MaterialDisposition
from ..demands.models import DemandLine
from ..production.models import ProductionOrder
from ..purchases.models import PurchaseAllocation, PurchaseOrderLine
from ..purchases.source_quantities import SOURCE_PREFETCH
from ..settings.models import ProcurementNodePlan
from ..warehouse.models import WarehouseFeedback
from ..workshops.models import WorkshopTask
from .models import IntakeReview, TaskAssignment, TaskNodeRecord, TaskProduct, TaskSource


def task_read_query(query):
    return query.annotate(_read_has_execution=(
        Exists(WorkshopTask.objects.filter(procurement_task_id=OuterRef("pk")))
        | Exists(AssemblySheet.objects.filter(task_id=OuterRef("pk")))
        | Exists(PurchaseAllocation.objects.filter(task_id=OuterRef("pk")))
        | Exists(ProductionOrder.objects.filter(task_id=OuterRef("pk")))
        | Exists(WarehouseFeedback.objects.filter(task_id=OuterRef("pk")))
    ))


def prepare_task_page(rows):
    if not rows:
        return
    current_feedbacks = WarehouseFeedback.objects.filter(is_current=True)
    purchases = PurchaseOrderLine.objects.prefetch_related(Prefetch(
        "warehouse_feedbacks", queryset=current_feedbacks, to_attr="_read_current_feedbacks"))
    dispositions = MaterialDisposition.objects.filter(quantity__gt=0).prefetch_related(
        *SOURCE_PREFETCH, "production_drafts__lines__workshop_tasks",
        Prefetch("purchase_lines", queryset=purchases),
    )
    lines = BomRunLine.objects.filter(quantity__gt=0).prefetch_related(Prefetch(
        "dispositions", queryset=dispositions, to_attr="_read_positive_dispositions"))
    latest_runs = BomRun.objects.order_by("-run_no")[:1].prefetch_related(Prefetch(
        "lines", queryset=lines, to_attr="_read_positive_lines"))
    products = TaskProduct.objects.select_related("series").order_by("line_no").prefetch_related(
        "assembly_targets",
        Prefetch("bom_runs", queryset=latest_runs, to_attr="_read_latest_runs"),
        Prefetch("warehouse_feedbacks", queryset=current_feedbacks, to_attr="_read_current_feedbacks"),
    )
    sources = TaskSource.objects.select_related("document").order_by("document_id").prefetch_related(
        Prefetch("document__lines", queryset=DemandLine.objects.order_by("line_no")),
        "document__task_links",
    )
    prefetch_related_objects(rows,
        Prefetch("products", queryset=products),
        Prefetch("sources", queryset=sources),
        Prefetch("assignments", queryset=TaskAssignment.objects.order_by("task_product_id"), to_attr="_read_signature_assignments"),
        "assignments", "source_changes",
        Prefetch("reviews", queryset=IntakeReview.objects.order_by("round_no")),
        Prefetch("warehouse_feedbacks", queryset=current_feedbacks, to_attr="_read_current_feedbacks"),
    )
    tasks = {task.pk: task for task in rows}
    products = {p.pk: p for task in rows for p in task.products.all()}
    documents = [link.document for task in rows for link in task.sources.all()]
    attachments = defaultdict(list)
    for link in AttachmentLink.objects.filter(object_type="demand", object_id__in={doc.pk for doc in documents}).select_related("attachment").order_by("attachment_id"):
        attachments[link.object_id].append(link.attachment)
    for doc in documents:
        doc._read_attachments = attachments[doc.pk]
    for task in rows:
        task._read_prototype_sources = sorted(task.sources.all(), key=lambda link: (link.created_at, link.pk))
        task._read_node_plans = []
    for plan in ProcurementNodePlan.objects.filter(object_type="procurementtask", object_id__in=tasks).order_by("started_at", "id"):
        tasks[plan.object_id]._read_node_plans.append(plan)
    for product in products.values():
        product._read_workshop_tasks = []
        product._read_inspections = []
    workshops = WorkshopTask.objects.filter(allocations__task_product_id__in=products).distinct().select_related(
        "workshop", "production_line", "assembly_line").prefetch_related("allocations", "production_line__workshop_tasks", 'warehouse_requests')
    for workshop in workshops:
        for product_id in {row.task_product_id for row in workshop.allocations.all()}:
            if product_id in products:
                products[product_id]._read_workshop_tasks.append(workshop)
    by_id = {str(key): value for key, value in products.items()}
    for inspection in TaskNodeRecord.objects.filter(task_id__in=tasks, node_id="assembly", kind="assembly-inspection").order_by("created_at"):
        product = by_id.get(inspection.result_object.get("productId"))
        if product is not None and product.task_id == inspection.task_id:
            product._read_inspections.append(inspection)
