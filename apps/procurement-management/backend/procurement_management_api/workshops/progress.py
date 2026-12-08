"""Procurement projections consume the same persisted quantities as the board."""
from decimal import Decimal
from django.db.models import Prefetch
from ..bom.models import MaterialDisposition
from ..shared.serializers import record
from ..purchases.models import PurchaseOrderLine
from ..purchases.source_quantities import SOURCE_PREFETCH
from ..bom.supply_facts import purchase_supply
from ..warehouse.models import WarehouseFeedback
from .models import WorkshopTask
from ..shared.reading import read_rows
from .receipt_progress import completed_quantity, execution_fields


def product_progress(product):
    tasks = [task for task in read_rows(product, "workshop_tasks", WorkshopTask.objects.filter(allocations__task_product=product).distinct().select_related("workshop", "production_line", "assembly_line").prefetch_related("warehouse_requests")) if task.status != 'cancelled']
    production = []
    seen = set()
    for task in tasks:
        if task.production_line_id and task.production_line_id not in seen:
            line = task.production_line
            rows = [row for row in line.workshop_tasks.all() if row.status != 'cancelled']
            production.append({"lineId": str(line.pk), "quantity": str(line.quantity), "completedQuantity": str(line.completed_quantity), "handedQuantity": str(min((x.handed_quantity for x in rows), default=Decimal(0))), "qualifiedQuantity": str(line.qualified_quantity)})
            seen.add(task.production_line_id)
    assembly = list(product.assembly_targets.all())
    assembly_targets = {str(target.pk): {'completedQuantity': target.completed_before_first_issue,
        'committedQuantity': target.completed_before_first_issue} for target in assembly}
    for task in tasks:
        if task.assembly_line_id:
            values = assembly_targets.setdefault(str(task.assembly_line.target_id),
                {'completedQuantity': Decimal(0), 'committedQuantity': Decimal(0)})
            values['completedQuantity'] += completed_quantity(task)
            values['committedQuantity'] += task.quantity
    # A durable dispatch occupies demand before the receiving App prepares any
    # execution. Do not release that scope when a finished-supply path changes.
    from ..assembly.models import AssemblySheetLine
    from ..task_handoff.models import ProductionSheetClaim
    lines = list(AssemblySheetLine.objects.filter(target__in=assembly).values('id', 'target_id', 'quantity', 'sheet__status'))
    claims = {}
    for ident, amount in ProductionSheetClaim.objects.filter(active=True, sheet_line_id__in=[line['id'] for line in lines]).values_list('sheet_line_id', 'quantity'):
        claims[ident] = claims.get(ident, Decimal(0)) + amount
    prepared = {task.assembly_line_id for task in tasks if task.assembly_line_id}
    for line in lines:
        if line['id'] not in prepared:
            assembly_targets[str(line['target_id'])]['committedQuantity'] += claims.get(line['id'], line['quantity'] if line['sheet__status'] == 'issued' else Decimal(0))
    for target in assembly:
        values = assembly_targets[str(target.pk)]
        values['completedQuantity'] = max(values['completedQuantity'], target.manual_completed_quantity)
        values['committedQuantity'] = max(values['committedQuantity'], target.manual_completed_quantity)
    assembled = sum((values['completedQuantity'] for values in assembly_targets.values()), Decimal(0))
    required = sum((x.required_quantity for x in assembly), Decimal(0)) or product.quantity
    ratios = []
    run = next(iter(read_rows(product, "latest_runs", product.bom_runs.order_by("-run_no")[:1])), None)
    if run and run.confirmed_at:
        # Commands call this after their writes. Batch fresh execution facts on
        # these local line objects, without caching them on the command product.
        purchases = PurchaseOrderLine.objects.prefetch_related(Prefetch(
            "warehouse_feedbacks", queryset=WarehouseFeedback.objects.filter(is_current=True),
            to_attr="_read_current_feedbacks"))
        dispositions = MaterialDisposition.objects.filter(quantity__gt=0).prefetch_related(
            *SOURCE_PREFETCH, "production_drafts__lines__workshop_tasks",
            Prefetch("purchase_lines", queryset=purchases, to_attr="_read_purchase_lines"))
        lines = run.lines.filter(quantity__gt=0).prefetch_related(Prefetch(
            "dispositions", queryset=dispositions, to_attr="_read_positive_dispositions"))
        for line in read_rows(run, "positive_lines", lines):
            delivered = Decimal(0)
            for d in read_rows(line, "positive_dispositions", line.dispositions.filter(quantity__gt=0)):
                if d.action == "production":
                    for order in d.production_drafts.all():
                        delivered += min(d.quantity, sum((min((t.handed_quantity for t in l.workshop_tasks.all() if t.status != 'cancelled'), default=Decimal(0)) if order.progress_authority == "local" else l.completed_quantity for l in order.lines.all()), Decimal(0)))
                elif d.action in ("purchase", "outsource"):
                    delivered += min(d.quantity, purchase_supply(d, product.pk)[0]['received'])
            ratios.append(min(Decimal(1), delivered / line.quantity))
    return {"production": production, "assemblyTargets": {key: {name: str(value) for name, value in values.items()} for key, values in assembly_targets.items()}, "assemblyQuantity": str(assembled), "assemblyRequiredQuantity": str(required), "ratios": {"purchase": str(sum(ratios, Decimal(0)) / len(ratios)) if ratios else "0", "assembly": str(min(Decimal(1), assembled / required)) if required else "1"}, "tasks": [{**record(x), **execution_fields(x), "workshopCode": x.workshop.code} for x in tasks]}


def progress_fields(product, *, facts=None):
    if facts is None:
        facts = product_progress(product)
    fields = {"workshopFacts": facts}
    for code, prefix in [("sheet", "sheet"), ("wood", "wood"), ("assembly", "assembly")]:
        tasks = [x for x in facts["tasks"] if x["workshopCode"] == code]
        if tasks:
            completed = sum((Decimal(x['effectiveCompletedQuantity']) for x in tasks), Decimal(0))
            required = sum((Decimal(x["quantity"]) for x in tasks), Decimal(0))
            fields[prefix + "Progress"] = f"已完成 {completed}/{required}"
            fields[prefix + "Task"] = "、".join(x["id"] for x in tasks)
    if facts["tasks"]:
        fields["production"] = "车间执行中" if any(x["status"] != "handed_off" for x in facts["tasks"]) else "车间已交接"
    return fields


def product_detail(product):
    from ..tasks.flow_inspection import product_inspections
    facts = product_progress(product)
    result = {**record(product), "workshopFacts": facts}
    result["assemblyInspections"] = product_inspections(product)
    result['warehouseFacts'] = [record(x) for x in read_rows(product, "current_feedbacks", product.warehouse_feedbacks.filter(is_current=True))]
    if facts["tasks"]:
        result["progressSnapshot"] = {key: value for key, value in progress_fields(product, facts=facts).items() if key != "workshopFacts"}
    return result
