"""App-local, service-authenticated transport. Never carries a user token."""
import json
import os
from pathlib import Path
from uuid import uuid4
from urllib import request, error
from ..shared.errors import DomainError, require

CALLERS = {'procurement-management-production-worker', 'procurement-management-backend', 'procurement-management-warehouse-worker'}
PEER = 'procurement-management'
PREFIX = '/api/internal/' + PEER + ('/production/v1' if PEER == 'procurement-management' else '/v1')


def authorize(req):
    name, secret = req.headers.get('X-Internal-Service', ''), req.headers.get('X-Internal-Auth-Secret', '')
    require(name in CALLERS and bool(secret), '无权访问生产对接接口', code='SERVICE_FORBIDDEN', status=403)
    result = exchange(os.getenv('AUTH_SERVICE_VALIDATION_URL', 'http://auth-backend:8000/api/internal/auth/service/validate'),
        {}, name, secret)
    require(result.get('serviceName') == name and result.get('appId') == PEER,
        '服务身份不匹配', code='SERVICE_FORBIDDEN', status=403)


def exchange(url, data, service, secret):
    req = request.Request(url, data=json.dumps(data, ensure_ascii=False).encode(), method='POST', headers={
        'Content-Type':'application/json', 'Accept':'application/json', 'X-Internal-Service':service,
        'X-Internal-Auth-Secret':secret, 'X-Request-Id':uuid4().hex})
    try:
        with request.urlopen(req, timeout=10) as response:
            result = json.loads(response.read())
        require(isinstance(result, dict) and result.get('ok') is True,
            '生产对接响应无效', code='BRIDGE_INVALID_RESPONSE', status=502)
        return result
    except error.HTTPError as exc:
        try:
            detail = json.loads(exc.read())
        except ValueError:
            detail = {}
        raise DomainError(str(detail.get('error', '生产对接请求被拒绝'))[:1000],
            code=detail.get('code','BRIDGE_REJECTED'), status=exc.code, detail=detail.get('detail')) from exc
    except (OSError, ValueError) as exc:
        raise DomainError('生产对接服务暂不可用，已保存内容保留', code='BRIDGE_UNAVAILABLE', status=503) from exc


def call(action, payload):
    secret = os.getenv('AUTH_SERVICE_INTROSPECTION_SECRET', '')
    if os.getenv('AUTH_SERVICE_INTROSPECTION_SECRET_FILE'):
        secret = Path(os.environ['AUTH_SERVICE_INTROSPECTION_SECRET_FILE']).read_text().strip()
    require(secret, '生产对接服务凭据尚未配置', code='BRIDGE_AUTH_MISSING', status=503)
    base = os.getenv('PRODUCTION_BRIDGE_URL', 'http://' + PEER + '-backend:8000' + PREFIX).rstrip('/')
    return exchange(base + '/' + action, payload, os.getenv('AUTH_SERVICE_NAME', 'production-scheduling-backend'), secret)['item']
