"""Task-local organization projection. Canonical memberships remain untouched."""
from copy import deepcopy

from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .models import TaskDepartmentUsageScope, TaskDepartmentUsageAudit, TaskDepartment, TaskItem, TaskWorkspace
from .org_client import AuthOrgClientError, get_auth_organization_snapshot, get_auth_organization_revision
from .permissions import get_request_app_permission, APP_PERMISSION_ADMIN


def scope_state(request=None):
    if request is not None and hasattr(request, "_task_usage_state"):
        return request._task_usage_state
    state = TaskDepartmentUsageScope.objects.filter(key__in=["custom-departments", "default"]).order_by("key").first()
    if request is not None:
        request._task_usage_state = state
    return state


def rules_for(state, departments):
    # No saved configuration preserves existing behavior, including future Auth additions.
    available = {str(row["deptId"]) for row in departments}
    return [row for row in state.rules if row["departmentId"] in available] if state else [
        {"departmentId": str(row["deptId"]), "includeDescendants": False} for row in departments]


def coverage(departments, rules):
    """Each actual department is covered by its nearest applicable enabled ancestor."""
    parents = {str(row["deptId"]): str(row.get("parentDeptId") or "") for row in departments}
    enabled = {row["departmentId"]: row["includeDescendants"] for row in rules if row["departmentId"] in parents}
    result = {}
    for department_id in parents:
        current, seen = department_id, set()
        while current in parents and current not in seen:
            seen.add(current)
            if current in enabled and (current == department_id or enabled[current]):
                result[department_id] = current
                break
            current = parents[current]
    return result


def eligible_employees(departments, employees, state):
    if state and state.key == "custom-departments":
        from .custom_departments import project
        if not all("taskDepartments" in e for e in employees):
            _, employees = project(state.rules, departments, employees)
        return [p for p in employees if p.get("taskDepartments") or p.get("isSystemAdmin")]
    if state is None:
        return employees
    covered = coverage(departments, state.rules)
    by_id = {str(row["deptId"]): row for row in departments}
    result, seen = [], set()
    for employee in employees:
        user_id = str(employee.get("userId") or employee.get("id") or "")
        if not user_id or user_id in seen:
            continue
        groups = list(dict.fromkeys(covered[key] for row in employee.get("departments", [])
                                    if (key := str(row.get("deptId") or row.get("id") or "")) in covered))
        if not groups and employee.get("isSystemAdmin") is not True:
            continue
        seen.add(user_id)
        result.append({**employee, "taskDepartments": [by_id[key] for key in groups]})
    return result


def business_departments(queryset=None, *, request=None):
    from .task_permissions import selectable_task_departments
    rows = selectable_task_departments(queryset)
    state = scope_state(request)
    if state is not None and state.key != "custom-departments":
        rows = rows.filter(auth_department_id__in=[row["departmentId"] for row in state.rules])
    return rows


def placement_departments(queryset=None):
    """Keep covered physical trees writable under their original object ACL.

    Selectors still use business_departments. Existing nodes in an absorbed
    tree can accept edits/children without moving or rewriting that tree.
    """
    from .task_permissions import selectable_task_departments
    rows = selectable_task_departments(queryset)
    state = scope_state()
    if state is None or state.key == "custom-departments":
        return rows
    local = list(selectable_task_departments().values("pk", "auth_department_id", "parent_id"))
    auth_ids = {row["pk"]: row["auth_department_id"] for row in local}
    departments = [{"deptId": row["auth_department_id"], "parentDeptId": auth_ids.get(row["parent_id"])} for row in local]
    return rows.filter(auth_department_id__in=coverage(departments, state.rules))


def department_display_ids(departments, *, request=None):
    """Local physical namespace -> displayed department, never an ACL grant."""
    from .task_permissions import selectable_task_departments
    state = scope_state(request)
    if state and state.key == "custom-departments":
        current = selectable_task_departments().values_list("pk", flat=True)
        ids = {pk: pk for pk in current}
        for g in state.rules:
            if not g.get("enabled", True) or int(g["id"]) not in ids:
                continue
            ids.update({int(old): int(g["id"]) for old in g.get("legacyIds", [])})
        return ids
    local = {str(auth_id): pk for pk, auth_id in selectable_task_departments().values_list("pk", "auth_department_id")}
    covered = coverage(departments, state.rules) if state else {key: key for key in local}
    return {local[key]: local[owner] for key, owner in covered.items() if key in local and owner in local}


def project_department_tree(tree, *, state=None, employees=None):
    """Pure presentation projection: names/IDs stay stable, no ACL membership changes."""
    if state is None:
        state = scope_state()
    if state is None or state.key == "custom-departments":
        return tree
    flat = []
    def flatten(rows):
        for row in rows:
            flat.append(row)
            flatten(row.get("children", []))
    flatten(tree)
    by_id = {row["id"]: row for row in flat}
    auth_rows = [{"deptId": row["authDepartmentId"],
                  "parentDeptId": by_id.get(row["parentId"], {}).get("authDepartmentId", "")}
                 for row in flat]
    covered = coverage(auth_rows, state.rules)
    enabled = {rule["departmentId"] for rule in state.rules}
    nodes = {row["id"]: {**deepcopy(row), "children": [], "members": []}
             for row in flat if row["authDepartmentId"] in enabled}
    auth_to_id = {row["authDepartmentId"]: row["id"] for row in flat}
    seen_members = {key: set() for key in nodes}
    actual_memberships = None if employees is None else {
        str(person.get("userId") or person.get("id")): {str(row.get("deptId") or row.get("id")) for row in person.get("departments", [])}
        for person in employees
    }
    for row in flat:
        owner = auth_to_id.get(covered.get(row["authDepartmentId"]))
        if owner not in nodes:
            continue
        for member in row.get("members", []):
            user_id = member.get("userId") or member.get("id")
            if actual_memberships is not None and row["authDepartmentId"] not in actual_memberships.get(user_id, set()):
                continue
            if user_id in seen_members[owner]:
                continue
            seen_members[owner].add(user_id)
            # Child supervisors never become ancestor supervisors by grouping.
            nodes[owner]["members"].append({**member, "role": member.get("role") if owner == row["id"] else "成员",
                                            "actualDepartmentId": row["id"], "actualDepartmentName": row["name"]})
    roots = []
    for key, node in nodes.items():
        parent, seen = node["parentId"], {key}
        while parent in by_id and parent not in nodes and parent not in seen:
            seen.add(parent)
            parent = by_id[parent]["parentId"]
        node["parentId"] = parent if parent in nodes and parent not in seen else ""
        if node["parentId"]:
            nodes[node["parentId"]]["children"].append(node)
        else:
            roots.append(node)
    return roots


def user_is_covered(user_id, departments, employees, state):
    if state.key == "custom-departments":
        return any(p["userId"] == user_id for p in eligible_employees(departments, employees, state))
    covered = coverage(departments, state.rules)
    return any(str(person.get("userId")) == user_id and any(
        str(row.get("deptId") or row.get("id")) in covered for row in person.get("departments", [])
    ) for person in employees)


def can_use_tasks(request):
    state = scope_state(request)
    if state is None or get_request_app_permission(request) == APP_PERMISSION_ADMIN:
        return True
    departments, employees, revision = get_auth_organization_snapshot()
    request._task_usage_org_snapshot = (departments, employees, revision)
    if state.key == "custom-departments":
        from .custom_departments import fresh_directory
        _, people, _ = fresh_directory(state, (departments, employees, revision), sync=True)
        return any(p["userId"] == request.auth_user_id and p["taskDepartments"] for p in people)
    # Use the same trimmed Auth tree as the preview. Historical path metadata
    # may mention a globally disabled ancestor and must not grant eligibility.
    return user_is_covered(request.auth_user_id, departments, employees, state)


class TaskUsageScopeMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method != "OPTIONS" and getattr(request, "auth_user_id", ""):
            try:
                if not can_use_tasks(request):
                    return JsonResponse({"ok": False, "code": "TASK_USAGE_SCOPE_DENIED",
                                         "error": "当前人员不在任务系统启用范围内，请联系应用管理员"}, status=403)
            except AuthOrgClientError as exc:
                return JsonResponse({"ok": False, "code": "AUTH_ORG_UNAVAILABLE", "error": str(exc)}, status=503)
        return self.get_response(request)


def normalize_rules(items, departments):
    if not isinstance(items, list) or len(items) > 10000:
        raise ValueError("部门配置必须是数组，且不能超过 10000 条")
    available = {str(row["deptId"]) for row in departments}
    rules, seen = [], set()
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("includeDescendants"), bool):
            raise ValueError("包含下级部门必须为布尔值")
        raw = item.get("departmentId")
        if isinstance(raw, bool) or not isinstance(raw, (str, int)) or not str(raw).isdigit():
            raise ValueError("部门 ID 无效")
        key = str(int(raw))
        if key not in available or key in seen:
            raise ValueError("部门不存在或配置重复，请刷新后核对")
        seen.add(key)
        rules.append({"departmentId": key, "includeDescendants": item["includeDescendants"]})
    return sorted(rules, key=lambda row: int(row["departmentId"]))


def preview_scope(departments, employees, rules, before):
    covered = coverage(departments, rules)
    by_id = {str(row["deptId"]): row for row in departments}
    people = []
    for employee in employees:
        actual = [str(row.get("deptId") or row.get("id")) for row in employee.get("departments", [])]
        sources = list(dict.fromkeys(covered[key] for key in actual if key in covered))
        if not sources:
            continue
        people.append({**employee, "coverageSources": [{"departmentId": key, "name": by_id[key]["name"]} for key in sources]})
    people = list({str(row["userId"]): row for row in people}.values())
    new_ids = {row["userId"] for row in people}
    old_coverage = coverage(departments, rules_for(before, departments))
    old_ids = {row["userId"] for row in employees if any(
        str(department.get("deptId") or department.get("id")) in old_coverage
        for department in row.get("departments", [])
    )}
    removed_users = old_ids - new_ids
    old_enabled = {row["departmentId"] for row in rules_for(before, departments)}
    removed_deps = old_enabled - {row["departmentId"] for row in rules}
    local_ids = TaskDepartment.objects.filter(auth_department_id__in=removed_deps).values_list("pk", flat=True)
    affected = TaskItem.objects.filter(is_deleted=False, is_task=True).filter(
        Q(tree_department_id__in=local_ids) | Q(assignee_department_id__in=local_ids)
        | Q(source_department_id__in=local_ids) | Q(origin_department_id__in=local_ids)
        | Q(assignee_user_id__in=removed_users) | Q(assignees__user_id__in=removed_users)
        | Q(created_by_user_id__in=removed_users)).distinct().count()
    return {"employees": people, "effectiveCount": len(people), "enabledCount": len(rules),
            "impact": {"removedDepartmentCount": len(removed_deps), "removedUserCount": len(removed_users),
                       "existingTaskCount": affected}}


@csrf_exempt
@require_http_methods(["GET", "POST"])
def department_usage_settings(request, preview=False):
    from .views import _ensure_app_admin, _body, _error, _org_error, _org_revision_conflict
    from .task_views import _org_snapshot, _department_tree, _department_search_metadata
    from .task_permissions import selectable_task_departments
    denied = _ensure_app_admin(request)
    if denied is not None:
        return denied
    try:
        # Settings always use the full Auth directory, including app-disabled departments.
        current = scope_state()
        if current and current.key == "custom-departments":
            return _error("请在应用部门设置中管理应用部门", status=409, code="CUSTOM_DEPARTMENTS_ACTIVE")
        departments, employees, org_revision = _org_snapshot(request, required=True, scope_employees=False)
        if request.method == "GET":
            state = scope_state()
            local = list(selectable_task_departments().prefetch_related("members"))
            _department_search_metadata(local, departments)
            rules = rules_for(state, departments)
            return JsonResponse({"ok": True, "scopeVersion": 1, "consolidationVersion": 1, "items": rules,
                "tree": _department_tree(local, usage_scope=False), "employees": employees,
                "revision": str(state.revision if state else 0), "orgRevision": str(org_revision),
                "configured": state is not None,
                "unavailableDepartmentCount": len(state.rules) - len(rules) if state else 0,
                "preview": preview_scope(departments, employees, rules, state)})
        payload = _body(request)
        if payload is None:
            return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
        conflict = _org_revision_conflict(payload, org_revision)
        if conflict is not None:
            return conflict
        rules = normalize_rules(payload.get("items"), departments)
        # Shared workspace lock serializes first-save, settings changes and task writes.
        with transaction.atomic():
            workspace, _ = TaskWorkspace.objects.select_for_update().get_or_create(key="default")
            state = TaskDepartmentUsageScope.objects.select_for_update().filter(key="default").first()
            revision = str(state.revision if state else 0)
            if str(payload.get("revision", "")) != revision:
                return _error("部门设置已被其他人修改，请重新加载后核对；当前草稿已保留", status=409, code="REVISION_CONFLICT")
            if str(get_auth_organization_revision()) != str(org_revision):
                return _error("组织架构已变化，请重新加载后核对", status=409, code="ORG_REVISION_CONFLICT")
            result = preview_scope(departments, employees, rules, state)
            if preview:
                return JsonResponse({"ok": True, **result})
            if any(result["impact"].values()) and payload.get("confirmImpact") is not True:
                return _error("请先核对停用范围；现有任务会保留", status=409, code="SCOPE_IMPACT_CONFIRM_REQUIRED", **result)
            old_rules = state.rules if state else None
            next_revision = int(revision) + 1
            TaskDepartmentUsageScope.objects.update_or_create(key="default", defaults={
                "rules": rules, "revision": next_revision, "updated_by": request.auth_actor_user_id})
            TaskDepartmentUsageAudit.objects.create(before_rules=old_rules, after_rules=rules,
                revision=next_revision, org_revision=org_revision,
                user_id=request.auth_user_id, actor_user_id=request.auth_actor_user_id)
            workspace.revision += 1
            workspace.save(update_fields=["revision", "updated_at"])
            return JsonResponse({"ok": True, "revision": str(next_revision), "orgRevision": str(org_revision), **result})
    except AuthOrgClientError as exc:
        return _org_error(exc)
    except ValueError as exc:
        return _error(str(exc), status=400, code="INVALID_DEPARTMENT_SCOPE")


@csrf_exempt
@require_http_methods(["POST"])
def department_usage_preview(request):
    return department_usage_settings(request, preview=True)
