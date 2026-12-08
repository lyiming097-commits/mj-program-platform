"""Only the registered Commerce service may import authoritative order snapshots."""
import json
import os
from urllib import request, error
from .design import DesignError, require


def authorize(req):
    name = req.headers.get('X-Internal-Service', '')
    secret = req.headers.get('X-Internal-Auth-Secret', '')
    require(name == 'production-order-new-backend' and bool(secret), '服务身份未授权', 403)
    url = os.getenv('AUTH_SERVICE_VALIDATION_URL', 'http://auth-backend:8000/api/internal/auth/service/validate')
    call = request.Request(url, data=b'{}', method='POST', headers={'Content-Type': 'application/json',
        'X-Internal-Service': name, 'X-Internal-Auth-Secret': secret})
    try:
        with request.urlopen(call, timeout=5) as response:
            data = json.loads(response.read(65536))
    except error.HTTPError as exc:
        raise DesignError('服务身份未通过验证' if exc.code in (400, 401, 403) else '身份服务暂不可用',
            403 if exc.code in (400, 401, 403) else 503) from exc
    except (OSError, ValueError) as exc:
        raise DesignError('身份服务暂不可用', 503) from exc
    require(isinstance(data, dict) and data.get('ok') is True and data.get('serviceName') == name
        and data.get('appId') == 'production-order-new', '服务身份不匹配', 403)
