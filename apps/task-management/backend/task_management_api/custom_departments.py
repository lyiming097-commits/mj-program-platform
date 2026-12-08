"""Task-owned departments. Auth supplies people and optional membership sources."""
from collections import defaultdict

from django.db import transaction
from django.db.models import F
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .models import (TaskDepartment, TaskDepartmentDirectoryState, TaskDepartmentMember,
                     TaskDepartmentUsageAudit, TaskDepartmentUsageScope, TaskItem, TaskWorkspace)
from .org_client import AuthOrgClientError, get_auth_organization_revision, get_auth_organization_snapshot

KEY = "custom-departments"


def active(row):
    return row.get("status") in ("active", "在职") and row.get("accountStatus") in ("enabled", "启用")


def resolve(groups, departments, employees):
    """Nearest matching source wins on each Auth branch. Equal sources can be shared."""
    parents = {str(d["deptId"]): str(d.get("parentDeptId") or "") for d in departments}
    sources = defaultdict(list)
    for group in groups:
        if not group.get("enabled", True):
            continue
        for source in group["sources"]:
            sources[source["departmentId"]].append((group["id"], source["includeDescendants"]))
    owners = {}
    for key in parents:
        current, visited = key, set()
        while current in parents and current not in visited:
            visited.add(current)
            hits = [gid for gid, recursive in sources[current] if recursive or current == key]
            if hits:
                owners[key] = hits
                break
            current = parents[current]
    membership = {g["id"]: set(g["memberIds"]) for g in groups}
    people = {str(p["userId"]): p for p in employees if active(p)}
    for uid, person in people.items():
        for d in person.get("departments", []):
            for gid in owners.get(str(d.get("deptId") or d.get("id")), []):
                membership[gid].add(uid)
    for g in groups:
        ids = membership[g["id"]]
        if not g.get("enabled", True):
            ids.clear()
            continue
        ids.difference_update(g["excludedIds"])
        if g["managerUserId"]:
            ids.add(g["managerUserId"])
        ids.intersection_update(people)
    return membership


def project(groups, departments, employees):
    members = resolve(groups, departments, employees)
    by_user = defaultdict(list)
    source_rows = {str(row["deptId"]): row for row in departments}
    rows = []
    for g in groups:
        if not g.get("enabled", True):
            continue
        manager = g["managerUserId"] if g["managerUserId"] in members[g["id"]] else ""
        original = next((source_rows.get(s["departmentId"], {}) for s in g["sources"]
                         if source_rows.get(s["departmentId"], {}).get("name") == g["name"]), {})
        row = {"deptId": g["id"], "name": g["name"], "parentDeptId": None,
               "managerUserId": manager, "managerUserIds": [manager] if manager else [],
               "pinyin": original.get("pinyin", ""), "pinyinInitials": original.get("pinyinInitials", "")}
        rows.append(row)
        for uid in members[g["id"]]:
            by_user[uid].append(row)
    return rows, [{**p, "departments": by_user[str(p["userId"])],
                   "taskDepartments": by_user[str(p["userId"])]} for p in employees if active(p)]


def materialize(groups, departments, employees):
    members = resolve(groups, departments, employees)
    people = {str(p["userId"]): str(p["name"]) for p in employees if active(p)}
    for index, group in enumerate(groups):
        key = group["id"]
        manager = group["managerUserId"] if group["managerUserId"] in members[key] else ""
        TaskDepartment.objects.filter(pk=key, directory_source="custom").update(
            name=group["name"], sort_order=index, manager_user_id=manager, manager_name=people.get(manager, ""),
            is_active=group.get("enabled", True), is_selectable=group.get("enabled", True))
        TaskItem.objects.filter(assignee_department_id=key, is_deleted=False).exclude(
            assignee_department_name=group["name"]).update(assignee_department_name=group["name"])
        old = {row.user_id: row for row in TaskDepartmentMember.objects.filter(department_id=key)}
        wanted = members[key]
        TaskDepartmentMember.objects.filter(department_id=key, user_id__in=old.keys()-wanted).delete()
        additions = []
        for uid in wanted:
            role = "主管" if uid == manager else "成员"
            if uid not in old:
                additions.append(TaskDepartmentMember(department_id=key, user_id=uid, user_name=people[uid], role=role))
            elif (old[uid].user_name, old[uid].role) != (people[uid], role):
                TaskDepartmentMember.objects.filter(pk=old[uid].pk).update(user_name=people[uid], role=role)
        TaskDepartmentMember.objects.bulk_create(additions)


def fresh_directory(state, raw, *, sync):
    departments, employees, revision = raw
    if sync:
        stamp = TaskDepartmentDirectoryState.objects.filter(pk=1).values_list("org_revision", flat=True).first()
        if stamp != revision:
            with transaction.atomic():
                workspace = TaskWorkspace.objects.select_for_update().get(key="default")
                state = TaskDepartmentUsageScope.objects.get(key=KEY)
                current, _ = TaskDepartmentDirectoryState.objects.select_for_update().get_or_create(pk=1)
                if current.org_revision > revision:
                    raise AuthOrgClientError("组织目录已更新，请刷新", 409)
                if current.org_revision != revision:
                    materialize(state.rules, departments, employees)
                    current.org_revision = revision
                    current.save(update_fields=["org_revision", "updated_at"])
                    TaskWorkspace.objects.filter(pk=workspace.pk).update(revision=F("revision")+1)
    return (*project(state.rules, departments, employees), revision)


def initial_groups(departments, previous):
    from .department_usage import rules_for
    enabled = {r["departmentId"]: r for r in rules_for(previous, departments)}
    rows = TaskDepartment.objects.filter(directory_source="dingtalk", is_selectable=True, auth_department_id__in=enabled)
    result = [{"id": str(d.pk), "name": d.name, "enabled": True, "managerUserId": "",
               "memberIds": [], "excludedIds": [], "sources": [enabled[str(d.auth_department_id)]]} for d in rows]
    if len(result) != len(enabled):
        raise ValueError("已启用应用部门与本地目录不一致，请先同步组织")
    return result


def validate(items, before, departments, employees, deleted_ids):
    if not isinstance(items, list) or len(items) > 1000:
        raise ValueError("应用部门列表无效")
    old = {g["id"]: g for g in before}
    if not isinstance(deleted_ids, list) or any(not isinstance(key, str) for key in deleted_ids):
        raise ValueError("删除应用部门列表无效")
    if deleted_ids:
        raise ValueError("应用部门不能删除，请改为停用")
    available = {str(p["userId"]) for p in employees if active(p)}
    org_ids = {str(d["deptId"]) for d in departments}
    keys, names, groups = set(), set(), []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("应用部门格式无效")
        key, name = item.get("id"), item.get("name")
        if not isinstance(key, str) or key in keys or not (key in old or key.startswith("new-")):
            raise ValueError("应用部门编号无效")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 255 or name.strip() in names:
            raise ValueError("应用部门名称不能为空、重复或超过255字")
        names.add(name.strip())
        keys.add(key)
        prior = old.get(key, {})
        group = {"id": key, "name": name.strip()}
        group["enabled"] = item.get("enabled", prior.get("enabled", True))
        if type(group["enabled"]) is not bool:
            raise ValueError("应用部门启用状态无效")
        group["legacyIds"] = prior.get("legacyIds", [])
        manager = item.get("managerUserId", "")
        if not isinstance(manager, str) or manager and manager not in available and manager != prior.get("managerUserId"):
            raise ValueError("主管不在当前人员目录中")
        group["managerUserId"] = manager
        for field in ("memberIds", "excludedIds"):
            ids = item.get(field, [])
            if not isinstance(ids, list) or any(not isinstance(i, str) for i in ids) or set(ids)-available-set(prior.get(field, [])):
                raise ValueError("成员不在当前人员目录中")
            group[field] = sorted(set(ids))
        if manager and manager in group["excludedIds"]:
            raise ValueError("不能排除本应用部门主管")
        sources = item.get("sources", [])
        known = org_ids | {s["departmentId"] for s in prior.get("sources", [])}
        if not isinstance(sources, list) or any(not isinstance(s, dict) or not isinstance(s.get("departmentId"),str)
                or s["departmentId"] not in known or type(s.get("includeDescendants")) is not bool for s in sources):
            raise ValueError("系统部门来源无效")
        if len({s["departmentId"] for s in sources}) != len(sources):
            raise ValueError("系统部门来源重复")
        group["sources"] = [{"departmentId": s["departmentId"], "includeDescendants": s["includeDescendants"]} for s in sources]
        groups.append(group)
    if old.keys() - keys:
        raise ValueError("应用部门不能删除，请改为停用")
    return groups


@csrf_exempt
@require_http_methods(["GET", "POST"])
def settings_view(request):
    from .views import _body, _ensure_app_admin, _error, _org_error
    denied = _ensure_app_admin(request)
    if denied is not None:
        return denied
    try:
        ds, people, org_revision = getattr(request, "task_org_snapshot", None) or get_auth_organization_snapshot()
        state = TaskDepartmentUsageScope.objects.filter(key=KEY).first()
        if request.method == "GET":
            previous = TaskDepartmentUsageScope.objects.filter(key="default").first()
            groups = state.rules if state else initial_groups(ds, previous)
            return JsonResponse({"items": groups, "directory": ds, "employees": people, "writable": bool(state),
                                 "departmentLifecycleVersion": 1,
                                 "revision": str(state.revision if state else 0), "orgRevision": str(org_revision)})
        body = _body(request)
        if not isinstance(body, dict):
            raise ValueError("请求格式无效")
        with transaction.atomic():
            workspace = TaskWorkspace.objects.select_for_update().get(key="default")
            state = TaskDepartmentUsageScope.objects.select_for_update().filter(key=KEY).first()
            if not state:
                return _error("应用部门迁移完成后可以保存", status=409, code="MIGRATION_PENDING")
            if str(body.get("revision")) != str(state.revision) or str(body.get("orgRevision")) != str(org_revision) or get_auth_organization_revision() != org_revision:
                return _error("应用部门设置或组织目录已更新，请刷新后核对", status=409, code="REVISION_CONFLICT")
            deleted_ids = body.get("deletedDepartmentIds", [])
            groups = validate(body.get("items"), state.rules, ds, people, deleted_ids)
            occupied_names = TaskDepartment.objects.filter(parent__isnull=True, is_selectable=True, is_active=True,
                name__in=[row["name"] for row in groups]).exclude(directory_source="custom")
            if occupied_names.exists():
                raise ValueError("应用部门名称已被现有组织占用，请更换名称")
            # Temporarily free names so exchanging two names succeeds atomically.
            for row in groups:
                if row["id"].startswith("new-"):
                    continue
                TaskDepartment.objects.filter(pk=row["id"], directory_source="custom").update(is_selectable=False)
            for row in groups:
                if row["id"].startswith("new-"):
                    row["id"] = str(TaskDepartment.objects.create(name=row["name"], directory_source="custom", is_selectable=False).pk)
            materialize(groups, ds, people)
            TaskDepartmentUsageAudit.objects.create(before_rules=state.rules, after_rules=groups,
                revision=state.revision+1, org_revision=org_revision, user_id=request.auth_user_id, actor_user_id=request.auth_actor_user_id)
            state.rules, state.revision, state.updated_by = groups, state.revision+1, request.auth_actor_user_id
            state.save()
            TaskWorkspace.objects.filter(pk=workspace.pk).update(revision=F("revision")+1)
        return JsonResponse({"ok": True, "items": groups, "revision": str(state.revision), "orgRevision": str(org_revision)})
    except ValueError as exc:
        return _error(str(exc), status=400, code="INVALID_CUSTOM_DEPARTMENT")
    except AuthOrgClientError as exc:
        return _org_error(exc)
