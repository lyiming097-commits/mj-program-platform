"""Explicit production commands and historical execution snapshots; no material configuration."""
from copy import deepcopy
from ..catalogs.models import Item
from ..shared.errors import require
from ..shared.services import signature
from ..bom.material_metadata import material_metadata
from .process_catalog import PROCESSES
from .process_models import WorkshopExecutionStep


def source_for_line(line):
    bom_line = line.order.disposition.bom_run_line
    if line.item_id != bom_line.item_id:
        return {}
    return {**material_metadata(bom_line.source_snapshot),
        'sourceNodeId': bom_line.source_snapshot.get('sourceNodeId'),
        'bomRevision': str(bom_line.run.source_bom_revision), 'unit': line.unit}


def resolve_route(item, unit, source, selections=None, *, assembly_only=False):
    source = {key: source[key] for key in ('materialId', 'materialRevision', 'sourceNodeId', 'bomRevision', 'unit') if key in source}
    mismatch = bool(source.get('unit') and source['unit'] != unit or item and item.unit != unit)
    codes = ['assembly'] if assembly_only else [str(x['processCode']) for x in selections or []]
    require(all(code in PROCESSES for code in codes), '存在无法识别的工序，请重新选择')
    steps = [{'processCode': code, 'name': PROCESSES[code][2], 'label': PROCESSES[code][0],
        'workshopCode': PROCESSES[code][1], 'routePosition': index,
        'timedWorkHours': None, 'pieceWorkHours': None, 'unitHours': None,
        'hoursSource': 'missing', 'hoursBasis': None} for index, code in enumerate(codes)]
    return {'itemId': str(item.pk) if item else None, 'unit': unit, 'steps': steps,
        'routeId': None, 'routeVersion': None, 'source': deepcopy(source),
        'unknownProcesses': [], 'unitMismatch': mismatch,
        'configuredUnit': item.unit if item else source.get('unit', unit),
        'canIssue': bool(steps) and not mismatch}


def order_routes(order, selections=None):
    selected = {str(x['lineId']): x['steps'] for x in selections or []}
    require(len(selected) == len(selections or []), '生产明细的工艺路线重复')
    lines = list(order.lines.select_related('item'))
    require(not set(selected) - {str(x.pk) for x in lines}, '工艺路线包含其他生产单的明细')
    return [dict(resolve_route(line.item, line.unit, source_for_line(line), selected.get(str(line.pk))),
        lineId=str(line.pk), itemName=line.item_name, itemCode=line.item_code, quantity=str(line.quantity)) for line in lines]


def issue_context(order):
    routes = order_routes(order)
    return {'sourceId': str(order.pk), 'version': str(order.row_version), 'routes': routes,
        'routeSignature': signature(routes)}


def check_routes(order, data):
    current = issue_context(order)
    require(data.get('routeSignature') == current['routeSignature'], '生产来源已变化，请重新读取并核对工序', code='PROCESS_SOURCE_CHANGED', status=409)
    routes = order_routes(order, data.get('routes'))
    for route in routes:
        require(not route['unitMismatch'], f"{route['itemName']} 的物料基本单位与任务单位不一致，请核对来源后重新打开", code='PROCESS_UNIT_MISMATCH')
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


def assembly_route(target):
    from ..tasks.flow_preparation import execution_item
    item = execution_item(target)
    source = {**material_metadata(target.source_snapshot), 'unit': target.unit}
    route = resolve_route(item, target.unit, source, assembly_only=True)
    if not item and target.item_code:
        units = list(Item.objects.filter(code=target.item_code, enabled=True).order_by('unit').values_list('unit', flat=True).distinct())
        if units:
            route.update(unitMismatch=True, configuredUnit=' / '.join(units), canIssue=False)
    return route


def assembly_context(sheet):
    routes = [dict(assembly_route(line.target), lineId=str(line.pk), itemName=line.target.name,
        itemCode=line.target.item_code, quantity=str(line.quantity))
        for line in sheet.lines.select_related('target').order_by('id')]
    return {'routes': routes, 'routeSignature': signature(routes)}
