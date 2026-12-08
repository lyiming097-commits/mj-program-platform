from django.http import JsonResponse
from django.views.decorators.http import require_GET

from .manifest_registry import AppRegistryError, sync_manifest_modules
from .models import PortalModule
from .health import health_ready


def _serialize_module(module: PortalModule) -> dict:
    return {
        "id": module.module_id,
        "label": module.label,
        "description": module.description,
        "icon": module.icon,
        "path": module.path,
        "status": module.status,
        "sortOrder": module.sort_order,
        "updatedAt": module.updated_at.isoformat(),
    }


def _sync_registry_error() -> JsonResponse | None:
    try:
        sync_manifest_modules()
    except AppRegistryError:
        return JsonResponse(
            {"ok": False, "code": "APP_REGISTRY_UNAVAILABLE", "error": "应用注册表不可用"},
            status=503,
        )
    return None


@require_GET
def portal_health(_request):
    return health_ready(_request)


@require_GET
def portal_session(request):
    introspection = getattr(request, "portal_auth_introspection", {}) or {}
    claims = getattr(request, "portal_auth_claims", {}) or {}
    user_id = getattr(request, "portal_user_id", "")
    actor_user_id = getattr(request, "portal_actor_user_id", "")
    return JsonResponse(
        {
            "ok": True,
            "knownEmployee": bool(introspection.get("knownEmployee")),
            "userId": user_id,
            "name": introspection.get("name", ""),
            "nick": introspection.get("nick", ""),
            "avatarUrl": introspection.get("avatarUrl", "") or claims.get("au", ""),
            "status": introspection.get("status", ""),
            "accountStatus": introspection.get("accountStatus", ""),
            "isSystemAdmin": bool(introspection.get("isSystemAdmin")),
            "isFullAccessUser": bool(introspection.get("isFullAccessUser")),
            "canUseSystemAdmin": bool(introspection.get("canUseSystemAdmin")),
            "canManageEmployeeAccountStatus": bool(introspection.get("canManageEmployeeAccountStatus")),
            "canProxy": bool(introspection.get("canProxy")),
            "canStartProxy": bool(introspection.get("canStartProxy")),
            "canSwitchProxy": bool(introspection.get("canSwitchProxy")),
            "actorUserId": actor_user_id,
            "actorName": introspection.get("actorName", ""),
            "actorAvatarUrl": introspection.get("actorAvatarUrl", ""),
            "actorDisplay": introspection.get("actorDisplay", "") or actor_user_id,
            "isProxying": bool(getattr(request, "portal_is_proxy", False)),
        }
    )


@require_GET
def portal_modules(request):
    registry_error = _sync_registry_error()
    if registry_error is not None:
        return registry_error
    query = PortalModule.objects.filter(is_registered=True)
    # Auth has already evaluated the effective identity, including proxies.
    introspection = getattr(request, "portal_auth_introspection", {}) or {}
    if introspection.get("canUseSystemAdmin") is not True:
        query = query.exclude(module_id="production-scheduling")
    modules = list(query)
    response = JsonResponse({"ok": True, "count": len(modules), "items": [_serialize_module(module) for module in modules]})
    response["Cache-Control"] = "private, no-store"
    response["Vary"] = "Cookie, Authorization"
    return response
