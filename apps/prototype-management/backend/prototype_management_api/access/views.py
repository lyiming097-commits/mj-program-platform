from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods
from ..shared.http import _body, _error, _org_error
from ..shared.errors import ApiError
from ..shared.integrations.org_client import AuthOrgClientError, build_auth_department_tree, get_auth_organization_snapshot
from .permissions import _ensure_app_admin
from .services import _permission_configuration_snapshot, _org_revision_conflict, save_permission_configuration, PERMISSION_MODEL


@csrf_exempt
@require_http_methods(["GET", "POST"])
def permissions_collection(request):
    denied = _ensure_app_admin(request)
    if denied is not None:
        return denied

    if request.method == "GET":
        items, revision = _permission_configuration_snapshot()
        return JsonResponse({
            "items": items,
            "revision": revision,
            "permissionModel": PERMISSION_MODEL,
        })

    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    items = payload.get("items")
    if not isinstance(items, list):
        return _error("权限数据格式错误", status=400, code="INVALID_PERMISSION_ITEMS")

    try:
        departments, employees, org_revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        return _org_error(exc)
    try:
        _org_revision_conflict(payload, org_revision)
        result = save_permission_configuration(payload, departments, employees, org_revision,
                                               getattr(request, 'auth_user_id', ''), request=request)
    except ApiError as exc:
        return exc.response()
    return JsonResponse(result)


@require_GET
def permission_directory(request):
    denied = _ensure_app_admin(request)
    if denied is not None:
        return denied
    try:
        departments, employees, org_revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        return _org_error(exc)
    return JsonResponse({
        "departments": build_auth_department_tree(departments),
        "roles": [],
        "employees": employees,
        "directorySource": "auth",
        "orgRevision": org_revision,
    })
