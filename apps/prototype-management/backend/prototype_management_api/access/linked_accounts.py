"""Service-only permission resolution for independent school-system logins."""
import hmac
import os
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from .models import AppConfigurationRevision
from .permission_service import get_user_app_permission, can_manage_linked_accounts
from ..shared.http import _body, _error, _org_error
from ..shared.integrations.org_client import _post, AuthOrgClientError


@csrf_exempt
@require_POST
def resolve_linked_permissions(request):
    path = os.environ.get("PLATFORM_PERMISSION_SECRET_FILE", "")
    try:
        if path:
            with open(path, encoding="utf-8") as stream:
                secret = stream.read().strip()
        else:
            secret = os.environ.get("PLATFORM_PERMISSION_SECRET", "").strip()
    except OSError:
        secret = ""
    if (not secret or request.headers.get("X-Linked-Account-Service") != "school-proposal-backend"
            or not hmac.compare_digest(secret, request.headers.get("X-Linked-Account-Secret", ""))):
        return _error("权限服务认证失败", status=403, code="FORBIDDEN")
    payload = _body(request)
    if isinstance(payload, dict) and payload.get('action') == 'mcp-context':
        from .internal_prototypes import internal_scope
        uid = payload.get('platform_user_id')
        if not isinstance(uid, str) or not uid.strip() or len(uid) > 64:
            return _error('平台人员 ID 无效', status=400, code='INVALID_USER')
        try:
            scope = internal_scope(uid)
            permission = get_user_app_permission(uid) if scope['active'] else ''
            return JsonResponse({'platform_user_id': uid, 'personnel_active': scope['active'],
                'permission': permission, 'scope': scope,
                'can_manage_linked_accounts': permission == 'admin' or can_manage_linked_accounts(uid)})
        except AuthOrgClientError as exc:
            return _org_error(exc)
    if isinstance(payload, dict) and payload.get("action") == "search":
        try:
            data = _post("users/search", {"keyword": str(payload.get("q", ""))[:200], "status": "active", "accountStatus": "enabled", "includeDepartments": True, "offset": max(0, int(payload.get("offset", 0))), "limit": 100})
        except (ValueError, TypeError):
            return _error("分页参数无效", status=400, code="INVALID_OFFSET")
        except AuthOrgClientError as exc:
            return _org_error(exc)
        return JsonResponse({"items": data.get("items", []), "total": data.get("total", 0)})
    if isinstance(payload, dict) and payload.get("action") == "visibility-people":
        ids = payload.get("platform_user_ids")
        if not isinstance(ids, list) or len(ids) > 1000 or any(not isinstance(uid, str) or not uid.strip() or len(uid) > 64 for uid in ids):
            return _error("平台人员 ID 无效", status=400, code="INVALID_USER")
        items, revision = [], None
        try:
            from ..shared.integrations.org_client import _response_revision
            for start in range(0, len(ids), 100):
                batch = ids[start:start + 100]
                data = _post("users/departments", {"userIds": batch, "status": "active", "accountStatus": "enabled", "includeEmployeeProfiles": True})
                revision = _response_revision(data, revision)
                if not isinstance(data.get("items"), list):
                    raise AuthOrgClientError("人员目录返回无效数据", 503)
                for uid in batch:
                    row = next((r for r in data["items"] if isinstance(r, dict) and str(r.get("userId")) == uid), {})
                    person = row.get("employee") or {}
                    active = row.get("found") is True and row.get("matchesFilters") is True
                    if not isinstance(person, dict) or (active and (str(person.get("userId")) != uid or not (person.get("rawName") or person.get("name")))):
                        raise AuthOrgClientError("人员目录返回无效资料", 503)
                    items.append({"userId": uid, "name": person.get("rawName") or person.get("name") or "", "active": active})
        except AuthOrgClientError as exc:
            return _org_error(exc)
        return JsonResponse({"items": items})
    if isinstance(payload, dict) and payload.get("action") == "internal-scope":
        from .internal_prototypes import internal_scope
        user_id = payload.get("platform_user_id", "")
        if not isinstance(user_id, str) or len(user_id) > 64:
            return _error("平台人员 ID 无效", status=400, code="INVALID_USER")
        try:
            return JsonResponse(internal_scope(user_id))
        except AuthOrgClientError as exc:
            return _org_error(exc)
    user_id = payload.get("platform_user_id") if isinstance(payload, dict) else None
    if not isinstance(user_id, str) or not user_id.strip() or len(user_id) > 64:
        return _error("平台人员 ID 无效", status=400, code="INVALID_USER")
    user_id = user_id.strip()
    try:
        organization = _post("users/departments", {"userIds": [user_id], "status": "all", "accountStatus": "all", "includeEmployeeProfiles": True})
        person = next((item for item in organization.get("items", []) if item.get("userId") == user_id and item.get("found")), {})
        employee = person.get("employee") or {}
        active = employee.get("status") in {"active", "在职"} and employee.get("accountStatus") in {"enabled", "启用"}
        permission = get_user_app_permission(user_id) if active else ""
        manager = (permission == "admin" or can_manage_linked_accounts(user_id)) if active else False
        revision = AppConfigurationRevision.objects.filter(key="permissions").values_list("revision", flat=True).first() or 1
    except AuthOrgClientError as exc:
        return _org_error(exc)
    return JsonResponse({"platform_user_id": user_id, "name": employee.get("rawName") or employee.get("name") or user_id,
        "personnel_active": active, "permission": permission, "can_manage_linked_accounts": manager,
        "revision": f"{revision}:{organization.get('orgRevision', '')}"})
