import json
import os
from pathlib import Path
from urllib.parse import urlencode
import urllib.error
import urllib.request
from uuid import uuid4
from ..shared.errors import DomainError, require


class WarehouseClient:
    def page(self, resource, ledger_id=None, cursor=None, *, filters=None, method="GET"):
        require(resource in ('bindings', 'inventory', 'inventory-summary', 'receipts', 'issues', 'returns'), '仓储资源无效')
        secret = os.getenv('AUTH_SERVICE_INTROSPECTION_SECRET', '')
        if os.getenv('AUTH_SERVICE_INTROSPECTION_SECRET_FILE'):
            secret = Path(os.environ['AUTH_SERVICE_INTROSPECTION_SECRET_FILE']).read_text().strip()
        require(bool(secret), '仓储服务凭据未配置', code='WAREHOUSE_AUTH_MISSING', status=503)
        base = os.getenv('WAREHOUSE_PROCUREMENT_URL', 'http://warehouse-management-backend:8000/api/internal/warehouse-management/v1/procurement').rstrip('/')
        # Summary pages are immutable; use the documented maximum to keep a large
        # BOM's single-snapshot fallback bounded to fewer network round trips.
        params = {'limit': 500 if resource == 'inventory-summary' else 200}
        if resource != 'inventory-summary':
            params['ledgerId'] = str(ledger_id)
        if filters:
            require(resource == 'inventory' and set(filters) <= {'materialId', 'warehouseId'}
                    or resource == 'inventory-summary' and set(filters) <= {'materialCodes'}, '仓储过滤条件无效')
            params.update({key: json.dumps(value, ensure_ascii=False) if isinstance(value, list) else value for key, value in filters.items()})
        if cursor:
            params['cursor'] = cursor
        require(method == 'GET' or method == 'POST' and resource == 'inventory-summary', '仓储读取方式无效')
        if method == 'POST':
            params = {**params, **(filters or {})}
        req = urllib.request.Request(base+'/'+resource+('?' + urlencode(params) if method == 'GET' else ''),
            data=json.dumps(params, ensure_ascii=False).encode() if method == 'POST' else None,
            method=method, headers={'Content-Type': 'application/json',
            'X-Internal-Service': os.getenv('WAREHOUSE_CALLER_SERVICE', 'procurement-management-backend'),
            'X-Internal-Auth-Secret': secret, 'X-Request-Id': uuid4().hex, 'Accept': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=float(os.getenv('WAREHOUSE_TIMEOUT_SECONDS', '30'))) as response:
                result = json.loads(response.read())
            require(isinstance(result, dict) and result.get('ok') is True and isinstance(result.get('items'), list)
                    and isinstance(result.get('scopeSignature'), str) and bool(result['scopeSignature'])
                    and (result.get('nextCursor') is None or isinstance(result['nextCursor'], str) and bool(result['nextCursor'])),
                    '仓储分页响应无效', code='WAREHOUSE_INVALID_RESPONSE', status=502)
            return result
        except urllib.error.HTTPError as exc:
            try:
                error = json.loads(exc.read())
            except ValueError:
                error = {}
            code = error.get('code', 'WAREHOUSE_REJECTED') if isinstance(error, dict) else 'WAREHOUSE_REJECTED'
            message = '仓储读取失败；已保存事实保持不变'
            if code == 'BINDING_REQUIRED':
                message = ('当前采购账套未在仓储配置有效的公司绑定。请在仓储“基础参数设置 → 公司管理 → 采购对接”'
                           '选择对应账套、启用对接并设置允许仓库后，再刷新库存。')
            raise DomainError(message, code=code, status=exc.code) from exc
        except (OSError, ValueError) as exc:
            raise DomainError('仓储服务暂不可用；已保存事实保持不变', code='WAREHOUSE_UNAVAILABLE', status=503) from exc
