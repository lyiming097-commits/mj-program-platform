from django.db import connection
from django.http import JsonResponse
from django.views.decorators.http import require_GET
from ..shared.integrations.org_client import AuthOrgClientError, get_auth_organization_snapshot
from ..shared.http import _org_error
from ..access.permission_service import APP_PERMISSION_ADMIN, get_request_app_permission
from ..access.permissions import _ensure_app_admin
from ..access.permission_service import can_manage_linked_accounts


def health(_request):
    return JsonResponse({"ok": True})


def health_live(_request):
    return JsonResponse({"ok": True})


def health_ready(_request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        return JsonResponse({
            "ok": False,
            "code": "DATABASE_UNAVAILABLE",
            "database": "unavailable",
        }, status=503)
    return JsonResponse({"ok": True, "database": "ok"})


@require_GET
def employee_directory(request):
    denied = _ensure_app_admin(request)
    if denied is not None:
        return denied
    try:
        _departments, employees, org_revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        return _org_error(exc)
    return JsonResponse({
        "items": employees,
        "count": len(employees),
        "orgRevision": org_revision,
        "directorySource": "auth",
    })


def session(request):
    unavailable = False
    internal_unavailable = False
    internal_view = False
    try:
        app_permission = get_request_app_permission(request)
        linked_manager = app_permission == APP_PERMISSION_ADMIN or can_manage_linked_accounts(request.auth_user_id)
    except AuthOrgClientError:
        # Identity remains valid when the organization directory is temporarily unavailable.
        # Permission checks fail closed until the directory can be read again.
        app_permission = ""
        unavailable = True
        linked_manager = False
        internal_view = False
    if not unavailable:
        try:
            from ..access.internal_prototypes import can_view_internal
            internal_view = can_view_internal(request)
        except AuthOrgClientError:
            internal_unavailable = True
    return JsonResponse({
        "ok": True,
        "userId": request.auth_user_id,
        "name": request.auth_user_name,
        "actorUserId": request.auth_actor_user_id,
        "actorName": request.auth_actor_name,
        "isProxying": request.auth_is_proxy,
        "canUseSystemAdmin": request.auth_can_use_system_admin,
        "appPermission": app_permission,
        "canManageApp": app_permission == APP_PERMISSION_ADMIN,
        "canViewApp": bool(app_permission),
        "canViewInternalPrototypes": internal_view,
        "internalPrototypesUnavailable": internal_unavailable,
        "canEditApp": app_permission == APP_PERMISSION_ADMIN,
        "permissionsUnavailable": unavailable,
        "canManageLinkedAccounts": linked_manager,
    })
