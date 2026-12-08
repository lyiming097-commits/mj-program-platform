"""Price responsibility sources, live department membership and exclusions."""
from copy import deepcopy
import json

SCOPE_KEYS = ("departments", "employees", "excludedEmployees")


class ScopeError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def person_scopes(people=()):
    return {"departments": [], "employees": deepcopy(list(people)), "excludedEmployees": []}


def configured_scopes(settings, stage):
    if settings is None:
        return person_scopes()
    if stage == "release":
        return deepcopy(settings.release_recipient_scopes or person_scopes(settings.release_recipients))
    return deepcopy(settings.owner_scopes.get(stage, person_scopes(settings.owners.get(stage, []))))


def organization_snapshot(request):
    from . import views
    if not hasattr(request, "_price_workflow_directory"):
        request._price_workflow_directory = views.get_auth_organization_snapshot()
    return request._price_workflow_directory


def department_descendants(departments):
    children = {}
    for row in departments:
        uid = str(row.get("deptId") or row.get("id") or "")
        parent = str(row.get("parentDeptId") or row.get("parent_id") or row.get("parentId") or "")
        if uid and parent and uid != parent:
            children.setdefault(parent, set()).add(uid)

    def descendants(uid):
        found, pending = set(), list(children.get(uid, ()))
        while pending:
            child = pending.pop()
            if child == uid or child in found:
                continue
            found.add(child)
            pending.extend(children.get(child, ()))
        return found
    return {str(row.get("deptId") or row.get("id")): descendants(str(row.get("deptId") or row.get("id"))) for row in departments}


def canonical_scopes(raw, departments, employees):
    if not isinstance(raw, dict) or set(raw) != set(SCOPE_KEYS):
        raise ScopeError("请设置部门、指定人员和剔除人员")
    directory = {str(row.get("userId") or row.get("id") or ""): row for row in employees}
    department_directory = {str(row.get("deptId") or row.get("id") or ""): row for row in departments}
    result = {}
    for key in SCOPE_KEYS:
        items = raw[key]
        if not isinstance(items, list) or len(items) > 100:
            raise ScopeError("每类配置来源最多选择 100 项")
        seen, normalized = set(), []
        for item in items:
            allowed = {"id", "name", "includeSubDepartments"} if key == "departments" else {"id", "name"}
            if not isinstance(item, dict) or set(item) - allowed or not isinstance(item.get("id"), str) or not item["id"].strip() or item["id"] in seen:
                raise ScopeError("配置来源必须为不重复的有效部门或员工")
            uid = item["id"]
            source = (department_directory if key == "departments" else directory).get(uid)
            if source is None:
                raise ScopeError("配置来源包含已失效的部门或人员，请重新选择", 409)
            seen.add(uid)
            row = {"id": uid, "name": str(source.get("name") or source.get("userName") or uid)}
            if key == "departments":
                if "includeSubDepartments" in item and type(item["includeSubDepartments"]) is not bool:
                    raise ScopeError("包含子部门必须为明确的勾选状态")
                row["includeSubDepartments"] = item.get("includeSubDepartments", False)
            normalized.append(row)
        result[key] = normalized
    descendants = department_descendants(departments)
    inherited = set().union(*(descendants.get(row["id"], set()) for row in result["departments"] if row["includeSubDepartments"]))
    result["departments"] = [row for row in result["departments"] if row["id"] not in inherited]
    return result


def resolve_members(request, scopes):
    cache = getattr(request, "_price_workflow_members", None)
    if cache is None:
        cache = request._price_workflow_members = {}
    key = json.dumps(scopes, sort_keys=True)
    if key not in cache:
        cache[key] = _resolve_members(request, scopes)
    return deepcopy(cache[key])


def _resolve_members(request, scopes):
    explicit = {row["id"]: row for row in scopes.get("employees", [])}
    excluded = {row["id"] for row in scopes.get("excludedEmployees", [])}
    # Explicit people retain the existing ID/name contract. Department sources
    # always resolve against a coherent live Auth snapshot, never saved members.
    if scopes.get("departments"):
        departments, employees, _ = organization_snapshot(request)
    else:
        departments, employees = [], [{"userId": uid, "name": row.get("name") or uid} for uid, row in explicit.items()]
    descendants = department_descendants(departments)
    selected = [(row, {row["id"]} | (descendants.get(row["id"], set()) if row.get("includeSubDepartments") else set())) for row in scopes.get("departments", [])]
    result = {}
    for employee in employees:
        uid = str(employee.get("userId") or employee.get("id") or "")
        if not uid or uid in excluded:
            continue
        employee_departments = employee.get("departments") or []
        department_ids = {str(value) for value in employee.get("departmentIds") or []}
        department_ids.update(str(row.get("deptId") or row.get("id") or "") for row in employee_departments if isinstance(row, dict))
        matches = [row for row, ids in selected if department_ids.intersection(ids)]
        if uid not in explicit and not matches:
            continue
        sources = (["指定人员"] if uid in explicit else []) + [str(row.get("name") or row["id"]) + ("（含子部门）" if row.get("includeSubDepartments") else "") for row in matches]
        result[uid] = {"id": uid, "name": str(employee.get("name") or employee.get("userName") or uid),
                       "departments": [str(row.get("name") or row.get("deptId") or row.get("id") or "") for row in employee_departments if isinstance(row, dict)], "sources": sources}
    return list(result.values())


def scope_summary(scopes):
    labels = {"departments": "部门", "employees": "指定人员", "excludedEmployees": "剔除人员"}
    return "；".join(f"{labels[key]}：" + "、".join(str(row.get("name") or row["id"]) + ("（含子部门）" if row.get("includeSubDepartments") else "") for row in scopes[key]) for key in SCOPE_KEYS if scopes.get(key)) or "未设置"
