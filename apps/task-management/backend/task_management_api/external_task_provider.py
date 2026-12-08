"""Trusted provider transport; browser requests never supply destinations."""
import json
import socket
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from django.conf import settings

from .external_task_contract import APP_ID, invalid
from .task_permissions import TaskDomainError, request_user_id

MAX_RESPONSE_BYTES = 2 * 1024 * 1024


def providers():
    return getattr(settings, "TASK_EXTERNAL_PROVIDERS", {})


def provider(app_id):
    config = providers().get(app_id)
    if not APP_ID.fullmatch(app_id) or not isinstance(config, dict) or not config.get("enabled", True):
        raise TaskDomainError("来源系统未接入或已停用", code="EXTERNAL_SOURCE_UNAVAILABLE", status=404)
    url = urlsplit(config.get("baseUrl", ""))
    if (url.scheme not in ({"https", "http"} if config.get("allowHttp") is True else {"https"})
            or not url.hostname or url.username or url.password or url.query or url.fragment):
        raise TaskDomainError("来源系统接口配置无效", code="EXTERNAL_SOURCE_CONFIG", status=503)
    return config


def context(request):
    user_id = request_user_id(request)
    actor_id = str(getattr(request, "auth_actor_user_id", "") or user_id)
    if not user_id:
        raise TaskDomainError("请先登录", code="USER_REQUIRED", status=401)
    return {"userId": user_id, "actorId": actor_id}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def call(request, app_id, endpoint, payload):
    # Only these fixed endpoints may receive a user's platform bearer. The
    # provider must independently introspect it; body IDs are not credentials.
    if endpoint not in {"sync", "lookup", "commands", "operations", "locate"}:
        raise ValueError("Unknown provider operation")
    config = provider(app_id)
    from . import platform  # initialize the shared package path outside Docker too
    from platform_auth.client import extract_request_auth_token
    token = extract_request_auth_token(request)
    if not token:
        raise TaskDomainError("登录凭据已失效", code="USER_REQUIRED", status=401)
    identity = context(request)
    body = json.dumps({"protocolVersion": 1, "appId": app_id, **identity, **payload},
                      ensure_ascii=False, allow_nan=False).encode()
    outbound = Request(config["baseUrl"].rstrip("/") + "/" + endpoint, data=body, method="POST",
                       headers={"Content-Type": "application/json", "Accept": "application/json",
                                "Authorization": "Bearer " + token})
    try:
        # No ambient proxies or redirects: credentials stay at the configured
        # trusted origin. A page is bounded; no network call holds database locks.
        with build_opener(ProxyHandler({}), NoRedirect()).open(outbound, timeout=8) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            invalid()
        result = json.loads(raw)
    except HTTPError as exc:
        if exc.code in {401, 403}:
            raise TaskDomainError("来源系统拒绝当前身份访问", code="EXTERNAL_ACCESS_DENIED", status=403) from None
        raise TaskDomainError("来源系统暂时不可用，请稍后重试", code="EXTERNAL_SOURCE_UNAVAILABLE", status=503) from None
    except (URLError, OSError, socket.timeout, HTTPException):
        raise TaskDomainError("来源系统响应未确认，请查询原操作结果", code="EXTERNAL_RESULT_UNKNOWN", status=503) from None
    except (ValueError, UnicodeError, RecursionError):
        invalid()
    return validate_envelope(result, app_id, identity)


def validate_envelope(result, app_id, identity):
    if (not isinstance(result, dict) or type(result.get("protocolVersion")) is not int
            or result["protocolVersion"] != 1 or result.get("appId") != app_id
            or any(result.get(key) != value for key, value in identity.items())):
        invalid("来源系统响应的身份或协议版本不匹配")
    return result
