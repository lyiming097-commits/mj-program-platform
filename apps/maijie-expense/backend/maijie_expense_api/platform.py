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
    # TLS terminates before the platform gateway. Use the same explicitly
    # configured public origins as the starter app for the internal HTTP hop.
    allow_trusted_origins = True


class ExpenseAccessMiddleware:
    """Limit every business endpoint to the effective configured role members."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from django.http import JsonResponse
        from .access import has_module_access
        from .org_client import AuthOrgClientError

        if (request.method == "OPTIONS"
                or not request.path.startswith("/api/maijie-expense/")
                or request.path in AuthTokenMiddleware.public_paths):
            return self.get_response(request)
        if getattr(request, "auth_can_use_system_admin", False):
            return self.get_response(request)
        try:
            allowed = has_module_access(request)
        except AuthOrgClientError as exc:
            return JsonResponse({"ok": False, "code": "AUTH_ORG_UNAVAILABLE", "error": str(exc)}, status=exc.status_code)
        if not allowed:
            return JsonResponse({
                "ok": False,
                "code": "EXPENSE_ACCESS_REQUIRED",
                "error": "当前账号没有报销模块访问权限，请联系管理员在报销权限设置中授权。",
            }, status=403)
        return self.get_response(request)


class AuthTokenMiddleware(PlatformAuthTokenMiddleware):
    default_service_name = "maijie-expense-backend"
    def process_exception(self, request, exception):
        from .org_client import AuthOrgClientError
        from django.http import JsonResponse
        if isinstance(exception, AuthOrgClientError):
            return JsonResponse({"ok": False, "error": str(exception), "code": "AUTH_ORG_UNAVAILABLE"}, status=exception.status_code)

    public_paths = PlatformAuthTokenMiddleware.public_paths | {
        "/api/maijie-expense/health/",
        "/api/maijie-expense/health/live",
        "/api/maijie-expense/health/ready",
    }
