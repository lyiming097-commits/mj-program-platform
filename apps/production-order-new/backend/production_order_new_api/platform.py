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
    # The app is served through the platform gateway, so the browser origin
    # can be the configured OA host rather than the backend container host.
    allow_trusted_origins = True


class AuthTokenMiddleware(PlatformAuthTokenMiddleware):
    default_service_name = "production-order-new-backend"
    public_prefixes = ("/api/internal/production-order-new/procurement/",)
    public_paths = PlatformAuthTokenMiddleware.public_paths | {
        "/api/production-order-new/health/",
        "/api/production-order-new/health/live",
        "/api/production-order-new/health/ready",
    }
