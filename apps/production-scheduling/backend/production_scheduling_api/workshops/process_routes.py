"""Resolve procurement-owned routes and hours; BOM contributes identity only."""
from copy import deepcopy
from decimal import Decimal, InvalidOperation
from ..catalogs.models import Item
from ..shared.errors import require
from ..shared.services import signature
from ..bom.material_metadata import material_metadata
from .process_catalog import definitions, validate_codes
from .process_models import MaterialProcessRoute, WorkshopExecutionStep


def positive(value):
    try:
        number = Decimal(str(value))
        return number if number.is_finite() and number > 0 else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def source_for_line(line):
    bom_line = line.order.disposition.bom_run_line
    if line.item_id != bom_line.item_id:
        return {}
    return {**material_metadata(bom_line.source_snapshot),
        'sourceNodeId': bom_line.source_snapshot.get('sourceNodeId'),
        'bomRevision': str(bom_line.run.source_bom_revision), 'unit': line.unit}


def resolve_route(item, unit, source, selections=None, *, assembly_only=False, catalog=None):
    catalog = definitions() if catalog is None else catalog
    source = {key: source[key] for key in ('materialId', 'materialRevision', 'sourceNodeId', 'bomRevision', 'unit') if key in source}
    route = MaterialProcessRoute.objects.filter(item=item, enabled=True).prefetch_related('steps').first() if item else None
    from ..process_materials.queries import catalog_issue
    catalog_reason = catalog_issue(item) if item else ''
    mismatch = bool(source.get('unit') and source['unit'] != unit or route and route.unit != unit
        or item and item.unit != unit)
    configured = list(route.steps.all()) if route else []
    raw_codes = [x.process_code for x in configured]
    codes = raw_codes if selections is None else [str(x['processCode']) for x in selections]
    if selections is not None:
        validate_codes(codes, catalog=catalog, assembly_only=assembly_only)
    unknown = [str(code) for code in codes if code not in catalog or not catalog[code].enabled]
    wrong_workshop = assembly_only and any(code in catalog and catalog[code].workshop.code != 'assembly' for code in codes)
    steps = []
    for index, code in enumerate(codes):
        definition = catalog.get(code)
        if not definition:
            continue
        local = next((x for x in configured if x.position == index and x.process_code == code), None)
        timed, piece = (local.timed_work_hours, local.piece_work_hours) if local else (None, None)
        chosen = positive(piece) or positive(timed)
        steps.append({'processCode': code, 'name': definition.name, 'label': definition.name,
            'workshopCode': definition.workshop.code, 'routePosition': index,
            'timedWorkHours': str(timed) if timed else None, 'pieceWorkHours': str(piece) if piece else None,
            'unitHours': str(chosen) if chosen else None, 'hoursSource': 'production' if chosen else 'missing',
            'definitionVersion': str(definition.row_version), 'definitionEnabled': definition.enabled,
            'hoursBasis': 'piece' if positive(piece) else 'time' if positive(timed) else None})
    return {'itemId': str(item.pk) if item else None, 'unit': unit, 'steps': steps,
        'routeId': str(route.pk) if route else None, 'routeVersion': str(route.row_version) if route else None,
        'source': deepcopy(source), 'unknownProcesses': unknown, 'unitMismatch': mismatch,
        'configuredUnit': item.unit if item and item.unit != unit else route.unit if route else source.get('unit', unit),
        'catalogIssue': catalog_reason, 'assemblyWorkshopMismatch': bool(wrong_workshop),
        'canIssue': bool(steps) and not unknown and not mismatch and not catalog_reason and not wrong_workshop}


def order_routes(order, selections=None):
    selected = {str(x['lineId']): x['steps'] for x in selections or []}
    require(len(selected) == len(selections or []), '生产明细的工艺路线重复')
    lines = list(order.lines.select_related('item'))
    catalog = definitions()
    require(not set(selected) - {str(x.pk) for x in lines}, '工艺路线包含其他生产单的明细')
    return [dict(resolve_route(line.item, line.unit, source_for_line(line), selected.get(str(line.pk)), catalog=catalog),
        lineId=str(line.pk), itemName=line.item_name, itemCode=line.item_code, quantity=str(line.quantity)) for line in lines]


def issue_context(order):
    routes = order_routes(order)
    from .process_catalog import options
    return {'processes': options(), 'sourceId': str(order.pk), 'version': str(order.row_version), 'routes': routes,
        'routeSignature': signature(routes)}


def check_routes(order, data):
    current = issue_context(order)
    require(data.get('routeSignature') == current['routeSignature'], '工艺或工时来源已变化，请重新读取并核对路线', code='PROCESS_SOURCE_CHANGED', status=409)
    routes = order_routes(order, data.get('routes'))
    for route in routes:
        require(not route['unitMismatch'], f"{route['itemName']} 的工艺单位与任务基本单位不一致，请进入工艺与工时核对后重新保存", code='PROCESS_UNIT_MISMATCH')
        require(route['canIssue'], f"{route['itemName']} 未配置有效工艺，请选择并确认实际工序", code='PROCESS_ROUTE_REQUIRED')
    return routes


def freeze_steps(ctx, task, route, steps):
    task.scheduling_mode = 'operation'
    task.route_snapshot = route
    task.operations = [x['name'] for x in steps]
    task.operation_totals = ['0'] * len(steps)
    task.save()
    for index, step in enumerate(steps):
        WorkshopExecutionStep.objects.create(ledger_id=task.ledger_id, task=task, position=index,
            route_position=step['routePosition'], process_code=step['processCode'], name=step['name'],
            unit_hours=step['unitHours'], hours_source=step['hoursSource'], source_snapshot=step,
            created_by_user_id=ctx.user_id)


def assembly_route(target, selections=None, *, catalog=None):
    from ..tasks.flow_preparation import execution_item
    item = execution_item(target)
    source = {**material_metadata(target.source_snapshot), 'unit': target.unit}
    route = resolve_route(item, target.unit, source, selections, assembly_only=True, catalog=catalog)
    if not item and target.item_code:
        units = list(Item.objects.filter(code=target.item_code, enabled=True).order_by('unit').values_list('unit', flat=True).distinct())
        if units:
            route.update(unitMismatch=True, configuredUnit=' / '.join(units), canIssue=False)
    return route


def assembly_context(sheet):
    catalog = definitions()
    routes = [dict(assembly_route(line.target, catalog=catalog), lineId=str(line.pk), itemName=line.target.name,
        itemCode=line.target.item_code, quantity=str(line.quantity))
        for line in sheet.lines.select_related('target').order_by('id')]
    from .process_catalog import options
    return {'processes': options(catalog=catalog, workshop='assembly'), 'routes': routes, 'routeSignature': signature(routes)}
