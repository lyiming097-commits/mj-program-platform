from django.db import transaction
from django.db.models import Q

from .api_utils import ApiError, api_view, audit, body, current_user, method, ok, permission_codes, require_permission
from .models import AppUser, AuditLog, Opportunity, Permission, Role, RoleAssignmentConfig, RoleAssignmentRule, Solution
from .org_client import AuthOrgError, department_tree, organization_snapshot
from .role_assignments import (
    ROLE_NOTES,
    discard_stale_existing_employee_rules,
    fixed_roles,
    list_rules,
    normalize_rules,
)
from .serializers import user_out
from .search_utils import filter_queryset_search


ROLE_ASSIGNMENT_AUDIT_OBJECT_ID = 1


@api_view
def auth_me(request):
    method(request, "GET")
    return ok(user_out(current_user(request)))


@api_view
def users(request, user_id=None, action=None):
    actor = require_permission(request, "system.menu")
    if request.method == "GET":
        query = AppUser.objects.prefetch_related("roles", "roles__permissions").order_by("name", "id")
        keyword = request.GET.get("keyword", "").strip()
        if keyword:
            query = filter_queryset_search(query, keyword, ("name", "auth_user_id"))
        if user_id:
            return ok(user_out(query.get(pk=user_id)))
        page = max(int(request.GET.get("page", 1)), 1)
        page_size = min(max(int(request.GET.get("page_size", 20)), 1), 100)
        total = query.count()
        items = [user_out(item) for item in query[(page - 1) * page_size:page * page_size]]
        return ok({"items": items, "total": total, "page": page, "page_size": page_size})

    payload = body(request)
    if request.method == "POST":
        auth_user_id = str(payload.get("user_id") or payload.get("username") or "").strip()
        if not auth_user_id:
            raise ApiError("请选择 Auth 组织目录中的员工", 422)
        user, _ = AppUser.objects.update_or_create(
            auth_user_id=auth_user_id,
            defaults={"name": str(payload.get("name") or auth_user_id), "status": payload.get("status", "active")},
        )
    elif request.method == "PUT" and user_id:
        user = AppUser.objects.get(pk=user_id)
        if action == "status":
            user.status = str(payload.get("status") or "active")
            user.save(update_fields=["status", "updated_at"])
            return ok(None, "用户状态已更新")
        if "name" in payload:
            user.name = str(payload["name"]).strip() or user.name
        if "status" in payload:
            user.status = str(payload["status"])
    else:
        raise ApiError("请求方法不受支持", 405)
    role_ids = payload.get("role_ids")
    user.save()
    if isinstance(role_ids, list):
        user.roles.set(Role.objects.filter(id__in=role_ids, status="active"))
    return ok(user_out(user), "用户权限已保存")


def _permission_out(item, nested=False):
    result = {
        "id": item.id,
        "code": item.code,
        "name": item.name,
        "type": item.type,
        "resource": item.resource,
        "action": item.action,
        "field_key": item.field_key,
        "description": item.description,
        "parent_id": item.parent_id,
        "sort_order": item.sort_order,
    }
    if nested:
        result["children"] = [_permission_out(child, True) for child in item.children.order_by("sort_order", "id")]
    return result


@api_view
def roles(request, role_id=None, action=None):
    require_permission(request, "system.menu")
    if request.method == "GET":
        if action == "permissions" and role_id:
            role = Role.objects.get(pk=role_id, status="active")
            return ok(list(role.permissions.values_list("id", flat=True)))
        if action == "permissions-list":
            return ok([_permission_out(item) for item in Permission.objects.order_by("sort_order", "id")])
        if action == "permissions-tree":
            roots = Permission.objects.filter(parent__isnull=True).order_by("sort_order", "id")
            return ok([_permission_out(item, True) for item in roots])
        return ok([{
            "id": item.id,
            "name": item.name,
            "code": item.code,
            "description": ROLE_NOTES.get(item.code, item.description),
            "status": item.status,
            "permission_count": item.permissions.count(),
            "user_count": item.users.count(),
        } for item in Role.objects.filter(status="active").order_by("id")])

    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        raise ApiError("角色与权限由代码预设，不支持在线修改", 405, "ROLE_DEFINITION_FIXED")
    raise ApiError("请求方法不受支持", 405)


@api_view
def role_assignment_directory(request):
    require_permission(request, "system.menu")
    method(request, "GET")
    try:
        departments, employees, revision = organization_snapshot()
    except AuthOrgError as exc:
        raise ApiError(str(exc), 503, "AUTH_ORG_UNAVAILABLE") from exc
    return ok({
        "departments": department_tree(departments),
        "employees": employees,
        "orgRevision": revision,
    })


@api_view
def role_assignments(request):
    actor = require_permission(request, "system.menu")
    if request.method == "GET":
        config, _ = RoleAssignmentConfig.objects.get_or_create(key="default")
        return ok({
            "roles": fixed_roles(),
            "items": list_rules(),
            "revision": config.revision,
            "configured": config.configured,
        })

    method(request, "PUT")
    payload = body(request)
    items = payload.get("items")
    if not isinstance(items, list):
        raise ApiError("授权规则必须是数组", 422, "VALIDATION_ERROR")
    try:
        departments, employees, org_revision = organization_snapshot()
    except AuthOrgError as exc:
        raise ApiError(str(exc), 503, "AUTH_ORG_UNAVAILABLE") from exc
    if str(payload.get("orgRevision")) != str(org_revision):
        raise ApiError("组织架构已更新，请刷新后重新配置", 409, "ORG_REVISION_CONFLICT")
    try:
        items, discarded_stale_rules = discard_stale_existing_employee_rules(items, employees)
        normalized = normalize_rules(items, departments, employees)
        expected_revision = int(payload.get("revision"))
    except (TypeError, ValueError) as exc:
        raise ApiError(str(exc), 422, "VALIDATION_ERROR") from exc

    with transaction.atomic():
        config, _ = RoleAssignmentConfig.objects.select_for_update().get_or_create(key="default")
        if config.revision != expected_revision:
            raise ApiError("权限配置已被其他管理员更新，请刷新后重试", 409, "REVISION_CONFLICT")
        RoleAssignmentRule.objects.all().delete()
        RoleAssignmentRule.objects.bulk_create([
            RoleAssignmentRule(**item, created_by=actor.auth_user_id)
            for item in normalized
        ])
        config.configured = True
        config.revision += 1
        config.save(update_fields=["configured", "revision", "updated_at"])

    result = list_rules()
    audit(
        request,
        object_type="role_assignment",
        object_id=ROLE_ASSIGNMENT_AUDIT_OBJECT_ID,
        action="update",
        after={
            "revision": config.revision,
            "rule_count": len(result),
            "discarded_stale_rule_count": len(discarded_stale_rules),
        },
        summary=(
            f"更新商城角色授权来源，共 {len(result)} 条规则"
            + (f"，并移除 {len(discarded_stale_rules)} 条失效人员授权" if discarded_stale_rules else "")
        ),
    )
    return ok({
        "roles": fixed_roles(),
        "items": result,
        "revision": config.revision,
        "configured": True,
        "orgRevision": org_revision,
        "discardedStaleRuleCount": len(discarded_stale_rules),
    }, (
        f"权限分配已保存，已移除 {len(discarded_stale_rules)} 条失效人员授权"
        if discarded_stale_rules else "权限分配已保存"
    ))


@api_view
def user_directory(request):
    require_permission(request, "system.menu")
    method(request, "GET")
    try:
        departments, employees, revision = organization_snapshot()
    except AuthOrgError as exc:
        raise ApiError(str(exc), 503, "AUTH_ORG_UNAVAILABLE") from exc
    return ok({"departments": department_tree(departments), "employees": employees, "orgRevision": revision})


@api_view
def users_bulk(request):
    require_permission(request, "system.menu")
    method(request, "POST")
    payload = body(request)
    try:
        _departments, employees, revision = organization_snapshot()
    except AuthOrgError as exc:
        raise ApiError(str(exc), 503, "AUTH_ORG_UNAVAILABLE") from exc
    if str(payload.get("orgRevision")) != str(revision):
        raise ApiError("组织架构已更新，请重新选择人员", 409, "ORG_REVISION_CONFLICT")
    employee_by_id = {str(item.get("userId") or ""): item for item in employees}
    user_ids = [str(value).strip() for value in payload.get("userIds", []) if str(value).strip()]
    missing = [value for value in user_ids if value not in employee_by_id]
    if missing:
        raise ApiError("部分员工已离职或账号不可用，请重新选择", 409, "ORG_REVISION_CONFLICT")
    roles = Role.objects.filter(id__in=payload.get("roleIds", []), status="active")
    with transaction.atomic():
        result = []
        for user_id in user_ids:
            employee = employee_by_id[user_id]
            user, _ = AppUser.objects.update_or_create(
                auth_user_id=user_id,
                defaults={"name": str(employee.get("name") or employee.get("rawName") or user_id), "avatar_url": str(employee.get("avatarUrl") or ""), "status": "active"},
            )
            user.roles.set(roles)
            result.append(user_out(user))
    return ok({"items": result, "orgRevision": revision}, "成员角色已保存")


@api_view
def audit_logs(request):
    method(request, "GET")
    user = current_user(request)
    permissions = set(permission_codes(user))
    object_type = request.GET.get("object_type", "").strip()
    object_id = request.GET.get("object_id", "").strip()
    opportunity_id = request.GET.get("opportunity_id", "").strip()
    if not user.can_use_system_admin and "audit.menu" not in permissions:
        if "opportunity.menu" not in permissions or not (opportunity_id or object_id):
            raise ApiError("无权限查看审计日志", 403, "FORBIDDEN")
        from .views_sales import _crm_visible_opportunity_ids, _crm_visible_solutions

        if object_type == "solution" and object_id:
            if not _crm_visible_solutions(request, user).filter(pk=object_id).exists():
                raise ApiError("请求的项目记录不存在或无权访问", 404, "NOT_FOUND")
        else:
            target_opportunity_id = opportunity_id or (object_id if object_type == "opportunity" else "")
            try:
                target_opportunity_id = int(target_opportunity_id)
            except (TypeError, ValueError) as exc:
                raise ApiError("商机编号无效", 422, "VALIDATION_ERROR") from exc
            can_review_all = "solution.review" in permissions
            if can_review_all:
                visible = Opportunity.objects.filter(pk=target_opportunity_id, is_deleted=False).exists()
            else:
                visible = target_opportunity_id in set(_crm_visible_opportunity_ids(request, user))
            if not visible:
                raise ApiError("请求的项目记录不存在或无权访问", 404, "NOT_FOUND")

    query = AuditLog.objects.select_related("operator").order_by("-created_at")
    action = request.GET.get("action", "").strip()
    keyword = request.GET.get("keyword", "").strip()
    if object_type:
        query = query.filter(object_type=object_type)
    if object_id:
        try:
            query = query.filter(object_id=int(object_id))
        except ValueError as exc:
            raise ApiError("操作对象编号无效", 422, "VALIDATION_ERROR") from exc
    if opportunity_id:
        try:
            opportunity_id_value = int(opportunity_id)
        except ValueError as exc:
            raise ApiError("商机编号无效", 422, "VALIDATION_ERROR") from exc
        solution_ids = Solution.objects.filter(opportunity_id=opportunity_id_value).values_list("id", flat=True)
        if object_type == "solution":
            query = query.filter(object_id__in=solution_ids)
        elif object_type == "opportunity":
            query = query.filter(object_id=opportunity_id_value)
        elif not object_type:
            query = query.filter(
                Q(object_type="opportunity", object_id=opportunity_id_value)
                | Q(object_type="solution", object_id__in=solution_ids)
            )
    if action:
        query = query.filter(action=action)
    if keyword:
        query = filter_queryset_search(query, keyword, ("change_summary", "operator_name"))
    page = max(int(request.GET.get("page", 1)), 1)
    page_size = min(max(int(request.GET.get("page_size", 20)), 1), 100)
    total = query.count()
    items = [{
        "id": item.id,
        "object_type": item.object_type,
        "object_id": item.object_id,
        "action": item.action,
        "operator_id": item.operator_id,
        "operator_name": item.operator_name,
        "before_json": item.before_json,
        "after_json": item.after_json,
        "change_summary": item.change_summary,
        "ip_address": item.ip_address,
        "created_at": item.created_at.isoformat(),
    } for item in query[(page - 1) * page_size:page * page_size]]
    return ok({"items": items, "total": total, "page": page, "page_size": page_size})
