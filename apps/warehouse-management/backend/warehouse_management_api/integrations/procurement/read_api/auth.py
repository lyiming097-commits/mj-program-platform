import json
import os
import urllib.error
import urllib.request

from ....application.errors import DomainError

CALLERS = {'procurement-management-backend', 'procurement-management-warehouse-worker'}


def authorize(request):
    name = request.headers.get('X-Internal-Service', '')
    secret = request.headers.get('X-Internal-Auth-Secret', '')
    if name not in CALLERS or not secret:
        raise DomainError('无权调用采购仓储读取接口', code='SERVICE_FORBIDDEN', status_code=403)
    req = urllib.request.Request(os.getenv('AUTH_SERVICE_VALIDATION_URL',
        'http://auth-backend:8000/api/internal/auth/service/validate'), data=b'{}', method='POST',
        headers={'Content-Type': 'application/json', 'X-Internal-Service': name,
                 'X-Internal-Auth-Secret': secret, 'X-Request-Id': request.headers.get('X-Request-Id', '')})
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            result = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        raise DomainError('内部服务凭据未通过认证', code='SERVICE_AUTH_REJECTED',
                          status_code=403 if exc.code in (400, 401, 403) else 503) from exc
    except (OSError, ValueError) as exc:
        raise DomainError('Auth 服务暂不可用', code='SERVICE_AUTH_UNAVAILABLE', status_code=503) from exc
    if not isinstance(result, dict) or result.get('ok') is not True or result.get('serviceName') != name or result.get('appId') != 'procurement-management':
        raise DomainError('服务身份不一致', code='SERVICE_FORBIDDEN', status_code=403)
