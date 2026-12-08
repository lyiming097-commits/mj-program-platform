"""Procurement transport; no cross-App model imports or user-cookie delegation."""
import json
import os
import urllib.request
import urllib.error
from pathlib import Path
from uuid import uuid4
from urllib.parse import urlencode
from ...application.errors import DomainError


class ProcurementClient:
    def request(self, method, path, payload=None, params=None):
        base = os.getenv('PROCUREMENT_COLLABORATION_URL', 'http://procurement-management-backend:8000/api/internal/warehouse-collaboration').rstrip('/')
        secret = os.getenv('AUTH_SERVICE_INTROSPECTION_SECRET', '')
        secret_file = os.getenv('AUTH_SERVICE_INTROSPECTION_SECRET_FILE', '')
        if secret_file:
            secret = Path(secret_file).read_text().strip()
        if not secret:
            raise DomainError('采购对接内部服务凭据未配置', code='PROCUREMENT_AUTH_MISSING', status_code=503)
        url = base + '/' + path
        if params:
            url += '?' + urlencode({key:value for key,value in params.items() if value is not None})
        req = urllib.request.Request(url, method=method, data=json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None,
            headers={'Content-Type':'application/json', 'X-Internal-Service':'warehouse-management-backend',
                     'X-Internal-Auth-Secret':secret, 'X-Request-Id':uuid4().hex})
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                result = json.loads(response.read())
            if not isinstance(result, dict) or result.get('ok') is not True:
                raise ValueError('invalid envelope')
            return result
        except urllib.error.HTTPError as exc:
            try:
                error = json.loads(exc.read())
            except ValueError:
                error = {}
            raise DomainError(str(error.get('error') or '采购接口拒绝请求'), code=error.get('code', 'PROCUREMENT_REJECTED'), status_code=exc.code) from exc
        except (OSError, ValueError) as exc:
            raise DomainError('采购服务暂不可用，请稍后重试；已有数据保留', code='PROCUREMENT_UNAVAILABLE', status_code=503) from exc

    def ledgers(self):
        return self.request('GET', 'ledgers')['items']

    def sources(self, **params):
        return self.request('GET', 'sources', params=params)

    def source(self, order_id):
        return self.request('GET', f'sources/{order_id}')['item']

    def feedback(self, message):
        return self.request('POST', 'feedback', message)

    def production_sources(self, **params):
        return self.request('GET', 'production-sources', params=params)

    def production_source(self, task_id, *, purpose=None):
        return self.request('GET', f'production-sources/{task_id}', params={'purpose':purpose})['item']
