from ..access.permissions import visible_tasks
from ..shared.serializers import record
from ..shared.reading import read_rows
from django.db.models import Q
from ..purchases.models import PurchaseOrder
from ..production.models import ProductionOrder
from .models import BomRun, MaterialDisposition


def visible_runs(ctx):
    from ..access.reserve_scope import products
    from ..tasks.models import TaskProduct
    return BomRun.objects.filter(task_product__in=products(ctx, TaskProduct.objects.all()))


def run_detail(run, ctx, *, workbench=False, split_only=False):
    from .disposition_services import disposition_source
    from .material_metadata import material_metadata
    result = record(run, exclude=("bom_source_snapshot",) if workbench else ())
    lines = list(read_rows(run, "lines", run.lines.order_by("line_no")))
    from .material_requirements import purchase_lines
    purchasable = {line.pk for line in purchase_lines(lines)}
    parents = {line.parent_line_id for line in lines if line.parent_line_id}
    from ..purchases.material_policy import policy
    material_rules, material_rule_version = policy()
    result['materialRuleVersion'] = material_rule_version
    result["lines"] = [{**record(x, exclude=("source_snapshot",) if workbench else ()),
                        "dispositionSourceKey": disposition_source(x),
                        "allowedPurchaserUserIds": material_rules.get(str(x.item_id), []),
                        "materialRuleVersion": material_rule_version,
                        "purchaseMaterial": x.pk in purchasable,
                        "isProductRoot": x.pk in parents and not x.parent_line_id and x.item_id == run.task_product.item_id,
                        "outsourcingInputsMissing": x.source_type == 'outsource' and x.pk not in parents,
                        **material_metadata(x.source_snapshot), "workshopProcess": []} for x in lines]
    dispositions = MaterialDisposition.objects.filter(
        bom_run_line__run__task_product_id=run.task_product_id
    )
    if split_only:
        dispositions = dispositions.filter(bom_run_line__run__split_key=run.split_key)
    result["dispositions"] = [record(x) for x in read_rows(run, "dispositions", dispositions)]
    allocated = Q(allocations__pre_purchase__isnull=False, allocations__task_product_id=run.task_product_id)
    if split_only:
        allocated &= Q(allocations__pre_purchase__split_key=run.split_key)
    result["purchaseDrafts"] = [
        record(x)
        for x in read_rows(run, "purchase_drafts", PurchaseOrder.objects.filter(Q(lines__disposition__in=dispositions) | allocated)
        .exclude(status="cancelled")
        .distinct())
    ]
    if result['purchaseDrafts'] and not ctx.can_view_all_reserves:
        from ..access.permissions import visible_purchases
        visible_order_ids = {str(pk) for pk in visible_purchases(ctx).filter(
            pk__in=[row['id'] for row in result['purchaseDrafts']]).values_list('pk', flat=True)}
        result['purchaseDrafts'] = [row for row in result['purchaseDrafts'] if row['id'] in visible_order_ids]
    result["productionDrafts"] = [
        record(x)
        for x in read_rows(run, "production_drafts", ProductionOrder.objects.filter(disposition__in=dispositions).exclude(
            status="cancelled"
        ))
    ]
    from ..purchases.prepurchase_models import PrePurchase
    result['prePurchases'] = [record(row) for row in read_rows(run, 'pre_purchases',
        PrePurchase.objects.filter(task_product_id=run.task_product_id, split_key=run.split_key))
        if ctx.can_view_all_reserves or row.purchaser_user_id == ctx.user_id]
    result["warnings"] = ["产品档案 BOM 快照缺失，请核对来源"] if run.missing_bom else []
    if getattr(run, 'reservation_result', None):
        result.update(run.reservation_result)
    return result
