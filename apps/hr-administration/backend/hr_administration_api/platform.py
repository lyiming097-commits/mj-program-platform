from http.client import HTTPConnection, HTTPException
from http.cookies import SimpleCookie
import json
from pathlib import Path
import sys

from django.conf import settings

try:
    from platform_auth.client import AUTH_COOKIE_NAME
    from platform_auth.middleware import AuthTokenMiddleware as PlatformAuthTokenMiddleware
    from platform_auth.security import SameOriginWriteMiddleware as PlatformSameOriginWriteMiddleware
except ModuleNotFoundError as exc:
    if exc.name != "platform_auth":
        raise
    for parent in Path(__file__).resolve().parents:
        shared_package = parent / "packages" / "platform-backend"
        if shared_package.is_dir():
            sys.path.insert(0, str(shared_package))
            break
    else:
        raise
    from platform_auth.client import AUTH_COOKIE_NAME
    from platform_auth.middleware import AuthTokenMiddleware as PlatformAuthTokenMiddleware
    from platform_auth.security import SameOriginWriteMiddleware as PlatformSameOriginWriteMiddleware


class SameOriginWriteMiddleware(PlatformSameOriginWriteMiddleware):
    # TLS terminates before the platform gateway. Accept only public origins
    # already listed in CSRF_TRUSTED_ORIGINS when the app sees the HTTP hop.
    allow_trusted_origins = True


class AuthTokenMiddleware(PlatformAuthTokenMiddleware):
    default_service_name = "hr-administration-backend"
    public_paths = PlatformAuthTokenMiddleware.public_paths | {
        "/api/hr-administration/health/",
        "/api/hr-administration/health/live",
        "/api/hr-administration/health/ready",
    }

    def __call__(self, request):
        if not settings.HR_DIRECTORY_PREVIEW or request.path != "/api/hr-administration/organization/directory":
            return super().__call__(request)

        # The local preview is not registered as a production Auth service.
        # Validate the same browser session with Auth before reading the local database.
        if request.META.get("REMOTE_ADDR") != "127.0.0.1":
            return self._error("预览服务仅接受本机转发。", 403, code="HR_PREVIEW_LOCAL_ONLY")
        token = request.COOKIES.get(AUTH_COOKIE_NAME)
        if not token:
            return self._error("请先登录平台。", 401, code="MISSING_AUTH_TOKEN")

        cookies = SimpleCookie({AUTH_COOKIE_NAME: token})
        client = HTTPConnection("127.0.0.1", 18080, timeout=5)
        try:
            client.request("GET", "/api/auth/session/validate", headers={"Cookie": cookies[AUTH_COOKIE_NAME].OutputString()})
            response = client.getresponse()
            if response.status in {401, 403}:
                return self._error("平台登录已失效。", response.status, code="INVALID_AUTH_TOKEN")
            if response.status != 200:
                raise ValueError("Auth session validation unavailable")
            identity = json.load(response)
            if not isinstance(identity, dict) or not identity.get("userId"):
                raise ValueError("Auth session identity missing")
        except (OSError, HTTPException, ValueError):
            return self._error("暂时无法验证平台登录。", 503, code="AUTH_UNAVAILABLE")
        finally:
            client.close()

        request.auth_introspection = identity
        return self.get_response(request)
