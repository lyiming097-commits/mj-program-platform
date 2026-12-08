"""Service-authenticated receipt. Receiving never creates execution or stock."""
from uuid import UUID
from django.db import transaction
from ..shared.errors import require
from ..shared.services import signature
from ..production_bridge.delivery import receive
from ..production_bridge.ingress import quantity
from ..workshops.aps.models import APSMutex
from .models import ReceivedProductionSheet, ReceivedProductionDispatch, ReceivedProductionLine


def validate(data):
    require(data.get('protocolVersion') == 2 and data.get('sourceApp') == 'procurement-management', '任务单协议无效')
    for key in ('dispatchId', 'sourceLedgerId', 'sheetId', 'operationId'):
        try:
            UUID(str(data[key]))
        except (KeyError, TypeError, ValueError):
            require(False, '任务单来源身份无效')
    require(data.get('kind') in ('production', 'assembly'), '任务单类型无效')
    require(type(data.get('sourceVersion')) is int and data['sourceVersion'] > 0, '任务单版本无效')
    require(isinstance(data.get('sourceSignature'), str) and len(data['sourceSignature']) == 64, '任务单签名无效')
    require(isinstance(data.get('actor'), dict) and isinstance(data['actor'].get('userId'), str) and bool(data['actor']['userId']), '操作者无效')
    header, lines = data.get('header'), data.get('lines')
    require(isinstance(header, dict) and all(header.get(key) for key in
        ('number', 'orderNumber', 'taskId', 'workshop', 'documentDate', 'compilerUserId', 'compilerName')), '任务单表头不完整')
    from datetime import date
    try:
        date.fromisoformat(header['documentDate']); UUID(header['taskId'])
    except (ValueError, TypeError): require(False, '任务单日期或来源订单无效')
    require((data['kind'] == 'assembly') == (header['workshop'] == 'assembly'), '任务类型与接收车间不一致')
    require(header['workshop'] in ('sheet','wood','assembly','electronics'), '接收车间无效')
    require(isinstance(lines, list) and 0 < len(lines) <= 1000, '任务单明细无效')
    require(all(isinstance(line, dict) for line in lines), '任务单明细格式无效')
    require(len({line.get('sheetLineId') for line in lines}) == len(lines), '任务单明细重复')
    for line in lines:
        for key in ('sheetLineId', 'sourceId', 'productId', 'runId'):
            try:
                UUID(str(line[key]))
            except (KeyError, TypeError, ValueError):
                require(False, '明细来源身份无效')
        require(line.get('kind') == data['kind'] and line.get('sourceKey') and type(line.get('lineNo')) is int
                and line['lineNo'] > 0, '明细类型或序号无效')
        require(isinstance(line.get('materials'), list) and all(isinstance(m, dict) for m in line['materials']), '用料来源格式无效')
        for item in [line.get('item', {}), line.get('product', {})] + [m.get('item', {}) for m in line.get('materials', [])]:
            require(isinstance(item, dict) and all(item.get(k) for k in ('code','name','unit')), '物料身份或单位不完整')
        quantity(line.get('quantity'))
        quantity(line['product'].get('quantity'))
        require(isinstance(line.get('materials'), list) and len(line['materials']) <= 1000, '用料来源无效')
        require(len({m.get('runLineId') for m in line['materials']}) == len(line['materials']), '用料来源重复')
        for material in line['materials']:
            try: UUID(str(material['runLineId']))
            except (KeyError, ValueError, TypeError): require(False, '用料来源身份无效')
            require(isinstance(material.get('sourcePath'), str) and material.get('sourceKey'), '用料来源路径缺失')
            quantity(material.get('quantity'))
    return data


def apply(data):
    old = ReceivedProductionDispatch.objects.filter(pk=data['dispatchId']).first()
    digest = signature({k: v for k, v in data.items() if k != 'operationId'})
    if old:
        require(old.signature == digest, '下发编号已用于其他内容', code='IDEMPOTENCY_CONFLICT', status=409)
        return result(old)
    sheet, created = ReceivedProductionSheet.objects.get_or_create(
        source_app=data['sourceApp'], source_ledger_id=data['sourceLedgerId'],
        source_sheet_id=data['sheetId'], kind=data['kind'], defaults={
            'source_signature': data['sourceSignature'], 'source_version': data['sourceVersion'],
            'header': data['header'], 'created_by_user_id': data['actor']['userId']})
    if not created:
        if sheet.lines.filter(active=True).exists():
            require(sheet.source_signature == data['sourceSignature'] and sheet.source_version == data['sourceVersion']
                    and sheet.header == data['header'], '任务单已有接收明细，不能覆盖冻结内容', code='SHEET_SOURCE_CHANGED', status=409)
        else:
            require(data['sourceVersion'] >= sheet.source_version, '任务单来源版本已过期', status=409)
            sheet.source_signature, sheet.source_version, sheet.header = data['sourceSignature'], data['sourceVersion'], data['header']
            sheet.row_version += 1
            sheet.save()
    keys = [str(data['sourceLedgerId']) + ':' + line['sourceKey'] for line in data['lines']]
    require(not ReceivedProductionLine.objects.filter(source_key__in=keys, active=True).exists(),
            '生产来源已经接收，不能重复下发', code='SOURCE_ALREADY_DISPATCHED', status=409)
    dispatch = ReceivedProductionDispatch.objects.create(id=data['dispatchId'], sheet=sheet, signature=digest,
        created_by_user_id=data['actor']['userId'])
    for key, line in zip(keys, data['lines']):
        received_line = ReceivedProductionLine.objects.create(sheet=sheet, dispatch=dispatch,
            source_line_id=line['sheetLineId'], source_key=key, line_no=line['lineNo'], payload=line,
            created_by_user_id=data['actor']['userId'])
        from ..master_tasks.ingress import link_received
        link_received(received_line)
    return result(dispatch)


def result(dispatch):
    return {'dispatchId': str(dispatch.pk), 'sheetId': str(dispatch.sheet_id), 'status': dispatch.status,
            'lineIds': [str(pk) for pk in dispatch.lines.values_list('source_line_id', flat=True)]}


def dispatch(data, action='task-sheets'):
    if action == 'task-sheets':
        validate(data)
    else:
        for key in ('operationId', 'dispatchId'):
            try: UUID(str(data[key]))
            except (KeyError, TypeError, ValueError): require(False, '任务单操作身份无效')
    with transaction.atomic():
        APSMutex.objects.get_or_create(key='shared')
        APSMutex.objects.select_for_update().get(key='shared')
        from ..catalogs.models import Ledger
        from ..workspace import workspace_id
        Ledger.objects.select_for_update().get(pk=workspace_id())
        if action == 'task-sheets':
            return receive(action, data, lambda: apply(data))
        from .withdrawal import handle
        return receive(action, data, lambda: handle(action, data))
