"""Read the global contract completely before exposing any stock to planning."""
from decimal import Decimal, InvalidOperation
import re
from time import monotonic
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from ..catalogs.models import Item
from ..shared.errors import require, DomainError
from .client import WarehouseClient

FIELDS = ('qualifiedOnHand', 'reservedQuantity', 'pendingInspectionQuantity', 'availableQuantity', 'allocatableQuantity')


def quantity(value):
    try:
        require(isinstance(value, str) and re.fullmatch(r'\d+\.\d{6}', value), '仓储库存数量须为六位小数字符串', code='WAREHOUSE_INVALID_RESPONSE', status=502)
        result = Decimal(value)
        require(result.is_finite() and 0 <= result < Decimal('10000000000000000') and result.as_tuple().exponent >= -6,
                '仓储库存数量格式无效', code='WAREHOUSE_INVALID_RESPONSE', status=502)
        return result
    except (InvalidOperation, ValueError, TypeError) as exc:
        from ..shared.errors import DomainError
        raise DomainError('仓储库存数量格式无效', code='WAREHOUSE_INVALID_RESPONSE', status=502) from exc


def read_summary(item_ids=None, *, client=None, heartbeat=None):
    started=monotonic();fetch_seconds=0
    client = client or WarehouseClient()
    items = list(Item.objects.filter(pk__in=item_ids)) if item_ids is not None else []
    missing = [item.name for item in items if not item.code.strip()]
    require(not missing, "以下产品缺少有效金蝶编码，无法查询仓储：" + "、".join(missing), code="WAREHOUSE_ITEM_CODE_REQUIRED", status=409)
    codes = sorted({item.code for item in items})
    # Large BOMs use one complete snapshot, rather than mixing independently
    # timed batches of 200 material codes.
    targeted_post = 200 < len(codes) <= 5000
    batches = [codes] if 0 < len(codes) <= 5000 else [[]]
    requested = set(codes)
    validation_state = (set(), set(), set(), {}) if len(codes) > 5000 else None
    result, scope, checked_at, companies = [], None, None, None
    for batch in batches:
        cursor, seen, snapshot, content, as_of = None, set(), None, None, None
        while True:
            if heartbeat:
                heartbeat()
            fetching=monotonic()
            try:
                page = client.page('inventory-summary', None, cursor,
                    filters={'materialCodes': batch} if batch else None,
                    **({'method': 'POST'} if targeted_post else {}))
            except DomainError as exc:
                if not (targeted_post and cursor is None and exc.status == 405):
                    raise
                # Old backend: start ONE complete snapshot, never independently
                # timed groups of 200. No fallback on auth/timeout/bad payloads.
                targeted_post, batch = False, []
                validation_state = (set(), set(), set(), {})
                page = client.page('inventory-summary', None, None)
            fetch_seconds+=monotonic()-fetching
            require(isinstance(page, dict) and page.get('scope') == 'all-companies' and page.get('contentSignature') and page.get('scopeSignature') and page.get('asOf') and page.get('snapshotId') and isinstance(page.get('items'), list),
                    '仓储汇总响应无效', code='WAREHOUSE_INVALID_RESPONSE', status=502)
            directory = validate_companies(page.get('companies'))
            require(companies is None or companies == directory, '仓储分页公司目录不一致', code='WAREHOUSE_INVALID_RESPONSE', status=502)
            companies = directory
            try:
                observed = parse_datetime(page['asOf']) if isinstance(page['asOf'], str) else None
            except ValueError:
                observed = None
            require(observed and observed.tzinfo, '仓储读取时间无效', code='WAREHOUSE_INVALID_RESPONSE', status=502)
            require(scope is None or scope == page['scopeSignature'], '仓储公司或仓库范围已变化，请刷新', code='WAREHOUSE_STOCK_CHANGED', status=409)
            require(snapshot is None or snapshot == page['snapshotId'], '仓储分页快照不一致', code='WAREHOUSE_INVALID_RESPONSE', status=502)
            require(content is None or content == page['contentSignature'] and as_of == page['asOf'], '仓储分页内容签名或读取时间不一致', code='WAREHOUSE_INVALID_RESPONSE', status=502)
            scope, snapshot = page['scopeSignature'], page['snapshotId']
            content, as_of = page['contentSignature'], page['asOf']
            checked_at = min(checked_at, page['asOf']) if checked_at else page['asOf']
            if validation_state is not None:
                # Validate the complete immutable source, but retain only requested
                # rows instead of keeping the full catalog in every business request.
                validate_rows(page['items'], [], state=validation_state, complete=False)
                result.extend(row for row in page['items'] if row['code'] in requested)
            else:
                result.extend(page['items'])
            cursor = page.get('nextCursor')
            require(cursor is None or isinstance(cursor, str) and cursor, '仓储分页游标无效', code='WAREHOUSE_INVALID_RESPONSE', status=502)
            if not cursor:
                break
            require(cursor not in seen, '仓储分页游标重复', code='WAREHOUSE_INVALID_RESPONSE', status=502)
            seen.add(cursor)
    if len(codes) > 200:
        found = {row['code'] for row in result}
        result.extend({'code': code, 'matched': False, 'positions': []} for code in codes if code not in found)
    validate_rows(result, codes)
    lookup = {company['id']: company for company in companies}
    for row in result:
        for position in row.get('positions', []):
            company = lookup.get(position['companyId'])
            require(company and company['name'] == position['companyName'] and company['status'] == position['companyStatus'],
                    '仓储公司目录与库存来源不一致', code='WAREHOUSE_INVALID_RESPONSE', status=502)
    return {'timings':{'readMs':round(fetch_seconds*1000,2),'validateMs':round((monotonic()-started-fetch_seconds)*1000,2)},'scope': 'all-companies', 'scopeSignature': scope, 'checkedAt': checked_at or timezone.now().isoformat(),
            'sourceSnapshotId': snapshot, 'contentSignature': content, 'companies': companies, 'rows': result, 'itemIds': {str(item.pk) for item in items}, 'full': item_ids is None}


def validate_companies(companies):
    require(isinstance(companies, list), '仓储公司目录缺失', code='WAREHOUSE_INVALID_RESPONSE', status=502)
    seen, result = set(), []
    for company in companies:
        require(isinstance(company, dict) and isinstance(company.get('id'), str) and company['id'].isdigit()
                and company['id'] not in seen and all(isinstance(company.get(key), str) and company[key] for key in ('code', 'name'))
                and company.get('status') in ('启用', '停用'), '仓储公司目录无效', code='WAREHOUSE_INVALID_RESPONSE', status=502)
        seen.add(company['id'])
        result.append({key: company[key] for key in ('id', 'code', 'name', 'status')})
    return result


def validate_rows(rows, codes, *, state=None, complete=True):
    seen, positions, materials, warehouses = (set(), set(), set(), {}) if state is None else state
    for row in rows:
        require(isinstance(row, dict) and isinstance(row.get('code'), str) and row['code'] not in seen,
                '仓储物料汇总重复或无效', code='WAREHOUSE_INVALID_RESPONSE', status=502)
        seen.add(row['code'])
        if not row.get('matched'):
            require(row.get('matched') is False and codes and row['code'] in codes, '仓储物料响应无效', code='WAREHOUSE_INVALID_RESPONSE', status=502)
            continue
        require(row.get('matched') is True and str(row.get('materialId', '')).isdigit() and str(row['materialId']) not in materials
                and all(isinstance(row.get(field), str) and row[field] for field in ('name', 'status'))
                and isinstance(row.get('unit'), str) and len(row['unit']) <= 32 and isinstance(row.get('positions'), list),
                '仓储物料身份无效', code='WAREHOUSE_INVALID_RESPONSE', status=502)
        row['materialId'] = str(row['materialId'])
        quantity(row.get('safetyQuantity'))
        materials.add(row['materialId'])
        totals = dict.fromkeys(FIELDS, Decimal(0))
        business_reserved = Decimal(0)
        for position in row['positions']:
            require(isinstance(position, dict) and all(isinstance(position.get(field), str) and position[field] for field in ('companyName', 'warehouseName', 'companyStatus', 'warehouseStatus')), '仓储位置身份无效', code='WAREHOUSE_INVALID_RESPONSE', status=502)
            key = (str(position.get('companyId')), str(position.get('warehouseId')), row['materialId'])
            require(all(str(value).isdigit() for value in key) and key not in positions and isinstance(position.get('allocatable'), bool),
                    '仓储位置重复或无效', code='WAREHOUSE_INVALID_RESPONSE', status=502)
            positions.add(key)
            require(warehouses.get(key[1], key[0]) == key[0], '同一仓库的公司归属冲突', code='WAREHOUSE_INVALID_RESPONSE', status=502)
            warehouses[key[1]] = key[0]
            position['companyId'], position['warehouseId'] = key[:2]
            require(position['allocatable'] == (row['status'] == '启用' and position['companyStatus'] == '启用' and position['warehouseStatus'] == '在用'), '仓储库存启停口径不一致', code='WAREHOUSE_INVALID_RESPONSE', status=502)
            values = {field: quantity(position.get(field)) for field in FIELDS}
            reserved = quantity(position.get('businessReservedQuantity', '0.000000'))
            business_reserved += reserved
            require(values['availableQuantity'] <= max(Decimal(0), values['qualifiedOnHand']-values['reservedQuantity']-reserved)
                    and (position['allocatable'] or values['availableQuantity'] == 0)
                    and values['allocatableQuantity'] == (values['availableQuantity'] if position['allocatable'] else Decimal(0)),
                    '仓储可用量与明细不一致', code='WAREHOUSE_INVALID_RESPONSE', status=502)
            for field, value in values.items():
                totals[field] += value
        require(all(quantity(row.get(field)) == value for field, value in totals.items()),
                '仓储库存合计与明细不一致', code='WAREHOUSE_INVALID_RESPONSE', status=502)
        require(quantity(row.get('businessReservedQuantity', '0.000000')) == business_reserved,
                '仓储业务预占合计与明细不一致', code='WAREHOUSE_INVALID_RESPONSE', status=502)
    require(not complete or not codes or seen == set(codes), '仓储没有返回全部请求物料', code='WAREHOUSE_INVENTORY_INCOMPLETE', status=409)
