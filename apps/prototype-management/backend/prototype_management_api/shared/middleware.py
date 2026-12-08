from pathlib import Path
import re
import sys

from django.http import JsonResponse


try:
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
    from platform_auth.middleware import AuthTokenMiddleware as PlatformAuthTokenMiddleware
    from platform_auth.security import SameOriginWriteMiddleware as PlatformSameOriginWriteMiddleware


class SameOriginWriteMiddleware(PlatformSameOriginWriteMiddleware):
    # TLS terminates before the platform gateway. Accept only public origins
    # already listed in CSRF_TRUSTED_ORIGINS when the app sees the HTTP hop.
    allow_trusted_origins = True


class AuthTokenMiddleware(PlatformAuthTokenMiddleware):
    default_service_name = "prototype-management-backend"
    public_paths = PlatformAuthTokenMiddleware.public_paths | {
        "/api/prototype-management/health/",
        "/api/prototype-management/health/live",
        "/api/prototype-management/health/ready",
        "/api/prototype-management/internal/linked-account-permissions/",
    }

    def __call__(self, request):
        # Removed resources have no identity or upstream dependency. Do not turn
        # an old bookmark/request into authentication recovery or BFF traffic.
        if re.match(
            r"^/api/prototype-management/(?:software-requirements(?:/|$)|"
            r"internal/project-purges(?:/|$)|"
            r"(?:school|internal-prototypes)/projects/[^/]+/structure-tree/?$)",
            request.path,
        ):
            return JsonResponse({"ok": False, "code": "NOT_FOUND", "error": "接口不存在"}, status=404)
        return super().__call__(request)
