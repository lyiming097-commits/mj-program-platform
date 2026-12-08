"""Small transport adapter for the durable warehouse command protocol."""
import json
import os
from pathlib import Path
from urllib.parse import urlencode
import urllib.error
import urllib.request
from uuid import uuid4
from django.db import connection
from ...shared.errors import DomainError, require
from ...shared.serializers import wire


class ReservationClient:
    def request(self, resource, *, data=None, params=None):
        require(not connection.in_atomic_block, '跨应用请求不能在数据库写事务内等待', code='REMOTE_TRANSACTION_FORBIDDEN', status=500)
        secret = os.getenv('AUTH_SERVICE_INTROSPECTION_SECRET', '')
        if os.getenv('AUTH_SERVICE_INTROSPECTION_SECRET_FILE'):
            secret = Path(os.environ['AUTH_SERVICE_INTROSPECTION_SECRET_FILE']).read_text().strip()
        require(secret, '仓储服务凭据未配置', code='WAREHOUSE_AUTH_MISSING', status=503)
        base = os.getenv('WAREHOUSE_PROCUREMENT_URL', 'http://warehouse-management-backend:8000/api/internal/warehouse-management/v1/procurement').rstrip('/')
        request = urllib.request.Request(base+'/'+resource+('?' + urlencode(params) if params else ''),
            data=json.dumps(wire(data), ensure_ascii=False).encode() if data is not None else None,
            headers={'X-Internal-Service': os.getenv('WAREHOUSE_CALLER_SERVICE', 'procurement-management-backend'),
                'X-Internal-Auth-Secret': secret, 'X-Request-Id': uuid4().hex,
                'Content-Type': 'application/json', 'Accept': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=float(os.getenv('WAREHOUSE_TIMEOUT_SECONDS', '30'))) as response:
                result = json.loads(response.read())
            require(isinstance(result, dict) and result.get('ok') is True,
                '仓储服务响应无效；须按原命令查询恢复', code='WAREHOUSE_INVALID_RESPONSE', status=502)
            return result
        except urllib.error.HTTPError as exc:
            try:
                error = json.loads(exc.read())
            except ValueError:
                error = {}
            raise DomainError(error.get('error', '仓储请求未通过校验'), code=error.get('code', 'WAREHOUSE_REJECTED'), status=exc.code) from exc
        except (OSError, ValueError) as exc:
            raise DomainError('仓储请求结果未知，请保留原命令并查询恢复', code='WAREHOUSE_UNAVAILABLE', status=503) from exc

    def command(self, action, payload, operator):
        return self.request('reservations/commands', data={**payload, 'action': action, 'operator': operator})['item']

    def status(self, payload):
        return self.request('reservations/commands', params={key: payload[key] for key in ('key', 'ledgerId', 'companyId')})['item']

    def facts(self, ledger_id, company_id, **filters):
        return self.request('reservations', params={'ledgerId': str(ledger_id), 'companyId': str(company_id), **filters})['items']
