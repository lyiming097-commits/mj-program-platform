"""Read the official archive feed with this App's service identity."""
import json
import os
from pathlib import Path
from urllib import request, error, parse
from uuid import uuid4
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from ..shared.errors import DomainError, require


def timestamp(value):
    parsed = parse_datetime(value) if isinstance(value, str) else None
    require(parsed is not None and timezone.is_aware(parsed), '物料同步时间无效', code='MATERIAL_FEED_INVALID', status=502)
    return parsed


def validate(payload, params):
    require(isinstance(payload, dict) and payload.get('ok') is True and isinstance(payload.get('items'), list)
            and len(payload['items']) <= 500, '物料目录响应无效', code='MATERIAL_FEED_INVALID', status=502)
    until = timestamp(payload.get('syncUntil'))
    require(until <= timezone.now() and (not params.get('syncUntil') or until == timestamp(params['syncUntil'])),
            '物料同步窗口发生变化', code='MATERIAL_FEED_INVALID', status=502)
    require(isinstance(payload.get('catalogVersion'), str) and len(payload['catalogVersion']) == 64
            and type(payload.get('catalogCount')) is int and payload['catalogCount'] >= 0,
            '产品档案接口尚未支持生产物料同步，请更新配套后端', code='MATERIAL_FEED_NOT_READY', status=503)
    cursor = payload.get('nextCursor')
    require(cursor is None or isinstance(cursor, str) and cursor and cursor != params.get('cursor'),
            '物料游标未前进', code='MATERIAL_FEED_INVALID', status=502)
    previous = None
    for row in payload['items']:
        require(isinstance(row, dict) and type(row.get('id')) is int and 0 < row['id'] < 2**63
                and type(row.get('deleted')) is bool, '物料来源身份无效', code='MATERIAL_FEED_INVALID', status=502)
        for key, size, required in [('materialCode',128,True), ('materialName',255,True), ('unit',32,False),
                                     ('materialSpec',500,False), ('materialCategory',16,False), ('supplyType',16,False)]:
            value = row.get(key)
            require(isinstance(value, str) and len(value) <= size and (not required or value.strip())
                    and (not value or value.strip()), '物料字段无效：'+key, code='MATERIAL_FEED_INVALID', status=502)
        updated = timestamp(row.get('updatedAt'))
        order = updated, row['id']
        require(updated <= until and (not params.get('updatedSince') or updated >= timestamp(params['updatedSince']))
                and (previous is None or order > previous), '物料同步顺序或时间无效', code='MATERIAL_FEED_INVALID', status=502)
        previous = order
    return payload


class ArchiveClient:
    def page(self, **params):
        secret_file = os.getenv('AUTH_SERVICE_INTROSPECTION_SECRET_FILE')
        secret = Path(secret_file).read_text().strip() if secret_file else os.getenv('AUTH_SERVICE_INTROSPECTION_SECRET', '')
        require(secret, '产品档案服务凭据未配置', code='MATERIAL_FEED_AUTH_MISSING', status=503)
        base = os.getenv('PRODUCT_ARCHIVE_INTERNAL_URL', 'http://product-archive-backend:8000/api/internal/product-catalog').rstrip('/')
        query = parse.urlencode({k:v for k,v in params.items() if v not in (None, '')})
        req = request.Request(base+'/materials/?'+query, headers={
            'X-Internal-Service':'production-scheduling-backend', 'X-Internal-Auth-Secret':secret,
            'Accept':'application/json', 'X-Request-Id':uuid4().hex})
        try:
            with request.urlopen(req, timeout=20) as response:
                # Bound malformed upstream responses without exposing credentials.
                body = response.read(4 * 1024 * 1024 + 1)
            require(len(body) <= 4 * 1024 * 1024, '物料目录响应过大', code='MATERIAL_FEED_INVALID', status=502)
            return validate(json.loads(body), params)
        except error.HTTPError as exc:
            if exc.code in (400,409) and params.get('cursor'):
                raise DomainError('物料目录或游标已变化，需要重新读取', code='MATERIAL_FEED_RESTART', status=409) from exc
            raise DomainError('产品档案接口暂不可用或尚未授权，请更新配套后端', code='MATERIAL_FEED_UNAVAILABLE', status=503) from exc
        except (OSError, ValueError) as exc:
            raise DomainError('产品档案读取失败，已同步资料保留', code='MATERIAL_FEED_UNAVAILABLE', status=503) from exc
