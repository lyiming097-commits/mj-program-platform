"""Validate the calling service through Auth, without a browser identity."""
import json
import os
import urllib.request
import urllib.error
from ..shared.errors import DomainError, require


def authorize(request):
    name = request.headers.get('X-Internal-Service', '')
    secret = request.headers.get('X-Internal-Auth-Secret', '')
    require(name == 'warehouse-management-backend' and bool(secret), '调用服务无权使用仓储协同接口', status=403)
    req = urllib.request.Request(os.getenv('AUTH_SERVICE_VALIDATION_URL', 'http://auth-backend:8000/api/internal/auth/service/validate'),
        data=b'{}', method='POST', headers={'Content-Type':'application/json', 'X-Internal-Service':name,
        'X-Internal-Auth-Secret':secret, 'X-Request-Id':request.headers.get('X-Request-Id', '')})
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            result = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        raise DomainError('内部服务凭据未通过认证', code='SERVICE_AUTH_REJECTED', status=403 if exc.code in (400,401,403) else 503) from exc
    except (OSError, ValueError) as exc:
        raise DomainError('Auth服务暂不可用', code='SERVICE_AUTH_UNAVAILABLE', status=503) from exc
    require(result.get('ok') is True and result.get('serviceName') == name and result.get('appId') == 'warehouse-management', '内部服务身份不一致', status=403)
    return name
