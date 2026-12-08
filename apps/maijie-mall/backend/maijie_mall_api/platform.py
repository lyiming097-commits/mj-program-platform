from pathlib import Path
import sys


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
    # The gateway may terminate HTTPS before forwarding to Django.  Trust the
    # explicitly configured public origins in that deployment topology while
    # retaining the shared middleware's cross-origin protection.
    allow_trusted_origins = True
    excluded_prefixes = ("/api/internal/maijie-mall/",)


class AuthTokenMiddleware(PlatformAuthTokenMiddleware):
    default_service_name = "maijie-mall-backend"
    protected_prefixes = (*PlatformAuthTokenMiddleware.protected_prefixes, "/maijie-mall-media/")
    public_prefixes = (*PlatformAuthTokenMiddleware.public_prefixes, "/api/internal/maijie-mall/")
    public_paths = PlatformAuthTokenMiddleware.public_paths | {
        "/api/maijie-mall/health/",
        "/api/maijie-mall/health/live",
        "/api/maijie-mall/health/ready",
    }
