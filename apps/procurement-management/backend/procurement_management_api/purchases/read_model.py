"""Read-only purchase page preparation; command objects keep fresh relations."""
from decimal import Decimal

from django.db.models import Prefetch, prefetch_related_objects

from ..access.permissions import visible_purchases
from ..warehouse.models import WarehouseFeedback
from ..settings.models import ProcurementNodePlan
from .merge_models import PurchaseMergeSource
from .models import PurchaseOrderLine, PurchaseContractVersion, PurchaseReview, PurchaseAllocation


def prepare_purchase_page(rows, ctx):
    if not rows:
        return
    lines = PurchaseOrderLine.objects.order_by("line_no").prefetch_related(Prefetch("warehouse_feedbacks", queryset=WarehouseFeedback.objects.filter(is_current=True)), "allocations")
    prefetch_related_objects(rows,
        Prefetch("lines", queryset=lines),
        Prefetch("contract_versions", queryset=PurchaseContractVersion.objects.order_by("version_no")),
        Prefetch("reviews", queryset=PurchaseReview.objects.order_by("round_no")),
        Prefetch("merge_source", queryset=PurchaseMergeSource.objects.select_related("target")),
        Prefetch("merge_sources", queryset=PurchaseMergeSource.objects.select_related("source")),
        "warehouse_publication", Prefetch("allocations", queryset=PurchaseAllocation.objects.select_related("task", "task_product", "pre_purchase")), "followups", "returns__resolutions")
    linked_ids = set()
    by_id = {row.pk: row for row in rows}
    for row in rows:
        row._read_merge_source = getattr(row, "merge_source", None)
        row._read_warehouse_publication = getattr(row, "warehouse_publication", None)
        row._read_node_plans = []
        if row._read_merge_source:
            linked_ids.add(row._read_merge_source.target_id)
        linked_ids.update(link.source_id for link in row.merge_sources.all())
    allowed = set(visible_purchases(ctx).filter(pk__in=linked_ids).values_list("pk", flat=True)) if linked_ids else set()
    for plan in ProcurementNodePlan.objects.filter(object_type="purchaseorder", object_id__in=by_id).order_by("started_at", "id"):
        by_id[plan.object_id]._read_node_plans.append(plan)
    for row in rows:
        row._read_visible_merge_ids = allowed
        returns = list(row.returns.all())
        for line in row.lines.all():
            facts = list(line.warehouse_feedbacks.all())
            line._read_warehouse_fact = next((fact for fact in facts if fact.is_current), None)
            fact = line._read_warehouse_fact
            used = sum((item.quantity for item in returns if item.order_line_id == line.pk and item.status != "cancelled"), Decimal(0))
            line._read_return_available = (max(Decimal(0), min(fact.received_quantity, fact.abnormal_quantity) - used)
                if fact and row._read_warehouse_publication is None else Decimal(0))
