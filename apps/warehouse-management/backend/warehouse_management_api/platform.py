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
    # TLS terminates before the platform gateway. Accept only public origins
    # already listed in CSRF_TRUSTED_ORIGINS when the app sees the HTTP hop.
    allow_trusted_origins = True


class AuthTokenMiddleware(PlatformAuthTokenMiddleware):
    default_service_name = "warehouse-management-backend"
    public_paths = PlatformAuthTokenMiddleware.public_paths | {
        # Internal views validate the caller's service credentials with Auth.
        # They must not require the browser user token checked by this middleware.
        *('/api/internal/warehouse-management/v1/procurement/' + resource for resource in (
            'bindings', 'inventory', 'inventory-summary', 'receipts', 'issues', 'returns',
            'reservations', 'reservations/commands', 'production-materials/query', 'finished-inbounds', 'assembly-completion-inbounds')),
        "/api/warehouse-management/health/",
        "/api/warehouse-management/health/live",
        "/api/warehouse-management/health/ready",
    }
