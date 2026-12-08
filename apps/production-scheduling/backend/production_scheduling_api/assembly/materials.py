"""Assembly consumes direct components; raw inputs belong to component production."""
from decimal import Decimal
from ..bom.disposition_services import disposition_source
from ..bom.models import MaterialDisposition
from ..bom.material_requirements import assembly_lines
from ..bom.reservation_basis import ReservationBasis
from ..workshops.feeding_services import _confirmed_run, candidates
from ..shared.errors import DomainError
from ..warehouse_sync.reservations.models import WarehouseReservationOwner
from .kitting import ready_quantity


def feeding_candidates(line):
    run = _confirmed_run(line.target.task_product, line.target.split_key)
    inputs = assembly_lines(list(run.lines.all())) if run else []
    ids = {str(row.pk) for row in inputs}
    return [dict(row, targetId=str(line.pk), scope='assembly:'+str(line.target_id))
        for row in candidates(line.target.task_product, line.target.split_key) if row['runLineId'] in ids]


def direct_materials(target):
    run = _confirmed_run(target.task_product, target.split_key)
    lines = assembly_lines(list(run.lines.all())) if run else []
    production_sources = {disposition_source(row.bom_run_line) for row in MaterialDisposition.objects.filter(
        bom_run_line__run__task_product=target.task_product, bom_run_line__run__split_key=target.split_key,
        action='production', quantity__gt=0).select_related('bom_run_line__run').defer(
            'bom_run_line__run__bom_source_snapshot')}
    return run, [line for line in lines if disposition_source(line) not in production_sources]


def material_rows(line):
    """Show missing reservations too, so an empty picker cannot conceal shortages."""
    from .feeding_materials import feeding_materials
    return feeding_materials(line)


def availability(sheet):
    from .services import totals
    reasons = []
    for line in sheet.lines.select_related('target__task_product'):
        ready, problems = ready_quantity(line.target)
        run, inputs = direct_materials(line.target)
        basis = ReservationBasis(run) if run else None
        owners = {row.owner_key: row for row in WarehouseReservationOwner.objects.filter(
            product=line.target.task_product, split_key=line.target.split_key, status='active')}
        for material in inputs:
            owner = owners.get('bom:'+disposition_source(material))
            amount = Decimal(0)
            from ..workshops.issue_materials import held_capacity
            amount = held_capacity(owner, material, run.source_signature, include_committed=True, basis=basis)
            if material.quantity > 0:
                capacity = amount * run.product_quantity / material.quantity
                ready = min(ready, capacity)
                if capacity < line.quantity:
                    problems.append(f'{material.item_name}：装配用料尚未入库并预留，当前到位 {amount} {material.unit}')
        committed = Decimal(totals(line.target)['allocated']) + line.target.completed_before_first_issue
        if ready < committed + line.quantity:
            reasons.extend(problems or ['齐套材料已分配给其他装配任务，请先补足备料'])
    return {'canIssue': not reasons, 'reasons': reasons}


def require_ready(sheet):
    state = availability(sheet)
    if not state['canIssue']:
        raise DomainError('材料未齐备，不能下发装配：'+'；'.join(state['reasons']),
            code='ASSEMBLY_MATERIALS_NOT_READY', status=409, detail=state)


def require_assignments(tasks):
    for task in tasks:
        target = task.assembly_line.target
        run, inputs = direct_materials(target)
        expected = {disposition_source(row): row for row in inputs}
        actual = {disposition_source(row.plan.bom_line): row
            for row in task.feeding_lines.select_related('plan__bom_line__run')}
        if set(actual) != set(expected):
            raise DomainError('请确认全部装配直接用料的领料归属，部件生产原料不再重复领用',
                code='ASSEMBLY_FEEDING_INCOMPLETE', status=409)
        for key, material in expected.items():
            plan = actual[key].plan
            if plan.material_quantity != material.quantity or plan.production_quantity != run.product_quantity:
                raise DomainError('装配总用料必须采用已确认 BOM 需求，不能减少材料数量',
                    code='ASSEMBLY_FEEDING_INCOMPLETE', status=409)
