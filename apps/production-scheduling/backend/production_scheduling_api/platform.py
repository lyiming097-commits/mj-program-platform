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
    public_prefixes = ('/api/internal/production-scheduling/v1/',)
    default_service_name = "production-scheduling-backend"
    public_paths = PlatformAuthTokenMiddleware.public_paths | {
        "/api/production-scheduling/health/",
        "/api/production-scheduling/health/live",
        "/api/production-scheduling/health/ready",
    }


class WhitelistMiddleware:
    """Protect every business endpoint, including downloads and future routes."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from django.http import JsonResponse
        business = request.path.startswith('/api/production-scheduling/')
        public = request.path in AuthTokenMiddleware.public_paths
        if business and not public and request.method != 'OPTIONS':
            if not getattr(request, 'auth_user_id', ''):
                return JsonResponse({'ok': False, 'code': 'UNAUTHENTICATED', 'error': '请先登录'}, status=401)
            if getattr(request, 'auth_can_use_system_admin', False) is not True:
                return JsonResponse({'ok': False, 'code': 'APP_WHITELIST_REQUIRED',
                                     'error': '生产排程目前仅对白名单用户开放'}, status=403)
        response = self.get_response(request)
        if business and not public:
            response['Cache-Control'] = 'private, no-store'
            response['Vary'] = 'Cookie, Authorization'
        return response
