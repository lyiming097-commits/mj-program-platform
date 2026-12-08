"""Preview or atomically apply historical mappings after live remote verification."""
from django.db import transaction
from ..catalogs.models import Ledger
from ..shared.errors import require
from ..shared.services import signature
from .associations import TARGETS, local_target, source_key, uuid_value
from .client import WarehouseClient
from .handlers import ACTOR
from .models import WarehouseObjectBinding


def remote_bindings(client, ledger_id):
    rows, cursor, seen, scope = [], None, set(), None
    while True:
        page = client.page('bindings', ledger_id, cursor)
        require(scope is None or scope == page['scopeSignature'], '读取期间绑定范围变化', status=409)
        scope = page['scopeSignature']
        rows.extend(page['items'])
        cursor = page.get('nextCursor')
        if not cursor:
            return rows, scope
        require(cursor not in seen, '远端分页游标重复')
        seen.add(cursor)


def inspect_mappings(rows, client):
    require(isinstance(rows, list) and bool(rows), '映射文件应为非空 JSON 数组')
    ledgers = {}
    for row in rows:
        ledger = Ledger.objects.filter(pk=row.get('ledgerId'), enabled=True).first()
        require(ledger is not None, '映射账套无效')
        if str(ledger.pk) not in ledgers:
            remote, scope = remote_bindings(client, ledger.pk)
            connections = [x['payload'] for x in remote if x['payload'].get('type') == 'connection']
            require(len(connections) == 1, '远端公司绑定无效')
            ledgers[str(ledger.pk)] = (remote, connections[0], scope)
    result, identities = [], set()
    proposed_materials = {(str(x.get('ledgerId')), str(x.get('externalId'))): str(x.get('targetId')) for x in rows if x.get('kind') == 'material'}
    for row in rows:
        ledger_id, company, kind, external = str(row['ledgerId']), str(row.get('companyId')), row.get('kind'), str(row.get('externalId', ''))
        require(kind in TARGETS and 0 < len(external) <= 160, '映射类型或远端身份无效')
        remote, connection, scope = ledgers[ledger_id]
        require(company == str(connection['companyId']), '映射公司与远端账套绑定不一致')
        key = (ledger_id, company, kind, external)
        require(key not in identities, '映射文件存在重复身份')
        identities.add(key)
        if kind == 'material':
            candidates = [x['payload'] for x in remote if x['payload'].get('type') == 'material' and str(x['payload'].get('materialId')) == external]
        elif kind == 'return_line':
            candidates, cursor, seen = [], None, set()
            while True:
                page = client.page('returns', ledger_id, cursor)
                require(page['scopeSignature'] == scope, '读取期间绑定范围变化', status=409)
                candidates.extend({**x.get('source', {}), **x['payload']} for x in page['items'] if x['key'] == external)
                cursor = page.get('nextCursor')
                if not cursor:
                    break
                require(cursor not in seen, '远端分页游标重复')
                seen.add(cursor)
        else:
            candidates = [x['payload'] for x in remote if x['payload'].get('type') == 'source' and source_key(x['payload']) == external]
        require(len(candidates) == 1, '远端记录不存在、不唯一或超出范围')
        source = candidates[0]
        require(str(source.get('ledgerId')) == ledger_id and str(source.get('companyId')) == company, '远端来源超出账套或公司范围')
        expected_type = {'purchase_line': ('purchase', 'outsource'), 'production_line': ('production',),
                         'assembly_product': ('production',), 'finished_product': ('sales',)}.get(kind)
        require(not expected_type or source.get('sourceType') in expected_type, '映射类型与远端来源不一致')
        target = local_target(ledger_id, kind, row.get('targetId'))
        if kind not in ('material', 'return_line') and uuid_value(source.get('sourceLineId')):
            direct = TARGETS[kind].objects.filter(pk=source['sourceLineId'], ledger_id=ledger_id).first()
            require(not direct or direct.pk == target.pk, '远端已有稳定 UUID 关联，不可改绑其他目标', status=409)
        if kind == 'purchase_line':
            require(target.order.status == 'ordered', '采购映射目标须已下单')
        if kind == 'production_line':
            require(target.order.status != 'draft', '生产映射目标不能是草稿')
        if kind in ('production_line', 'assembly_product'):
            require(not WarehouseObjectBinding.objects.filter(ledger_id=ledger_id, company_id=company,
                external_id=external, kind__in=['production_line', 'assembly_product']).exclude(kind=kind).exists(), '生产来源已关联其他目标类型', status=409)
            require(sum(1 for x in rows if str(x['ledgerId']) == ledger_id and str(x['externalId']) == external and x['kind'] in ('production_line', 'assembly_product')) == 1,
                    '同一生产来源不能同时映射生产行与装配产品')
        target_line = target.order_line if kind == 'return_line' else target
        require(row.get('unit') == source.get('unit') == target_line.unit, '映射单位必须与远端及本地一致')
        if kind == 'return_line':
            from ..purchases.models import ReturnRequest
            from ..warehouse.feedback import quantity
            require(target.quantity == quantity(source, 'quantity') and target.warehouse_return_line_id in ('', str(source['returnLineId'])), '退货映射数量或已有仓储依据冲突', status=409)
            require(not ReturnRequest.objects.filter(warehouse_return_line_id=str(source['returnLineId'])).exclude(pk=target.pk).exists(), '远端退货已绑定其他申请', status=409)
        if kind == 'material':
            require(not source.get('itemId') or source['itemId'] == str(target.pk), '远端已有物料绑定，不可覆盖', status=409)
        else:
            material_id = str(source['materialId'])
            meta = next((x['payload'] for x in remote if x['payload'].get('type') == 'material' and str(x['payload']['materialId']) == material_id), {})
            require(meta.get('unit') == source.get('unit'), '来源明细与仓储物料档案单位不一致')
            existing_material = WarehouseObjectBinding.objects.filter(ledger_id=ledger_id, company_id=company, kind='material', external_id=material_id).first()
            item_id = meta.get('itemId') or proposed_materials.get((ledger_id, material_id)) or (str(existing_material.target_id) if existing_material else None)
            require(item_id and str(target_line.item_id) == item_id, '请先提供与目标明细一致的物料映射')
        existing = WarehouseObjectBinding.objects.filter(ledger_id=ledger_id, company_id=company, kind=kind, external_id=external).first()
        require(not existing or str(existing.target_id) == str(target.pk) and existing.unit == row['unit'], '已有映射冲突，禁止覆盖', status=409)
        if kind in ('material', 'purchase_line'):
            require(not WarehouseObjectBinding.objects.filter(ledger_id=ledger_id, kind=kind, target_id=target.pk).exclude(external_id=external).exists(), '本地目标已绑定其他远端记录', status=409)
            require(sum(1 for x in rows if str(x['ledgerId']) == ledger_id and x['kind'] == kind and str(x['targetId']) == str(target.pk)) == 1, '文件中本地目标重复绑定')
        # Store verified source identity and binding version for a reviewable audit.
        result.append({'ledger_id': ledger_id, 'company_id': company, 'kind': kind, 'external_id': external,
            'target_id': str(target.pk), 'unit': row['unit'], 'source_snapshot': {'source': source, 'scopeSignature': scope},
            'result': 'unchanged' if existing else 'create'})
    return result


def import_bindings(rows, *, apply=False, client=None):
    client = client or WarehouseClient()
    require(isinstance(rows, list) and bool(rows) and all(isinstance(row, dict) for row in rows), '映射文件应为非空 JSON 对象数组')
    # Preview performs no local or remote business writes.
    if not apply:
        return {'applied': False, 'items': inspect_mappings(rows, client)}
    with transaction.atomic():
        for ledger_id in sorted({str(x['ledgerId']) for x in rows}):
            Ledger.objects.select_for_update(no_key=True).get(pk=ledger_id)
        checked = inspect_mappings(rows, client)
        for row in checked:
            if row['result'] == 'create':
                WarehouseObjectBinding.objects.create(**{k: v for k, v in row.items() if k != 'result'}, created_by_user_id=ACTOR)
        return {'applied': True, 'items': checked}
