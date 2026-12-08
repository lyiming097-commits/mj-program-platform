"""Authenticated API transport. Never forwards browser credentials."""
import json
import os
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from ...application.errors import DomainError


def source_error(message):
    return DomainError(message, code='PRODUCT_ARCHIVE_INVALID_RESPONSE', status_code=502)


def timestamp(value):
    try:
        result = parse_datetime(value) if isinstance(value, str) else None
    except ValueError:
        result = None
    if result is None or timezone.is_naive(result):
        raise source_error('产品档案同步时间无效')
    return result


def validate_row(row):
    if not isinstance(row, dict) or isinstance(row.get('id'), bool) or not str(row.get('id', '')).isascii() or not str(row.get('id', '')).isdigit() or not 0 < int(row['id']) < 2**63:
        raise source_error('产品档案物料缺少有效来源 ID')
    revision = timestamp(row.get('updatedAt'))
    if not isinstance(row.get('deleted'), bool):
        raise source_error('产品档案物料废弃标记无效')
    for name, limit, required in [('materialCode',128,True),('materialName',255,True),
            ('materialSpec',500,False),('unit',32,False),('materialCategory',16,False),
            ('subjectLevelOne',128,False),('subjectLevelTwo',128,False),('subjectLevelThree',128,False)]:
        value = row.get(name)
        if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
            raise source_error('产品档案物料字段无效：'+name)
    if row['unit'] and not row['unit'].strip():
        raise source_error('产品档案物料单位不能仅包含空白')
    return int(row['id']), revision


class ProductArchiveClient:
    def page(self, **params):
        base = os.getenv('PRODUCT_ARCHIVE_INTERNAL_URL', 'http://product-archive-backend:8000/api/internal/product-catalog').rstrip('/')
        secret_file = os.getenv('AUTH_SERVICE_INTROSPECTION_SECRET_FILE')
        secret = Path(secret_file).read_text().strip() if secret_file else os.getenv('AUTH_SERVICE_INTROSPECTION_SECRET', '')
        if not secret:
            raise DomainError('产品档案内部服务凭据未配置', code='PRODUCT_ARCHIVE_AUTH_MISSING', status_code=503)
        url = base+'/materials/?'+urlencode({key:value for key,value in params.items() if value not in (None, '')})
        request = Request(url, headers={'X-Internal-Service':'warehouse-management-backend',
            'X-Internal-Auth-Secret':secret, 'X-Request-Id':uuid4().hex, 'Accept':'application/json'})
        try:
            with urlopen(request, timeout=30) as response:
                payload = json.loads(response.read())
        except HTTPError as exc:
            if exc.code in (400, 409) and params.get('cursor'):
                raise DomainError('来源目录或分页游标已变化，将重新读取', code='CATALOG_WINDOW_EXPIRED', status_code=409) from exc
            raise DomainError('产品档案接口拒绝读取，请核对服务授权', code='PRODUCT_ARCHIVE_REJECTED', status_code=503) from exc
        except (OSError, ValueError) as exc:
            raise DomainError('产品档案暂不可用，已有物料保留', code='PRODUCT_ARCHIVE_UNAVAILABLE', status_code=503) from exc
        return validate_page(payload, params)


def validate_page(payload, params):
    if not isinstance(payload, dict) or payload.get('ok') is not True or not isinstance(payload.get('items'), list) or len(payload['items']) > 500:
        raise source_error('产品档案物料分页响应无效')
    until = timestamp(payload.get('syncUntil'))
    if until > timezone.now() or (params.get('syncUntil') and until != timestamp(params['syncUntil'])):
        raise source_error('产品档案物料分页窗口改变')
    cursor = payload.get('nextCursor')
    if cursor is not None and (not isinstance(cursor,str) or not cursor or cursor == params.get('cursor')):
        raise source_error('产品档案物料游标未前进')
    ids, codes, previous = set(), set(), None
    for row in payload['items']:
        ident, revision = validate_row(row)
        order = revision, ident
        if revision > until or ident in ids or row['materialCode'] in codes or (previous and order <= previous):
            raise source_error('产品档案物料分页重复或排序无效')
        if params.get('updatedSince') and revision < timestamp(params['updatedSince']):
            raise source_error('产品档案返回窗口之外的物料')
        ids.add(ident); codes.add(row['materialCode']); previous = order
    return payload


def load_snapshot(client=None):
    client = client or ProductArchiveClient()
    cursor = until = None
    items, ids, codes, cursors = [], set(), set(), set()
    previous, version, total = None, None, None
    while True:
        params = {'limit':500, 'cursor':cursor, 'syncUntil':until}
        page = validate_page(client.page(**params), params)
        if not isinstance(page.get('catalogVersion'),str) or not isinstance(page.get('catalogCount'),int):
            raise source_error('来源缺少全量目录校验信息')
        if version is not None and (version != page['catalogVersion'] or total != page['catalogCount']):
            raise source_error('全量读取期间来源目录变化，请重新预检')
        version,total = page['catalogVersion'],page['catalogCount']
        for row in page['items']:
            ident, revision = validate_row(row)
            if ident in ids or row['materialCode'] in codes or (previous and (revision,ident) <= previous):
                raise source_error('产品档案完整目录包含重复物料或分页倒序')
            ids.add(ident); codes.add(row['materialCode']); items.append(row); previous = revision,ident
        cursor, until = page['nextCursor'], page['syncUntil']
        if not cursor:
            if len(items) != total:
                raise source_error('来源全量目录数量不完整，禁止切换')
            return {'schemaVersion':1, 'source':'product-archive', 'syncUntil':until, 'catalogVersion':version, 'items':items}
        if cursor in cursors:
            raise source_error('产品档案物料分页游标重复')
        cursors.add(cursor)
