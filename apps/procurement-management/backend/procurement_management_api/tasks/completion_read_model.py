"""Batch request-local completion facts without loading BOM source documents.

The list and execution detail share the calculators in flow_progress. Prepared
relations belong to this read only; command services continue querying fresh data.
"""
from ..purchases.source_quantities import SOURCE_PREFETCH
from django.db.models import F, Prefetch, prefetch_related_objects

from ..bom.models import BomRun, BomRunLine, MaterialDisposition
from ..production.models import ProductionOrder
from ..purchases.models import PurchaseOrderLine
from ..purchases.finished_allocations import finished_allocations
from ..warehouse.models import WarehouseFeedback
from ..warehouse_sync.models import WarehouseExternalFact
from ..warehouse_sync.reservations.models import WarehouseReservationOwner
from ..workshops.models import WorkshopTask
from .models import TaskArchive, TaskFlowCommand, TaskNodeRecord
from .closeout_read_model import prepare_financial_checks


def prepare_task_progress(task):
    """Load fresh progress facts after a command, or for a single task read."""
    from .models import TaskProduct

    feedback = WarehouseFeedback.objects.filter(is_current=True)
    products = TaskProduct.objects.select_related('item').order_by('line_no').prefetch_related(
        'assembly_targets',
        Prefetch('warehouse_feedbacks', queryset=feedback, to_attr='_read_current_feedbacks'))
    prefetch_related_objects([task], Prefetch('products', queryset=products), 'assignments', 'reviews')
    products = list(task.products.all())
    by_id = {product.pk: product for product in products}
    for product in products:
        product.task = task
        product._read_workshop_tasks = []
    workshops = WorkshopTask.objects.filter(allocations__task_product_id__in=by_id).distinct().select_related(
        'workshop', 'production_line', 'assembly_line').prefetch_related(
        'allocations', 'production_line__workshop_tasks', 'warehouse_requests')
    for workshop in workshops:
        for product_id in {allocation.task_product_id for allocation in workshop.allocations.all()} & by_id.keys():
            by_id[product_id]._read_workshop_tasks.append(workshop)
    prepare_bom_progress(products)
    prepare_completion([task])
    return products


def prepare_bom_progress(products):
    """Keep the latest preview for display and confirmed demand for kit readiness."""
    by_id = {row.pk: row for row in products}
    if not by_id:
        return
    runs = list(BomRun.objects.filter(task_product_id__in=by_id).only(
        "id", "task_product_id", "run_no", "split_key", "confirmed_at", "product_quantity").order_by("-run_no"))
    selected, confirmed = {}, set()
    for product in products:
        product._read_latest_runs = []
        product._read_confirmed_runs = []
        product._read_completion_dispositions = []
    for run in runs:
        product = by_id[run.task_product_id]
        run.task_product = product
        if not product._read_latest_runs:
            product._read_latest_runs = [run]
            selected[run.pk] = run
        key = (product.pk, run.split_key)
        if run.confirmed_at and key not in confirmed:
            product._read_confirmed_runs.append(run)
            selected[run.pk] = run
            confirmed.add(key)
    for run in selected.values():
        run._read_completion_lines = []
        run._read_positive_lines = []
    lines = {row.pk: row for row in BomRunLine.objects.filter(run_id__in=selected).only(
        "id", "run_id", "parent_line_id", "quantity", "item_id", "item_code", "unit", "source_level_path", "source_type")}
    for line in lines.values():
        line.run = selected[line.run_id]
        line._read_positive_dispositions = []
        line.run._read_completion_lines.append(line)
        if line.quantity > 0:
            line.run._read_positive_lines.append(line)
    feedback = WarehouseFeedback.objects.filter(is_current=True).defer("source_snapshot")
    purchase_lines = PurchaseOrderLine.objects.select_related("order").only(
        "id", "disposition_id", "quantity", "extra_stock_quantity", "order_id", "order__status").prefetch_related(
        Prefetch("warehouse_feedbacks", queryset=feedback, to_attr="_read_current_feedbacks"), 'allocations')
    production = ProductionOrder.objects.defer("progress_snapshot", "target_date_snapshot").prefetch_related("lines__workshop_tasks")
    dispositions = MaterialDisposition.objects.filter(bom_run_line__run__task_product_id__in=by_id, quantity__gt=0).select_related(
        "bom_run_line__run").defer("bom_run_line__source_snapshot", "bom_run_line__stock_snapshot", "bom_run_line__run__bom_source_snapshot").prefetch_related(
        *SOURCE_PREFETCH, Prefetch("purchase_lines", queryset=purchase_lines), Prefetch("production_drafts", queryset=production), "reservations")
    for disposition in dispositions:
        by_id[disposition.bom_run_line.run.task_product_id]._read_completion_dispositions.append(disposition)
        line = lines.get(disposition.bom_run_line_id)
        if line is not None:
            line._read_positive_dispositions.append(disposition)


def prepare_completion(tasks):
    """Load additional execution facts only for real tasks already being handled."""
    if not tasks:
        return
    products = [product for task in tasks for product in task.products.all()]
    by_id = {row.pk: row for row in products}
    current = WarehouseFeedback.objects.filter(is_current=True)
    allocations = finished_allocations().annotate(
        _assembly_order_status=F('order__status')).select_related("order_line__order").prefetch_related(
        Prefetch("order_line__warehouse_feedbacks", queryset=current, to_attr="_read_current_feedbacks"))
    prefetch_related_objects(products, "preparation_registrations")
    allocated_products = [product for task in tasks if getattr(task, "_read_has_direct_allocations", True)
                          for product in task.products.all()]
    allocated_ids = {product.pk for product in allocated_products}
    for product in products:
        if product.pk not in allocated_ids:
            product._read_direct_purchase_allocations = []
    prefetch_related_objects(allocated_products,
        Prefetch("purchaseallocation_set", queryset=allocations, to_attr="_read_direct_purchase_allocations"))
    prefetch_related_objects(tasks, "flow_state", Prefetch("archive_record",
        queryset=TaskArchive.objects.filter(status="completed"), to_attr="_read_completed_archives"))
    registrations = [row for product in products for row in product.preparation_registrations.all() if row.action == "stock"]
    commands = list(TaskFlowCommand.objects.filter(task_id__in=[row.pk for row in tasks],
        result__id__in=[str(row.pk) for row in registrations])) if registrations else []
    for product in products:
        product._read_reservation_owners = []
        product._read_inspections = []
        product._read_stock_commands = commands
    for owner in WarehouseReservationOwner.objects.filter(product_id__in=by_id):
        by_id[owner.product_id]._read_reservation_owners.append(owner)
    by_text_id = {str(key): row for key, row in by_id.items()}
    for row in TaskNodeRecord.objects.filter(task_id__in=[task.pk for task in tasks],
            node_id="assembly", kind="assembly-inspection"):
        product = by_text_id.get(row.result_object.get("productId"))
        if product is not None and row.task_id == product.task_id:
            product._read_inspections.append(row)
    split_products = {product.pk: product for product in products if any(row.split_key for row in product.assembly_targets.all())}
    for product in split_products.values():
        product._read_split_inbound_facts = []
    if split_products:
        for row in WarehouseExternalFact.objects.filter(target_kind="assembly_product", target_id__in=split_products,
                kind__in=("finished_inbound", "production_fact")):
            product = split_products.get(row.target_id)
            if product is not None and row.ledger_id == product.ledger_id:
                product._read_split_inbound_facts.append(row)
    prepare_financial_checks(tasks)
