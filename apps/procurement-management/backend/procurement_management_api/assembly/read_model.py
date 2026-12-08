"""Request-local assembly candidates; never prepare command objects here."""
from collections import defaultdict
from decimal import Decimal

from django.db.models import Prefetch, prefetch_related_objects

from ..purchases.finished_allocations import finished_allocations
from ..shared.serializers import record
from ..tasks.models import TaskFlowCommand
from ..warehouse_sync.reservations.models import WarehouseReservationOwner
from ..workshops.models import WorkshopTask
from ..workshops.receipt_progress import completed_quantity
from ..task_handoff.models import ProductionSheetClaim
from .models import AssemblySheetLine, AssemblyTarget
from .requirements import target_requirement
from .services import totals, totals_from_facts


def candidates(query, *, include_source=False):
    query = query if include_source else query.defer('source_product_snapshot')
    products = list(query.select_related('task')
                    .order_by('task_id', 'line_no', 'id').prefetch_related('assembly_targets'))
    if not products:
        return []
    prefetch_related_objects(products, 'preparation_registrations', Prefetch(
        'purchaseallocation_set', queryset=finished_allocations().select_related('order'),
        to_attr='_read_direct_purchase_allocations'))
    by_product = {p.pk: p for p in products}
    for product in products:
        product._read_reservation_owners = []
    for owner in WarehouseReservationOwner.objects.filter(product_id__in=by_product, owner_key__startswith='stock:'):
        by_product[owner.product_id]._read_reservation_owners.append(owner)
    stock = [r for p in products for r in p.preparation_registrations.all() if r.action == 'stock']
    commands = list(TaskFlowCommand.objects.filter(task_id__in={p.task_id for p in products},
        result__id__in=[str(r.pk) for r in stock])) if stock else []
    targets = {t.pk: t for p in products for t in p.assembly_targets.all()}
    lines = list(AssemblySheetLine.objects.filter(target_id__in=targets).select_related('sheet').prefetch_related(
        Prefetch('workshop_tasks', queryset=WorkshopTask.objects.prefetch_related('warehouse_requests')))) if targets else []
    claims = defaultdict(list)
    for claim in ProductionSheetClaim.objects.filter(active=True, sheet_line_id__in=[r.pk for r in lines]):
        claims[claim.sheet_line_id].append(claim)
    by_target = defaultdict(list)
    for line in lines:
        by_target[line.target_id].append(line)
    result = []
    for product in products:
        product._read_stock_commands = commands
        children = list(product.assembly_targets.all())
        for target in children:
            target.task_product = product
            own_lines = by_target[target.pk]
            allocated = sum((sum((c.quantity for c in claims[line.pk]), Decimal(0))
                             if claims[line.pk] else line.quantity if line.sheet.status == 'issued' else Decimal(0)
                             for line in own_lines), Decimal(0))
            assembled = target.completed_before_first_issue + sum((completed_quantity(task)
                for line in own_lines for task in line.workshop_tasks.all() if task.status != 'cancelled'), Decimal(0))
            target._read_assembly_totals = totals_from_facts(target, allocated, assembled)
        product._read_candidate_targets = [target for target in children
            if Decimal(totals(target)['requiredQuantity']) > 0]
        if not children:
            requirement = target_requirement(product)
            if requirement['required']:
                target = AssemblyTarget(task_product=product, split_key='', name=product.item_name,
                    item_code=product.item_code, model=product.model, unit=product.unit,
                    required_quantity=product.quantity)
                target._read_assembly_totals = dict(requiredQuantity=str(requirement['requiredQuantity']),
                    available=str(requirement['requiredQuantity']), allocated='0', assembled='0')
                product._read_candidate_targets = [target]
        if product._read_candidate_targets:
            result.append(product)
    return result


def project(product, *, include_material_status=True):
    targets = []
    for target in product._read_candidate_targets:
        row = ({**record(target)} if not target._state.adding else {
            'taskProductId': str(product.pk), 'splitKey': target.split_key, 'name': target.name,
            'itemCode': target.item_code, 'model': target.model, 'unit': target.unit})
        row.update(totals(target))
        if include_material_status:
            from .kitting import ready_quantity
            from .materials import arrival_preview
            ready, reasons = ready_quantity(target)
            row.update(readyQuantity=str(ready), readyReasons=reasons)
            row.update(arrival_preview(target, row['available']))
        else:
            row.update(materialStatus='not_loaded', readyQuantity=None, readyReasons=[], arrivalDate=None)
        targets.append(row)
    return {**record(product, exclude=() if include_material_status else ('source_product_snapshot',)), 'orderNumber': product.task.number,
        'orderName': product.task.title, 'taskVersion': str(product.task.row_version), 'targets': targets}
