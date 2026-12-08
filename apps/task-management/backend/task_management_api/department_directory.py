from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from django.db import transaction
from django.utils import timezone

from .models import TaskDepartment, TaskDepartmentDirectoryState, TaskDepartmentMember, TaskDepartmentTreePermission, TaskWorkspace, TaskDepartmentUsageScope
from .org_client import AuthOrgClientError


DIRECTORY_STATE_ID = 1


@dataclass(frozen=True)
class DepartmentDirectorySyncResult:
    changed: bool
    org_revision: int


class StaleDepartmentDirectorySnapshot(AuthOrgClientError):
    """The fetched Auth snapshot predates the locally committed directory."""


def _upstream_error(message: str) -> AuthOrgClientError:
    return AuthOrgClientError(message, 503)


def _department_id(value, *, field: str) -> int:
    if isinstance(value, bool):
        raise _upstream_error(f"Auth 组织架构的{field}无效")
    try:
        normalized = int(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise _upstream_error(f"Auth 组织架构的{field}无效") from exc
    if normalized < 1:
        raise _upstream_error(f"Auth 组织架构的{field}无效")
    return normalized


def _identity(value, *, field: str, required: bool = False) -> str:
    normalized = str(value or "").strip()
    if required and not normalized:
        raise _upstream_error(f"Auth 组织架构的{field}不能为空")
    if len(normalized) > 64:
        raise _upstream_error(f"Auth 组织架构的{field}过长")
    return normalized


def _normalize_departments(items: object) -> list[dict]:
    if not isinstance(items, list):
        raise _upstream_error("Auth 组织架构部门格式错误")
    rows: list[dict] = []
    seen: set[int] = set()
    for index, raw in enumerate(items):
        if not isinstance(raw, dict):
            raise _upstream_error("Auth 组织架构部门格式错误")
        department_id = _department_id(raw.get("deptId", raw.get("id")), field="部门ID")
        if department_id in seen:
            raise _upstream_error("Auth 组织架构存在重复部门ID")
        seen.add(department_id)
        name = str(raw.get("name") or "").strip()
        if not name or len(name) > 255:
            raise _upstream_error("Auth 组织架构部门名称无效")
        raw_parent_id = raw.get("parentDeptId", raw.get("parentId"))
        parent_id = None if raw_parent_id in (None, "") else _department_id(raw_parent_id, field="上级部门ID")
        raw_manager_ids = raw.get("managerUserIds") if isinstance(raw.get("managerUserIds"), list) else []
        manager_user_ids = list(dict.fromkeys(
            _identity(value, field="主管用户ID", required=True)
            for value in raw_manager_ids
        ))
        manager_user_id = _identity(raw.get("managerUserId"), field="主管用户ID")
        if not manager_user_id and manager_user_ids:
            manager_user_id = manager_user_ids[0]
        elif manager_user_id:
            manager_user_ids = [manager_user_id, *(
                value for value in manager_user_ids if value != manager_user_id
            )]
        rows.append({
            "id": department_id,
            "name": name,
            "parentId": parent_id,
            "managerUserId": manager_user_id,
            "managerUserIds": manager_user_ids,
            "sortOrder": index,
        })
    known_ids = {row["id"] for row in rows}
    for row in rows:
        if row["parentId"] is not None and row["parentId"] not in known_ids:
            raise _upstream_error("Auth 启用部门缺少必要的上级路径")
    return rows


def _employee_profiles(items: Iterable[dict]) -> tuple[dict[str, str], dict[int, set[str]]]:
    names: dict[str, str] = {}
    members_by_department: dict[int, set[str]] = {}
    for raw in items:
        if not isinstance(raw, dict):
            continue
        user_id = _identity(raw.get("userId", raw.get("id")), field="成员用户ID")
        if not user_id:
            continue
        names[user_id] = str(raw.get("name") or raw.get("rawName") or user_id).strip()[:255] or user_id
        raw_departments = raw.get("departments") if isinstance(raw.get("departments"), list) else []
        for raw_department in raw_departments:
            raw_id = raw_department.get("deptId", raw_department.get("id")) if isinstance(raw_department, dict) else raw_department
            try:
                department_id = _department_id(raw_id, field="成员部门ID")
            except AuthOrgClientError:
                continue
            members_by_department.setdefault(department_id, set()).add(user_id)
    return names, members_by_department


def _incoming_paths(rows: list[dict]) -> dict[int, tuple[str, ...]]:
    by_id = {row["id"]: row for row in rows}
    cache: dict[int, tuple[str, ...]] = {}

    def resolve(department_id: int, visiting: set[int] | None = None) -> tuple[str, ...]:
        if department_id in cache:
            return cache[department_id]
        visiting = set(visiting or ())
        if department_id in visiting:
            raise _upstream_error("Auth 组织架构部门层级存在循环")
        visiting.add(department_id)
        row = by_id[department_id]
        parent_path = resolve(row["parentId"], visiting) if row["parentId"] is not None else ()
        cache[department_id] = (*parent_path, row["name"])
        return cache[department_id]

    for department_id in by_id:
        resolve(department_id)
    return cache


def _local_paths(rows: list[TaskDepartment]) -> dict[tuple[str, ...], list[TaskDepartment]]:
    by_id = {int(row.pk): row for row in rows}
    result: dict[tuple[str, ...], list[TaskDepartment]] = {}
    for row in rows:
        names: list[str] = []
        current = row
        visited: set[int] = set()
        while current is not None and int(current.pk) not in visited:
            visited.add(int(current.pk))
            names.append(current.name)
            current = by_id.get(int(current.parent_id)) if current.parent_id else None
        if current is None:
            result.setdefault(tuple(reversed(names)), []).append(row)
    return result


def _replace_members(
    department: TaskDepartment,
    *,
    member_user_ids: set[str],
    employee_names: dict[str, str],
    manager_user_ids: Iterable[str],
    current: dict[str, tuple[str, str]] | None = None,
) -> bool:
    effective_manager_ids = {
        user_id for user_id in manager_user_ids if user_id in employee_names
    }
    effective_ids = {user_id for user_id in member_user_ids if user_id in employee_names}
    effective_ids.update(effective_manager_ids)
    desired = {
        user_id: (employee_names[user_id], "主管" if user_id in effective_manager_ids else "成员")
        for user_id in effective_ids
    }
    if current is None:
        current = {
            row.user_id: (row.user_name, row.role)
            for row in TaskDepartmentMember.objects.filter(department=department)
        }
    if current == desired:
        return False
    _reset_departed_member_permissions(department, set(current) ^ set(desired))
    TaskDepartmentMember.objects.filter(department=department).delete()
    TaskDepartmentMember.objects.bulk_create([
        TaskDepartmentMember(department=department, user_id=user_id, user_name=name, role=role)
        for user_id, (name, role) in sorted(desired.items())
    ])
    return True


def _reset_departed_member_permissions(department, user_ids):
    """Reset only this department's member revocations at membership boundaries."""
    if user_ids:
        TaskDepartmentTreePermission.objects.filter(
            department=department, target_id__in=user_ids,
            scope_type__in=["excludedMember", "excludedEmployee"],
        ).delete()


@transaction.atomic
def sync_auth_departments(
    departments: object,
    *,
    org_revision: int,
    employees: Iterable[dict],
) -> DepartmentDirectorySyncResult:
    if TaskDepartmentUsageScope.objects.filter(key="custom-departments").exists():
        # Raw Auth rows must never overwrite task-owned department identities.
        return DepartmentDirectorySyncResult(changed=False, org_revision=int(org_revision))
    try:
        normalized_revision = int(org_revision or 0)
    except (TypeError, ValueError, OverflowError) as exc:
        raise _upstream_error("Auth 组织架构版本无效") from exc
    if normalized_revision < 0:
        raise _upstream_error("Auth 组织架构版本无效")

    rows = _normalize_departments(departments)
    paths = _incoming_paths(rows)
    employee_names, members_by_department = _employee_profiles(employees)
    state, _created = TaskDepartmentDirectoryState.objects.select_for_update().get_or_create(state_id=DIRECTORY_STATE_ID)
    if int(state.org_revision or 0) > normalized_revision:
        raise StaleDepartmentDirectorySnapshot("Auth 组织架构快照早于任务系统当前目录")

    workspace, _created = TaskWorkspace.objects.select_for_update().get_or_create(key="default")
    local_rows = list(TaskDepartment.objects.select_for_update().all())
    current_members_by_department: dict[int, dict[str, tuple[str, str]]] = {}
    for member in TaskDepartmentMember.objects.filter(
        department_id__in=[row.pk for row in local_rows],
    ):
        current_members_by_department.setdefault(int(member.department_id), {})[
            member.user_id
        ] = (member.user_name, member.role)
    by_auth_id = {int(row.auth_department_id): row for row in local_rows if row.auth_department_id is not None}
    legacy_by_path = _local_paths([row for row in local_rows if row.auth_department_id is None])
    mapped: dict[int, TaskDepartment] = {}
    changed = False

    remaining = {row["id"]: row for row in rows}
    while remaining:
        progressed = False
        for department_id, row in list(remaining.items()):
            if row["parentId"] is not None and row["parentId"] not in mapped:
                continue
            parent = mapped.get(row["parentId"])
            department = by_auth_id.get(department_id)
            if department is None:
                candidates = legacy_by_path.get(paths[department_id], [])
                department = next((candidate for candidate in candidates if candidate.auth_department_id is None), None)
            if department is None:
                department = TaskDepartment.objects.create(
                    name=row["name"],
                    auth_department_id=department_id,
                    directory_source=TaskDepartment.DIRECTORY_DINGTALK,
                    is_selectable=True,
                    parent=parent,
                    manager_user_id=row["managerUserId"],
                    manager_name=employee_names.get(row["managerUserId"], ""),
                    sort_order=row["sortOrder"],
                    is_active=True,
                    created_by="auth-directory",
                    updated_by="auth-directory",
                )
                changed = True
            else:
                desired = {
                    "name": row["name"],
                    "auth_department_id": department_id,
                    "directory_source": TaskDepartment.DIRECTORY_DINGTALK,
                    "is_selectable": True,
                    "parent_id": parent.pk if parent else None,
                    "manager_user_id": row["managerUserId"],
                    "manager_name": employee_names.get(row["managerUserId"], ""),
                    "sort_order": row["sortOrder"],
                    "is_active": True,
                    "updated_by": "auth-directory",
                }
                update_fields = []
                for field, value in desired.items():
                    if getattr(department, field) != value:
                        setattr(department, field, value)
                        update_fields.append(field)
                if update_fields:
                    department.save(update_fields=[*update_fields, "updated_at"])
                    changed = True
            if _replace_members(
                department,
                member_user_ids=members_by_department.get(department_id, set()),
                employee_names=employee_names,
                manager_user_ids=row["managerUserIds"],
                current=current_members_by_department.get(int(department.pk), {}),
            ):
                changed = True
            mapped[department_id] = department
            remaining.pop(department_id)
            progressed = True
        if not progressed:
            raise _upstream_error("Auth 组织架构部门层级无效")

    current_ids = set(mapped)
    for department in TaskDepartment.objects.filter(directory_source=TaskDepartment.DIRECTORY_DINGTALK).exclude(auth_department_id__in=current_ids):
        if department.is_active or department.is_selectable:
            department.is_active = False
            department.is_selectable = False
            department.updated_by = "auth-directory"
            department.save(update_fields=["is_active", "is_selectable", "updated_by", "updated_at"])
            changed = True
        if current_members_by_department.get(int(department.pk)):
            _reset_departed_member_permissions(department, current_members_by_department[int(department.pk)])
            TaskDepartmentMember.objects.filter(department=department).delete()
            changed = True

    state.org_revision = normalized_revision
    state.synced_at = timezone.now()
    state.save(update_fields=["org_revision", "synced_at", "updated_at"])
    if changed:
        workspace.revision = max(1, int(workspace.revision or 1)) + 1
        workspace.updated_by = "auth-directory"
        workspace.save(update_fields=["revision", "updated_by", "updated_at"])
    return DepartmentDirectorySyncResult(changed=changed, org_revision=normalized_revision)
