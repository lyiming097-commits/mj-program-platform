"""Service credentials never enter browser responses, logs, or stored payloads."""
import json
import os
from pathlib import Path
from urllib import request, error
from uuid import uuid4
from .protocol import BridgeError, require

SELF = 'procurement-management'
PEER = 'production-order-new'
PEER_PREFIX = '/api/internal/production-order-new/procurement'


def exchange(url, *, data=None, headers=None, timeout=10):
    req = request.Request(url, data=None if data is None else json.dumps(data,ensure_ascii=False).encode(),
        method='GET' if data is None else 'POST', headers={'Content-Type':'application/json','Accept':'application/json',**(headers or {})})
    try:
        with request.urlopen(req, timeout=timeout) as response:
            raw=response.read(8*1024*1024+1)
        require(len(raw)<=8*1024*1024,'响应超过容量限制','PAYLOAD_TOO_LARGE',413)
        result=json.loads(raw)
    except error.HTTPError as exc:
        try: result=json.loads(exc.read(8192))
        except (ValueError,UnicodeError): result={}
        raise BridgeError(str(result.get('error') or '对接请求被拒绝')[:1000],str(result.get('code') or 'SOURCE_UNAVAILABLE'),exc.code,
                          retryable=exc.code in (429,502,503,504)) from exc
    except (OSError,ValueError) as exc:
        raise BridgeError('对接服务暂不可用','SOURCE_UNAVAILABLE',503,retryable=True) from exc
    require(isinstance(result,dict) and result.get('ok') is True,'对接响应格式无效','SOURCE_UNAVAILABLE',503,retryable=True)
    return result


def authorize(req):
    name=req.headers.get('X-Internal-Service',''); secret=req.headers.get('X-Internal-Auth-Secret','')
    require(name==PEER+'-backend','调用方不在白名单','CALLER_NOT_ALLOWED',403)
    require(bool(secret),'缺少服务凭据','SERVICE_AUTH_REJECTED',403)
    try:
        result=exchange(os.getenv('AUTH_SERVICE_VALIDATION_URL','http://auth-backend:8000/api/internal/auth/service/validate'),data={},timeout=5,
            headers={'X-Internal-Service':name,'X-Internal-Auth-Secret':secret,'X-Request-Id':req.headers.get('X-Request-Id','')[:64]})
    except BridgeError as exc:
        rejected=exc.status in (400,401,403)
        raise BridgeError('服务凭据未通过认证' if rejected else 'Auth 服务暂不可用',
            'SERVICE_AUTH_REJECTED' if rejected else 'SERVICE_AUTH_UNAVAILABLE',403 if rejected else 503,retryable=not rejected) from exc
    require(result.get('serviceName')==name and result.get('appId')==PEER,'服务身份不匹配','SERVICE_AUTH_REJECTED',403)
    return name


def credentials():
    path=os.getenv('AUTH_SERVICE_INTROSPECTION_SECRET_FILE','')
    try: secret=Path(path).read_text().strip() if path else os.getenv('AUTH_SERVICE_INTROSPECTION_SECRET','').strip()
    except OSError as exc: raise BridgeError('本应用服务凭据未配置','SERVICE_AUTH_UNAVAILABLE',503) from exc
    require(bool(secret),'本应用服务凭据未配置','SERVICE_AUTH_UNAVAILABLE',503)
    return {'X-Internal-Service':SELF+'-backend','X-Internal-Auth-Secret':secret,'X-Request-Id':str(uuid4())}


def base_url():
    return os.getenv('COMMERCE_PROCUREMENT_PEER_URL','http://'+PEER+'-backend:8000'+PEER_PREFIX).rstrip('/')


def call(path, data=None):
    return exchange(base_url()+'/'+path.lstrip('/'),data=data,headers=credentials())
