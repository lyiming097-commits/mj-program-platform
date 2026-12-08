from __future__ import annotations

from django.db import connection
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from .auth import AuthIntrospectionError, _introspection_secret, introspect_auth_token
from .manifest_registry import sync_manifest_modules


@require_GET
def health_live(_request):
    return JsonResponse({"ok": True, "service": "portal-backend", "status": "live"})


@require_GET
def health_ready(_request):
    checks = {
        "database": False,
        "registry": False,
        "authCredential": bool(_introspection_secret()),
        "authService": False,
    }

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            checks["database"] = cursor.fetchone() == (1,)
    except Exception:
        checks["database"] = False

    try:
        sync_manifest_modules()
        checks["registry"] = True
    except Exception:
        checks["registry"] = False

    if checks["authCredential"]:
        try:
            introspect_auth_token("portal-readiness-probe")
        except AuthIntrospectionError as exc:
            checks["authService"] = exc.status_code == 401
        else:
            checks["authService"] = True

    ready = all(checks.values())
    return JsonResponse(
        {
            "ok": ready,
            "service": "portal-backend",
            "status": "ready" if ready else "not_ready",
            "checks": checks,
        },
        status=200 if ready else 503,
    )
