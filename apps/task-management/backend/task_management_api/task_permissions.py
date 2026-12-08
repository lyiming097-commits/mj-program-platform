"""Authorization and normalization helpers for the task-management domain.

The task app deliberately stores only Auth identifiers and display-name snapshots.
Auth remains the source of truth for employee status and the system-department
directory; task tables keep stable local references for domain foreign keys.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date
from typing import Iterable

from django.db import transaction

from .models import (
    TaskCategory,
    TaskCategoryPermission,
    TaskCompanyTreePermission,
    TaskDepartment,
    TaskDepartmentMember,
    TaskDepartmentTreePermission,
    TaskItem,
    TaskRecipient,
    TaskTag,
    TaskTagPermission,
    TaskTreeNode,
    TaskUserView,
    TaskUserViewPermission,
    TaskWorkspace,
)
from .org_client import AuthOrgClientError
from .permissions import (
    APP_PERMISSION_ADMIN,
    get_request_app_permission,
)


WORKSPACE_KEY = "default"
MAX_TAG_DEPTH = 128
MAX_CATEGORY_DEPTH = 128
# Keep API fan-out and recursive tree operations bounded.  These limits are
# intentionally domain-level limits rather than database assumptions: a bad
# client payload must fail before it can create an unbounded transaction.
MAX_TASK_DEPTH = 128
MAX_RECIPIENTS = 128
MAX_ASSIGNEES = 128
MAX_ID_LENGTH = 64
TREE_SCOPES = {
    TaskItem.ORIGIN_COMPANY,
    TaskItem.ORIGIN_DEPARTMENT,
    TaskItem.ORIGIN_PERSON,
}


class TaskDomainError(Exception):
    """An expected domain validation/authorization failure."""

    def __init__(self, message: str, *, code: str = "INVALID_REQUEST", status: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status


def text(value, *, maximum: int | None = None) -> str:
    value = str(value or "").strip()
    return value[:maximum] if maximum is not None else value


def identity(value) -> str:
    """Normalize an Auth/local identifier without silently truncating it.

    Identifiers are persisted in 64-character columns.  Truncating an
    attacker-controlled value could make it collide with a real user, so an
    overlong identifier is treated as invalid and returns an empty value.
    Callers use the empty result to fail closed (or raise a validation error).
    """
    normalized = str(value or "").strip()
    if len(normalized) > MAX_ID_LENGTH:
        return ""
    return normalized


def tree_namespace(
    scope,
    department_id=None,
    user_id="",
    view_id=None,
    *,
    strict: bool = False,
) -> tuple[str, int | None, str, int | None] | None:
    """Return a canonical structural namespace, independent of task sender."""
    normalized_scope = text(scope).lower()
    normalized_user_id = identity(user_id)
    try:
        normalized_department_id = (
            int(department_id) if department_id not in (None, "") else None
        )
    except (TypeError, ValueError):
        normalized_department_id = None
    try:
        normalized_view_id = int(view_id) if view_id not in (None, "") else None
    except (TypeError, ValueError):
        normalized_view_id = None

    result = None
    if (
        normalized_scope == TaskItem.ORIGIN_COMPANY
        and normalized_department_id is None
        and not normalized_user_id
        and normalized_view_id is None
    ):
        result = (TaskItem.ORIGIN_COMPANY, None, "", None)
    elif (
        normalized_scope == TaskItem.ORIGIN_DEPARTMENT
        and normalized_department_id is not None
        and not normalized_user_id
        and normalized_view_id is None
    ):
        result = (TaskItem.ORIGIN_DEPARTMENT, normalized_department_id, "", None)
    elif (
        normalized_scope == TaskItem.ORIGIN_PERSON
        and normalized_department_id is None
        and normalized_user_id
        and (normalized_view_id is None or normalized_view_id > 0)
    ):
        result = (TaskItem.ORIGIN_PERSON, None, normalized_user_id, normalized_view_id)

    if result is None and strict:
        raise TaskDomainError(
            "任务树归属必须是公司、有效部门或当前个人",
            code="INVALID_TREE_SCOPE",
        )
    return result


def task_tree_namespace(task: TaskItem | None) -> tuple[str, int | None, str] | None:
    if task is None:
        return None
    return tree_namespace(
        getattr(task, "tree_scope", ""),
        getattr(task, "tree_department_id", None),
        getattr(task, "tree_user_id", ""),
    )


def task_node_tree_namespace(
    node: TaskTreeNode | None,
) -> tuple[str, int | None, str] | None:
    if node is None:
        return None
    return tree_namespace(
        getattr(node, "tree_scope", ""),
        getattr(node, "tree_department_id", None),
        getattr(node, "tree_user_id", ""),
        getattr(node, "tree_view_id", None),
    )


def category_tree_namespace(
    category: TaskCategory | None,
) -> tuple[str, int | None, str] | None:
    if category is None:
        return None
    return tree_namespace(
        getattr(category, "tree_scope", ""),
        getattr(category, "tree_department_id", None),
        getattr(category, "tree_user_id", ""),
        getattr(category, "tree_view_id", None),
    )


def task_category_tree_matches(task: TaskItem, category: TaskCategory | None) -> bool:
    return bool(
        category is not None
        and task_tree_namespace(task) is not None
        and task_tree_namespace(task) == category_tree_namespace(category)
    )


def projection_root_id(scope: str) -> str:
    return {
        TaskItem.ORIGIN_COMPANY: "scope-root:company",
        TaskItem.ORIGIN_DEPARTMENT: "scope-root:department",
        TaskItem.ORIGIN_PERSON: "scope-root:personal",
    }.get(text(scope).lower(), "")


def request_user_id(request) -> str:
    return identity(getattr(request, "auth_user_id", ""))


def request_user_name(request) -> str:
    return text(
        getattr(request, "auth_user_name", "")
        or getattr(request, "auth_user_id", "")
        or "当前用户",
        maximum=255,
    )


def request_actor_id(request) -> str:
    return identity(
        getattr(request, "auth_actor_user_id", "")
        or getattr(request, "auth_user_id", ""),
    )


def request_actor_name(request) -> str:
    return text(
        getattr(request, "auth_actor_name", "")
        or getattr(request, "auth_user_name", "")
        or getattr(request, "auth_user_id", "")
        or "当前用户",
        maximum=255,
    )


def get_or_create_workspace(request=None) -> TaskWorkspace:
    # The workspace owner is the company's responsible person and the
    # non-removable root-tag owner. Only a trusted, non-proxy platform
    # administrator may establish that identity; an app-level administrator
    # can be delegated to someone else and must never claim company ownership
    # merely by being the first person to open the app.
    bootstrap_allowed = bool(
        request is not None
        and request_user_id(request)
        and getattr(request, "auth_can_use_system_admin", False) is True
    )
    workspace = TaskWorkspace.objects.filter(key=WORKSPACE_KEY).first()
    if workspace is not None and (workspace.owner_user_id or not bootstrap_allowed):
        return workspace
    with transaction.atomic():
        workspace, created = TaskWorkspace.objects.select_for_update().get_or_create(
            key=WORKSPACE_KEY,
            defaults={
                "name": "公司任务空间",
                "owner_user_id": "",
                "owner_name": "",
                "created_by": request_actor_id(request) if request is not None else "",
                "updated_by": request_actor_id(request) if request is not None else "",
            },
        )
        if (
            request is not None
            and not workspace.owner_user_id
            and request_user_id(request)
            and bootstrap_allowed
        ):
            workspace.owner_user_id = request_user_id(request)
            workspace.owner_name = request_user_name(request)
            workspace.updated_by = request_actor_id(request)
            workspace.save(update_fields=["owner_user_id", "owner_name", "updated_by", "updated_at"])

    return workspace


def _assigned_app_admin(request) -> bool:
    try:
        return get_request_app_permission(request) == APP_PERMISSION_ADMIN
    except AuthOrgClientError:
        return False


def is_company_admin(request, workspace: TaskWorkspace | None = None) -> bool:
    cached = getattr(request, "_task_company_admin", None)
    if cached is not None:
        return bool(cached)
    if getattr(request, "auth_can_use_system_admin", False) is True:
        setattr(request, "_task_company_admin", True)
        return True
    result = _assigned_app_admin(request)
    setattr(request, "_task_company_admin", result)
    return result


def _active_department_ids() -> set[int]:
    return set(selectable_task_departments().values_list("id", flat=True))


def user_department_ids(user_id: str, *, include_managers: bool = True) -> set[int]:
    normalized = identity(user_id)
    if not normalized:
        return set()
    ids = set(
        TaskDepartmentMember.objects.filter(
            user_id=normalized,
            department__in=selectable_task_departments(),
        ).values_list("department_id", flat=True)
    )
    # DingTalk-directory managers are materialized as members while active.
    # ``include_managers`` remains in the public signature for compatibility,
    # but legacy manager snapshots are display-only and never grant access.
    return {int(value) for value in ids}


def selectable_task_departments(queryset=None):
    """Departments that may be chosen for new task-domain references."""

    queryset = queryset if queryset is not None else TaskDepartment.objects.all()
    from .models import TaskDepartmentUsageScope
    from django.db.models import Exists, Q
    custom = Exists(TaskDepartmentUsageScope.objects.filter(key="custom-departments"))
    return queryset.filter(
        (Q(directory_source="custom") & custom) | (Q(directory_source="dingtalk") & ~custom),
        is_active=True,
        is_selectable=True,
    )


def is_selectable_task_department(department: TaskDepartment | None, *, request=None) -> bool:
    if not department or not department.is_active or not department.is_selectable:
        return False
    if request is not None:
        return department.pk in _active_department_directory(request)
    return selectable_task_departments().filter(pk=department.pk).exists()


def department_member_user_ids(
    department_id: int,
    *,
    include_manager: bool = True,
) -> set[str]:
    """Return active local task-department members for recipient projection."""
    try:
        normalized_department_id = int(department_id)
    except (TypeError, ValueError):
        return set()
    rows = TaskDepartmentMember.objects.filter(
        department_id=normalized_department_id,
        department__in=selectable_task_departments(),
    ).values_list("user_id", flat=True)
    result = {identity(value) for value in rows}
    result.discard("")
    # Active DingTalk managers are already in the effective member rows.
    # Legacy manager metadata is deliberately excluded from authorization.
    return result


def is_department_member(user_id: str, department_id: int, *, include_children: bool = False) -> bool:
    # Retain the old argument for callers, but application departments are peers.
    ids = user_department_ids(user_id)
    return int(department_id) in ids


def is_department_manager(user_id: str, department: TaskDepartment, *, request=None) -> bool:
    if not is_selectable_task_department(department, request=request):
        return False
    normalized_user_id = identity(user_id)
    if not normalized_user_id:
        return False
    if request is not None:
        directory = _active_department_directory(request)
        return normalized_user_id in directory.get(int(department.pk), {}).get("managerUserIds", ())
    return TaskDepartmentMember.objects.filter(
        department=department,
        user_id=normalized_user_id,
        role="主管",
    ).exists()


def can_send_from_department(request, department: TaskDepartment, workspace=None) -> bool:
    if not is_selectable_task_department(department, request=request):
        return False
    return department_tree_permission_level(request, department.pk, workspace) == "manage"


def department_tree_default_rules(request, department_id):
    """Only this application's own department supervisors and members apply."""
    directory = _active_department_directory(request)
    if department_id not in directory:
        return []
    fixed = {}
    for manager in directory[department_id]["managers"]:
        fixed[manager["userId"]] = {
            "scopeType": "employee", "targetId": manager["userId"],
            "targetName": manager["name"], "permissionLevel": "manage",
            "fixed": True, "sourceKind": "supervisor", "sources": [{
                "departmentId": str(department_id), "departmentName": directory[department_id]["name"],
                "kind": "supervisor",
            }],
        }
    result = list(fixed.values())
    for member in directory[department_id]["members"]:
        for level in ("manage", "view"):
            if level == "manage" and member["userId"] in fixed:
                continue
            result.append({"scopeType": "employee", "targetId": member["userId"],
                           "targetName": member["name"], "permissionLevel": level,
                           "sourceKind": "member", "sourceDepartmentName": directory[department_id]["name"]})
    return result


def department_tree_effective_rules(request, department_id, stored=None):
    if stored is None:
        stored = list(TaskDepartmentTreePermission.objects.filter(department_id=department_id).values(
            "scope_type", "target_id", "target_name", "permission_level",
        ))
    omitted = {(row["scope_type"], row["target_id"], row["permission_level"]) for row in stored}
    excluded = {row["target_id"] for row in stored if row["scope_type"] == "excludedEmployee"}
    rules = {}
    for row in department_tree_default_rules(request, department_id):
        scope, target, level = row["scopeType"], row["targetId"], row["permissionLevel"]
        suppression = "excludedDept" if scope == "department" else "excludedMember"
        if row.get("fixed") or ((suppression, target, level) not in omitted
                                and not (row.get("sourceKind") == "member" and target in excluded)):
            rules[scope, target, level] = row
    for row in stored:
        scope, target, level = row["scope_type"], row["target_id"], row["permission_level"]
        if scope not in {"department", "departmentSub", "employee", "excludedEmployee"}:
            continue
        existing = rules.get((scope, target, level))
        if not existing or not existing.get("fixed"):
            rules[scope, target, level] = {"scopeType": scope, "targetId": target,
                                         "targetName": row["target_name"], "permissionLevel": level,
                                         "sourceKind": "direct"}
    return sorted(rules.values(), key=lambda row: not row.get("fixed", False))


def department_tree_permission_levels(request, workspace=None, *, business_role=False) -> dict[int, str]:
    """Resolve root ACL once per request, using current enabled membership.

    A root grant controls structure and tasks created in this department tree.
    References originating elsewhere retain their own source authority.
    """
    cache_key = "_task_department_business_levels" if business_role else "_task_department_tree_levels"
    cached = getattr(request, cache_key, None)
    if cached is not None:
        return cached
    user_id = request_user_id(request)
    if not user_id:
        return {}
    directory = _active_department_directory(request)
    own_ids = _request_department_ids(request)
    admin = not business_role and is_company_admin(request, workspace)
    rules = [] if admin else list(TaskDepartmentTreePermission.objects.filter(
        department_id__in=directory,
    ).values("department_id", "scope_type", "target_id", "target_name", "permission_level"))
    by_root = defaultdict(list)
    for rule in rules:
        by_root[rule["department_id"]].append(rule)
    levels = {}
    own_keys = {str(value) for value in own_ids}
    for department_id in directory:
        if admin:
            levels[department_id] = "manage"
            continue
        effective = department_tree_effective_rules(request, department_id, by_root[department_id])
        excluded = any(row["scopeType"] == "excludedEmployee" and row["targetId"] == user_id for row in effective)
        for row in effective:
            scope, target_id, level = row["scopeType"], row["targetId"], row["permissionLevel"]
            # Direct people grants win; exclusions only block department sources.
            matches = (
                scope == "employee" and target_id == user_id
                or scope in {"department", "departmentSub"} and target_id in own_keys and not excluded
            )
            if matches and (level == "manage" or department_id not in levels):
                levels[department_id] = level
    setattr(request, cache_key, levels)
    return levels


def department_tree_permission_level(request, department_id, workspace=None) -> str:
    return department_tree_permission_levels(request, workspace).get(department_id, "")


def tag_chain(tag: TaskTag) -> list[TaskTag]:
    chain: list[TaskTag] = []
    current = tag
    seen: set[int] = set()
    for _ in range(MAX_TAG_DEPTH):
        if current is None or current.pk in seen:
            break
        # A deactivated ancestor is a broken branch, not an active source of
        # authority.  Current APIs reject deleting a tag with any child edge,
        # but this guard also fails closed for rows created by older versions
        # or imported data that still point an active child at an inactive
        # parent.  Do not let stale ACLs on that parent leak into the subtree.
        if not current.is_active:
            break
        seen.add(int(current.pk))
        chain.append(current)
        current = current.parent
    return chain


def validate_tag_parent(tag: TaskTag | None, parent: TaskTag | None) -> None:
    """Validate a proposed tag parent before saving a tree edge."""
    if parent is None:
        return
    if tag is not None and parent.pk == tag.pk:
        raise TaskDomainError("标签不能成为自己的上级", code="TAG_CYCLE")

    current = parent
    seen: set[int] = set()
    parent_chain_depth = 0
    while current is not None:
        current_id = int(current.pk)
        if current_id in seen:
            raise TaskDomainError("标签层级存在循环", code="TAG_CYCLE")
        if tag is not None and current_id == tag.pk:
            raise TaskDomainError("不能移动到自己的下级标签下", code="TAG_CYCLE")
        seen.add(current_id)
        parent_chain_depth += 1
        if parent_chain_depth > MAX_TAG_DEPTH:
            raise TaskDomainError(
                f"标签层级不能超过 {MAX_TAG_DEPTH} 层",
                code="TAG_DEPTH_EXCEEDED",
            )
        current = current.parent

    subtree_height = 1
    if tag is not None and tag.pk is not None:
        children: dict[int, set[int]] = defaultdict(set)
        for child_id, child_parent_id in TaskTag.objects.filter(is_active=True).values_list("id", "parent_id"):
            if child_parent_id is not None:
                children[int(child_parent_id)].add(int(child_id))
        stack: list[tuple[int, int]] = [(int(tag.pk), 1)]
        subtree_seen: set[int] = set()
        while stack:
            node_id, depth = stack.pop()
            if node_id in subtree_seen:
                raise TaskDomainError("标签层级存在循环", code="TAG_CYCLE")
            subtree_seen.add(node_id)
            subtree_height = max(subtree_height, depth)
            if depth > MAX_TAG_DEPTH:
                raise TaskDomainError(
                    f"标签层级不能超过 {MAX_TAG_DEPTH} 层",
                    code="TAG_DEPTH_EXCEEDED",
                )
            stack.extend((child_id, depth + 1) for child_id in children.get(node_id, ()))

    if parent_chain_depth + subtree_height > MAX_TAG_DEPTH:
        raise TaskDomainError(
            f"标签层级不能超过 {MAX_TAG_DEPTH} 层",
            code="TAG_DEPTH_EXCEEDED",
        )


def can_manage_tag(request, tag: TaskTag | None, workspace=None) -> bool:
    if tag is None or not tag.is_active:
        return False
    if is_company_admin(request, workspace):
        return True
    user_id = request_user_id(request)
    if not user_id:
        return False
    for node in tag_chain(tag):
        # A tag owner controls the whole subtree rooted at that tag, just like
        # an explicit ACL entry.  Checking every ancestor is important for
        # imported/legacy trees where child ``owner_user_id`` snapshots may
        # differ from the current company owner.
        if identity(node.owner_user_id) == user_id:
            return True
        for permission in node.permissions.all():
            target = text(permission.target_id)
            if permission.scope_type == TaskTagPermission.SCOPE_EMPLOYEE and target == user_id:
                return True
            if permission.scope_type == TaskTagPermission.SCOPE_DEPARTMENT:
                try:
                    if is_department_member(user_id, int(target)):
                        return True
                except (TypeError, ValueError):
                    continue
    return False


def can_manage_tag_acl(request, tag: TaskTag | None, workspace=None) -> bool:
    """Allow the app admin or the persisted company label owner to grant ACL."""
    if tag is None or not tag.is_active:
        return False
    if is_company_admin(request, workspace):
        return True
    workspace = workspace or TaskWorkspace.objects.filter(key=WORKSPACE_KEY).first()
    return bool(workspace and request_user_id(request) and workspace.owner_user_id == request_user_id(request))


def _active_structure_maps() -> tuple[dict[int, dict], dict[int, dict]]:
    """Load the active mixed tree once for cycle/depth validation.

    A text node may be below either another text node or a concrete task
    occurrence. A task occurrence may likewise be below either kind, so the two
    model tables have to be validated as one tree rather than as parallel
    category and task hierarchies.
    """
    categories = {
        int(row[0]): {
            "parent": int(row[1]) if row[1] is not None else None,
            "parentNode": int(row[2]) if row[2] is not None else None,
            "namespace": tree_namespace(row[3], row[4], row[5], row[6]),
        }
        for row in TaskCategory.objects.filter(is_active=True).values_list(
            "id",
            "parent_id",
            "parent_node_id",
            "tree_scope",
            "tree_department_id",
            "tree_user_id",
            "tree_view_id",
        )
    }
    nodes = {
        int(row[0]): {
            "parentNode": int(row[1]) if row[1] is not None else None,
            "category": int(row[2]) if row[2] is not None else None,
            "task": int(row[3]),
            "namespace": tree_namespace(row[4], row[5], row[6], row[7]),
        }
        for row in TaskTreeNode.objects.filter(
            is_deleted=False,
            task__is_deleted=False,
        ).values_list(
            "id",
            "parent_node_id",
            "category_id",
            "task_id",
            "tree_scope",
            "tree_department_id",
            "tree_user_id",
            "tree_view_id",
        )
    }
    return categories, nodes


def _mixed_parent_ref(
    ref: tuple[str, int],
    categories: dict[int, dict],
    nodes: dict[int, dict],
) -> tuple[str, int] | None:
    kind, row_id = ref
    if kind == "category":
        row = categories.get(row_id)
        if row is None:
            return None
        if row["parent"] is not None:
            return "category", row["parent"]
        if row["parentNode"] is not None:
            return "node", row["parentNode"]
        return None
    row = nodes.get(row_id)
    if row is None:
        return None
    if row["parentNode"] is not None:
        return "node", row["parentNode"]
    if row["category"] is not None:
        return "category", row["category"]
    return None


def _mixed_ancestor_depth(
    start_ref: tuple[str, int] | None,
    categories: dict[int, dict],
    nodes: dict[int, dict],
    *,
    namespace,
    forbidden_ref: tuple[str, int] | None = None,
) -> tuple[int, set[int]]:
    depth = 0
    task_ids: set[int] = set()
    seen: set[tuple[str, int]] = set()
    current = start_ref
    while current is not None:
        if current in seen or current == forbidden_ref:
            raise TaskDomainError("节点不能移动到自己的下级", code="TASK_NODE_CYCLE")
        seen.add(current)
        kind, row_id = current
        row = categories.get(row_id) if kind == "category" else nodes.get(row_id)
        if row is None:
            raise TaskDomainError("上级节点不存在或已删除", code="PARENT_NODE_NOT_FOUND", status=404)
        if namespace is not None and row["namespace"] != namespace:
            raise TaskDomainError(
                "父节点必须与目标位置属于同一棵任务树",
                code="TREE_SCOPE_MISMATCH",
            )
        if kind == "node":
            task_id = int(row["task"])
            task_ids.add(task_id)
        depth += 1
        if depth >= MAX_TASK_DEPTH:
            raise TaskDomainError(
                f"节点层级不能超过 {MAX_TASK_DEPTH} 层",
                code="TASK_DEPTH_EXCEEDED",
            )
        current = _mixed_parent_ref(current, categories, nodes)
    return depth, task_ids


def _mixed_subtree_height(
    root_ref: tuple[str, int] | None,
    categories: dict[int, dict],
    nodes: dict[int, dict],
) -> tuple[int, set[int]]:
    if root_ref is None:
        return 1, set()
    children: dict[tuple[str, int], list[tuple[str, int]]] = defaultdict(list)
    for category_id in categories:
        parent_ref = _mixed_parent_ref(("category", category_id), categories, nodes)
        if parent_ref is not None:
            children[parent_ref].append(("category", category_id))
    for node_id in nodes:
        parent_ref = _mixed_parent_ref(("node", node_id), categories, nodes)
        if parent_ref is not None:
            children[parent_ref].append(("node", node_id))

    max_depth = 1
    all_task_ids: set[int] = set()
    seen: set[tuple[str, int]] = set()
    stack: list[tuple[tuple[str, int], int]] = [(root_ref, 1)]
    while stack:
        current, depth = stack.pop()
        if current in seen:
            raise TaskDomainError("节点层级存在循环", code="TASK_NODE_CYCLE")
        seen.add(current)
        kind, row_id = current
        if kind == "node":
            row = nodes.get(row_id)
            if row is None:
                raise TaskDomainError("任务节点不存在或已删除", code="TASK_NODE_NOT_FOUND", status=404)
            task_id = int(row["task"])
            all_task_ids.add(task_id)
        elif row_id not in categories:
            raise TaskDomainError("标签节点不存在或已删除", code="CATEGORY_NOT_FOUND", status=404)
        max_depth = max(max_depth, depth)
        if depth > MAX_TASK_DEPTH:
            raise TaskDomainError(
                f"节点层级不能超过 {MAX_TASK_DEPTH} 层",
                code="TASK_DEPTH_EXCEEDED",
            )
        stack.extend(
            (child, depth + 1)
            for child in children.get(current, ())
        )
    return max_depth, all_task_ids


def validate_category_parent(
    category: TaskCategory | None,
    parent: TaskCategory | None,
    parent_node: TaskTreeNode | None = None,
) -> None:
    """Validate a text node edge in the mixed category/task occurrence tree."""
    if parent is not None and parent_node is not None:
        raise TaskDomainError("标签节点只能有一个上级", code="INVALID_CATEGORY_PARENT")
    if parent is not None and not parent.is_active:
        raise TaskDomainError("上级标签节点不存在或已停用", code="CATEGORY_NOT_FOUND", status=404)
    if parent_node is not None and (parent_node.is_deleted or parent_node.task.is_deleted):
        raise TaskDomainError("上级任务节点不存在或已删除", code="PARENT_NODE_NOT_FOUND", status=404)

    destination_namespace = (
        category_tree_namespace(parent)
        if parent is not None
        else task_node_tree_namespace(parent_node)
        if parent_node is not None
        else category_tree_namespace(category)
    )
    if category is not None and (
        destination_namespace is None
        or category_tree_namespace(category) != destination_namespace
    ):
        raise TaskDomainError(
            "标签节点不能跨公司、部门或个人任务树移动",
            code="TREE_SCOPE_MISMATCH",
        )

    categories, nodes = _active_structure_maps()
    moving_ref = ("category", int(category.pk)) if category is not None else None
    destination_ref = (
        ("category", int(parent.pk))
        if parent is not None
        else ("node", int(parent_node.pk))
        if parent_node is not None
        else None
    )
    parent_depth, _ancestor_task_ids = _mixed_ancestor_depth(
        destination_ref,
        categories,
        nodes,
        namespace=destination_namespace,
        forbidden_ref=moving_ref,
    )
    subtree_height, _subtree_task_ids = _mixed_subtree_height(
        moving_ref,
        categories,
        nodes,
    ) if moving_ref is not None else (1, set())
    if parent_depth + subtree_height > MAX_CATEGORY_DEPTH:
        raise TaskDomainError(
            f"节点层级不能超过 {MAX_CATEGORY_DEPTH} 层",
            code="CATEGORY_DEPTH_EXCEEDED",
        )


def validate_category_copy_parent(
    source: TaskCategory,
    parent: TaskCategory | None,
    parent_node: TaskTreeNode | None = None,
    *,
    destination_namespace: tuple[str, int | None, str] | None,
    include_descendants: bool = True,
    max_depth: int = MAX_CATEGORY_DEPTH,
) -> None:
    """Validate copying a mixed subtree without requiring matching namespaces."""
    if parent is not None and parent_node is not None:
        raise TaskDomainError("标签节点只能有一个上级", code="INVALID_CATEGORY_PARENT")
    if destination_namespace is None:
        raise TaskDomainError("目标任务树归属无效", code="INVALID_TREE_SCOPE")

    categories, nodes = _active_structure_maps()
    destination_ref = (
        ("category", int(parent.pk))
        if parent is not None
        else ("node", int(parent_node.pk))
        if parent_node is not None
        else None
    )
    parent_depth, _ = _mixed_ancestor_depth(
        destination_ref,
        categories,
        nodes,
        namespace=destination_namespace,
    )
    if include_descendants:
        subtree_height, _ = _mixed_subtree_height(
            ("category", int(source.pk)),
            categories,
            nodes,
        )
    else:
        subtree_height = 1
    if parent_depth + subtree_height > max_depth:
        raise TaskDomainError(
            f"节点层级不能超过 {max_depth} 层",
            code="CATEGORY_DEPTH_EXCEEDED",
        )


def _category_ancestor_node_id(request, category: TaskCategory | None) -> int | None:
    if category is None or not category.is_active:
        return None
    cache = getattr(request, "_task_category_parent_links", None)
    if cache is None:
        cache = {
            int(category_id): (
                int(parent_id) if parent_id is not None else None,
                int(parent_node_id) if parent_node_id is not None else None,
            )
            for category_id, parent_id, parent_node_id in TaskCategory.objects.filter(
                is_active=True,
            ).values_list("id", "parent_id", "parent_node_id")
        }
        setattr(request, "_task_category_parent_links", cache)
    current_id = int(category.pk)
    seen: set[int] = set()
    for _ in range(MAX_CATEGORY_DEPTH):
        if current_id in seen:
            return None
        seen.add(current_id)
        parent_id, parent_node_id = cache.get(current_id, (None, None))
        if parent_node_id is not None:
            return parent_node_id
        if parent_id is None:
            return None
        current_id = parent_id
    return None


def company_tree_permission_level(request, workspace=None) -> str:
    """Company-tree grants never confer application or department administration."""
    user_id = request_user_id(request)
    if not user_id:
        return ""
    if is_company_admin(request, workspace):
        return "manage"
    cached = getattr(request, "_task_company_tree_level", None)
    if cached is not None:
        return cached
    rules = list(TaskCompanyTreePermission.objects.all())
    departments = {str(value) for value in _request_department_ids(request)}
    excluded = any(row.scope_type == "excludedEmployee" and row.target_id == user_id for row in rules)
    level = ""
    for row in rules:
        matches = (row.scope_type == "employee" and row.target_id == user_id
                   or row.scope_type in {"department", "departmentSub"} and row.target_id in departments and not excluded)
        if matches and (not level or row.permission_level == "manage"):
            level = row.permission_level
    setattr(request, "_task_company_tree_level", level)
    return level


def tree_permission_level(request, namespace, workspace=None) -> str:
    """Live containing-tree/source-tree ACL, without task-role inheritance."""
    if not namespace or not request_user_id(request):
        return ""
    if is_company_admin(request, workspace):
        return "manage"
    scope, department_id, owner_id, view_id = namespace
    if scope == "company":
        return company_tree_permission_level(request, workspace)
    if scope == "department":
        return department_tree_permission_level(request, department_id, workspace)
    if scope == "person":
        if view_id is not None:
            return user_view_permission_level(request, view_id)
        if owner_id == request_user_id(request):
            return "manage"
        return personal_view_permission_level(request, owner_id)
    return ""


def task_source_namespace(task):
    if task.source_scope:
        return (task.source_scope, task.source_department_id,
                task.source_user_id, task.source_view_id)
    if task.personal_work_owner_id:
        return ("person", None, task.personal_work_owner_id, None)
    # Compatibility for imported/test records without a tree occurrence.
    # Production migration fills every existing task; never infer from a
    # movable reference, a parent, or the requesting user.
    return (task.origin_scope, task.origin_department_id,
            task.origin_user_id if task.origin_scope == "person" else "", None)


def task_source_permission_level(request, task, workspace=None):
    if task is None or task.is_deleted:
        return ""
    if task.record_origin == "external":
        return ""  # Source business authority never comes from a local tree.
    # Deleting a view removes its positions and shared ACL, not its owner's
    # authority over surviving content. Never transfer that authority to a
    # reference's destination tree or permit writes into an archived view.
    if task.source_scope == "person" and task.source_view_id is not None:
        if is_company_admin(request, workspace):
            return "manage"
        return user_view_permission_level(request, task.source_view_id, archived_owner=True)
    return tree_permission_level(request, task_source_namespace(task), workspace)


def is_original_task_node(node):
    return bool(node and node.task.original_node_id == node.pk)


def category_permission_level(request, category: TaskCategory | None, workspace=None) -> str:
    if category is None or not category.is_active:
        return ""
    return tree_permission_level(request, category_tree_namespace(category), workspace)


def user_view_permission_level(request, view_id: int | None, *, archived_owner=False) -> str:
    """Current ACL for structure and tasks originally created in this view."""
    if view_id is None:
        return ""
    cache = getattr(request, "_task_view_access_cache", None)
    if cache is None:
        cache = {}
        setattr(request, "_task_view_access_cache", cache)
    view_id = int(view_id)
    cache_key = (view_id, archived_owner)
    if cache_key in cache:
        return cache[cache_key]
    query = TaskUserView.objects.filter(pk=view_id, key__in=["", "personal", "memo"])
    if not archived_owner:
        query = query.filter(is_deleted=False)
    view = query.prefetch_related("permissions").first()
    user_id = request_user_id(request)
    level = ""
    if view and user_id:
        if view.owner_user_id == user_id:
            level = "manage"
        elif not view.is_deleted and view.key == "":
            department_ids = _request_department_ids(request)
            for permission in view.permissions.all():
                matches = (
                    permission.scope_type == "employee" and identity(permission.target_id) == user_id
                ) or (
                    permission.scope_type in {"department", "departmentSub"}
                    and permission.target_id.isdigit()
                    and int(permission.target_id) in department_ids
                )
                if matches:
                    level = "manage" if permission.permission_level == "manage" else level or "view"
                    if level == "manage":
                        break
    cache[cache_key] = level
    return level


def personal_view_permission_level(request, owner_user_id: str) -> str:
    # Legacy grants cannot make another user's fixed personal work public.
    return "manage" if owner_user_id and owner_user_id == request_user_id(request) else ""


def can_view_category(request, category: TaskCategory | None, workspace=None) -> bool:
    return category_permission_level(request, category, workspace) in {
        TaskCategoryPermission.LEVEL_VIEW,
        TaskCategoryPermission.LEVEL_MANAGE,
    }


def can_manage_category(request, category: TaskCategory | None, workspace=None) -> bool:
    return category_permission_level(request, category, workspace) == TaskCategoryPermission.LEVEL_MANAGE


def task_recipient_matches_user(task: TaskItem, user_id: str, *, request=None) -> bool:
    user_id = identity(user_id)
    if not user_id:
        return False
    department_ids = None
    for recipient in task.recipients.all():
        if recipient.recipient_type == TaskRecipient.TYPE_EMPLOYEE:
            if text(recipient.target_id) == user_id:
                return True
        elif recipient.recipient_type == TaskRecipient.TYPE_DEPARTMENT:
            # Only company-origin tasks may fan out to an entire department.
            # Creation validation enforces this for new rows; keep reads
            # fail-closed for legacy/malformed personal or department rows.
            if task.origin_scope != TaskItem.ORIGIN_COMPANY:
                continue
            department_id = recipient.department_id
            if department_id is None:
                # Older rows may have lost the nullable FK when a local
                # department was removed.  Resolve the immutable target
                # snapshot only if the department is still active; deleted
                # departments must never regain visibility through a stale ID.
                try:
                    candidate_id = int(recipient.target_id)
                except (TypeError, ValueError):
                    candidate_id = None
                department_id = candidate_id
            if department_ids is None:
                # Cache only within this request. Membership changes must be
                # reflected immediately on the next workspace refresh.
                department_ids = (
                    _request_department_ids(request)
                    if request is not None and request_user_id(request) == user_id
                    else user_department_ids(user_id)
                )
            # Membership lookup excludes inactive departments, including a
            # legacy recipient resolved through its target ID above.
            if department_id and int(department_id) in department_ids:
                return True
    return False


def task_has_employee_recipient(task: TaskItem, user_id: str) -> bool:
    """Return whether the task is explicitly addressed to one employee.

    Personal workspace projections deliberately use this narrower predicate
    instead of :func:`task_recipient_matches_user`: a company task addressed
    to a department belongs to that department's projection, but it is not a
    personal assignment for every member of the department.
    """
    user_id = identity(user_id)
    if not user_id:
        return False
    return any(
        recipient.recipient_type == TaskRecipient.TYPE_EMPLOYEE
        and identity(recipient.target_id) == user_id
        for recipient in task.recipients.all()
    )


def task_assignee_matches_user(task: TaskItem, user_id: str) -> bool:
    """Return whether a task is directly assigned to ``user_id``.

    ``TaskAssignee`` is the canonical multi-assignee relation.  The legacy
    single-assignee columns remain a read compatibility fallback while old
    rows are being migrated away from them.
    """
    user_id = identity(user_id)
    if not user_id:
        return False
    assignees = _related_rows(task, "assignees")
    if assignees:
        return any(identity(row.user_id) == user_id for row in assignees)
    return identity(getattr(task, "assignee_user_id", "")) == user_id


def task_belongs_to_personal_work(task: TaskItem, user_id: str, *, request=None) -> bool:
    """The personal master tree contains work created by or assigned to its owner.

    Membership never grants content permissions. Originators, participants,
    follows and recipient lists do not independently admit work.
    """
    if task is None or task.is_deleted or not task.is_task:
        return False
    # Legacy memo tasks join only after their original occurrence was adopted.
    if task.source_view_id and task.source_view.key == "memo":
        if not getattr(task, 'original_todo_category_id', None):
            return False
    user_id = identity(user_id)
    if not user_id:
        return False
    return (
        identity(task.created_by_user_id) == user_id
        or task_assignee_matches_user(task, user_id)
    )


_PERMISSION_LEVEL_RANK = {
    "": 0,
    "none": 0,
    TaskCategoryPermission.LEVEL_VIEW: 1,
    TaskCategoryPermission.LEVEL_MANAGE: 2,
}

_TASK_PERMISSION_ROLE_RANK = {
    "recipient": 0,
    "origin_department": 1,
    "department_manager": 2,
    "assignee": 3,
    "initiator": 4,
}


def _related_rows(instance, related_name: str) -> list:
    """Use prefetched relations when available and otherwise evaluate once."""
    prefetched = getattr(instance, "_prefetched_objects_cache", {}).get(related_name)
    if prefetched is not None:
        return list(prefetched)
    return list(getattr(instance, related_name).all())


def _active_department_directory(request=None) -> dict[int, dict[str, object]]:
    cache_name = "_task_active_department_directory"
    cached = getattr(request, cache_name, None) if request is not None else None
    if cached is not None:
        return cached
    raw_rows = list(selectable_task_departments().values_list(
        "id",
        "name",
        "manager_user_id",
        "manager_name",
    ))
    member_rows = list(
        TaskDepartmentMember.objects.filter(
            department_id__in=[row[0] for row in raw_rows],
        ).values_list("department_id", "user_id", "user_name", "role")
    )
    managers_by_department: dict[int, list[dict[str, str]]] = defaultdict(list)
    members_by_department: dict[int, list[dict[str, str]]] = defaultdict(list)
    for department_id, user_id, user_name, role in member_rows:
        normalized_user_id = identity(user_id)
        if not normalized_user_id:
            continue
        person = {
            "userId": normalized_user_id,
            "name": text(user_name or normalized_user_id, maximum=255),
        }
        members_by_department[int(department_id)].append(person)
        if role == "主管":
            managers_by_department[int(department_id)].append(person)
    rows = {}
    for department_id, name, manager_user_id, manager_name in raw_rows:
        managers = managers_by_department.get(int(department_id), [])
        manager_by_id = {item["userId"]: item for item in managers}
        normalized_manager_id = identity(manager_user_id)
        primary_manager = manager_by_id.get(normalized_manager_id)
        if primary_manager is None and managers:
            primary_manager = managers[0]
            normalized_manager_id = primary_manager["userId"]
        elif primary_manager is None:
            normalized_manager_id = ""
        rows[int(department_id)] = {
            "name": text(name, maximum=255),
            "managerUserId": normalized_manager_id,
            "managerName": (
                text(
                    (primary_manager or {}).get("name")
                    or manager_name
                    or normalized_manager_id,
                    maximum=255,
                )
                if normalized_manager_id
                else ""
            ),
            "managerUserIds": [item["userId"] for item in managers],
            "managers": managers,
            "members": members_by_department[int(department_id)],
        }
    if request is not None:
        setattr(request, cache_name, rows)
    return rows


def _request_department_ids(request) -> set[int]:
    cached = getattr(request, "_task_permission_department_ids", None)
    if cached is not None:
        return set(cached)
    result = user_department_ids(request_user_id(request))
    setattr(request, "_task_permission_department_ids", set(result))
    return result


def user_department_scope_ids(request) -> set[str]:
    """Legacy departmentSub grants resolve to the same flat department IDs."""
    cached = getattr(request, "_task_department_scope_ids", None)
    if cached is not None:
        return cached
    result = {str(value) for value in _request_department_ids(request)}
    setattr(request, "_task_department_scope_ids", result)
    return result


def _permission_entry(
    *,
    permission_level: str,
    scope_type: str,
    target_id,
    target_name,
    role: str,
) -> dict:
    return {
        "permissionLevel": permission_level,
        "scopeType": scope_type,
        "targetId": identity(target_id),
        "targetName": text(target_name or target_id, maximum=255),
        "role": role,
    }


def _merge_permission_entries(entries: Iterable[dict]) -> list[dict]:
    """Keep the strongest role for each employee/department subject."""
    merged: dict[tuple[str, str], dict] = {}
    for raw in entries:
        scope_type = text(raw.get("scopeType"))
        target_id = identity(raw.get("targetId"))
        permission_level = text(raw.get("permissionLevel"))
        if (
            scope_type not in {
                TaskCategoryPermission.SCOPE_EMPLOYEE,
                TaskCategoryPermission.SCOPE_DEPARTMENT,
            }
            or not target_id
            or permission_level not in {
                TaskCategoryPermission.LEVEL_VIEW,
                TaskCategoryPermission.LEVEL_MANAGE,
            }
        ):
            continue
        key = (scope_type, target_id)
        existing = merged.get(key)
        if existing is not None:
            existing_rank = _PERMISSION_LEVEL_RANK.get(
                existing.get("permissionLevel", ""),
                0,
            )
            candidate_rank = _PERMISSION_LEVEL_RANK.get(permission_level, 0)
            if existing_rank > candidate_rank:
                continue
            if (
                existing_rank == candidate_rank
                and _TASK_PERMISSION_ROLE_RANK.get(existing.get("role", ""), 0)
                >= _TASK_PERMISSION_ROLE_RANK.get(raw.get("role", ""), 0)
            ):
                continue
        merged[key] = dict(raw)
    return sorted(
        merged.values(),
        key=lambda item: (
            -_PERMISSION_LEVEL_RANK.get(item.get("permissionLevel", ""), 0),
            item.get("scopeType", ""),
            item.get("targetName", ""),
            item.get("targetId", ""),
        ),
    )


def task_direct_permissions(task: TaskItem, request=None) -> list[dict]:
    """Only current assignees grant task-local content authority."""
    if task is None or task.is_deleted or not task.is_task:
        return []
    if task.record_origin == "external":
        return []
    rows = []
    assignees = _related_rows(task, "assignees")
    people = [(row.user_id, row.user_name) for row in assignees]
    if not people and task.assignee_user_id:
        people = [(task.assignee_user_id, task.assignee_user_name)]
    for user_id, name in people:
        rows.append(_permission_entry(permission_level="manage", scope_type="employee",
            target_id=user_id, target_name=name or user_id, role="assignee"))
    # Department recipients are not assignees. Their tree authority, if any,
    # is evaluated separately through the task's creation-source ACL.
    return _merge_permission_entries(rows)


def _permission_entry_matches_request(request, entry: dict) -> bool:
    target_id = identity(entry.get("targetId"))
    if not target_id:
        return False
    if entry.get("scopeType") == TaskCategoryPermission.SCOPE_EMPLOYEE:
        return target_id == request_user_id(request)
    if entry.get("scopeType") == TaskCategoryPermission.SCOPE_DEPARTMENT:
        try:
            return int(target_id) in _request_department_ids(request)
        except (TypeError, ValueError):
            return False
    return False


def task_direct_permission_level(request, task: TaskItem, workspace=None) -> str:
    """Return the caller's strongest role attached directly to ``task_id``."""
    if task is None or task.is_deleted:
        return ""
    if task.record_origin == "external":
        from .external_tasks import access_for
        return "view" if access_for(request, task) else ""
    if is_company_admin(request, workspace):
        return TaskCategoryPermission.LEVEL_MANAGE
    result = ""
    for entry in task_direct_permissions(task, request):
        if not _permission_entry_matches_request(request, entry):
            continue
        level = entry["permissionLevel"]
        if level == TaskCategoryPermission.LEVEL_MANAGE:
            return level
        if level == TaskCategoryPermission.LEVEL_VIEW:
            result = level
    return result


def is_explicit_task_admin(request, task: TaskItem, workspace=None) -> bool:
    return (
        task_direct_permission_level(request, task, workspace)
        == TaskCategoryPermission.LEVEL_MANAGE
    )


def can_delete_task(request, task: TaskItem, workspace=None) -> bool:
    """Only the actual creator may retire shared task content, including admins."""
    user_id = request_user_id(request)
    return bool(task is not None and task.record_origin != "external"
                and user_id and identity(task.created_by_user_id) == user_id)


def can_manage_task_lifecycle(request, task: TaskItem, workspace=None) -> bool:
    """The initiator confirms work; a personal tree editor is not its sender."""
    if task is None or task.is_deleted or task.record_origin == "external":
        return False
    if task.origin_scope == TaskItem.ORIGIN_DEPARTMENT:
        department_id = task.origin_department_id or task.source_department_id
        return bool(department_id and department_tree_permission_levels(request, workspace, business_role=True).get(department_id) == "manage")
    initiator = identity(task.created_by_user_id) or identity(task.origin_user_id)
    return bool(initiator and initiator == request_user_id(request))


def can_accept_task(request, task: TaskItem, workspace=None) -> bool:
    if task is None or task.is_deleted or not task.is_task or task.record_origin == "external":
        return False
    if task.assignee_department_id:
        return department_tree_permission_levels(request, workspace, business_role=True).get(task.assignee_department_id) == "manage"
    return task_assignee_matches_user(task, request_user_id(request))


def can_request_task_termination(request, task: TaskItem, workspace=None) -> bool:
    """Match the task assignee's request action without trusting UI flags."""
    if task is None or task.is_deleted or can_manage_task_lifecycle(request, task, workspace):
        return False
    if task.record_origin == "external":
        return False
    user_id = request_user_id(request)
    if not user_id:
        return False
    if task.assignee_department_id:
        return can_accept_task(request, task, workspace)
    assignees = _related_rows(task, "assignees")
    if any(identity(assignee.user_id) == user_id for assignee in assignees):
        return True
    if not assignees and identity(task.assignee_user_id) == user_id:
        return True
    return False


def prime_task_node_permission_context(
    request,
    nodes: Iterable[TaskTreeNode],
    *,
    replace: bool = True,
    complete: bool = False,
) -> None:
    """Prime an iterative occurrence map so workspace checks stay O(nodes)."""
    node_by_id = {} if replace else dict(
        getattr(request, "_task_permission_nodes_by_id", {})
    )
    nodes_by_task = {} if replace else {
        task_id: list(rows)
        for task_id, rows in getattr(
            request,
            "_task_permission_nodes_by_task",
            {},
        ).items()
    }
    for node in nodes:
        node_id = int(node.pk)
        old = node_by_id.get(node_id)
        if old is not None:
            old_rows = nodes_by_task.get(int(old.task_id), [])
            nodes_by_task[int(old.task_id)] = [
                row for row in old_rows if int(row.pk) != node_id
            ]
        node_by_id[node_id] = node
        nodes_by_task.setdefault(int(node.task_id), []).append(node)
    setattr(request, "_task_permission_nodes_by_id", node_by_id)
    setattr(request, "_task_permission_nodes_by_task", nodes_by_task)
    if replace:
        setattr(request, "_task_permission_loaded_namespaces", set())
        setattr(request, "_task_permission_complete_task_ids", set())
        setattr(request, "_task_direct_permissions_cache", {})
        setattr(request, "_task_node_permission_sources_cache", {})
    if complete:
        setattr(request, "_task_permission_context_complete", True)


def _ensure_task_node_permission_context(request, node: TaskTreeNode) -> dict[int, TaskTreeNode]:
    node_by_id = getattr(request, "_task_permission_nodes_by_id", None)
    namespace = task_node_tree_namespace(node)
    context_complete = bool(
        getattr(request, "_task_permission_context_complete", False)
    )
    loaded_namespaces = set(
        getattr(request, "_task_permission_loaded_namespaces", set())
    )
    missing_parent = bool(
        node.parent_node_id is not None
        and (node_by_id is None or int(node.parent_node_id) not in node_by_id)
    )
    if (
        not context_complete
        and (
            node_by_id is None
            or missing_parent
            or namespace not in loaded_namespaces
        )
    ):
        if namespace is None:
            rows = []
        else:
            rows = list(
                TaskTreeNode.objects.filter(
                    is_deleted=False,
                    task__is_deleted=False,
                    tree_scope=namespace[0],
                    tree_department_id=namespace[1],
                    tree_user_id=namespace[2],
                    tree_view_id=namespace[3],
                )
                .select_related(
                    "task",
                    "task__origin_department",
                    "category",
                    "tree_department",
                )
                .prefetch_related(
                    "task__assignees",
                    "task__recipients",
                )
            )
        prime_task_node_permission_context(
            request,
            rows,
            replace=node_by_id is None,
        )
        loaded_namespaces.add(namespace)
        setattr(request, "_task_permission_loaded_namespaces", loaded_namespaces)
        node_by_id = getattr(request, "_task_permission_nodes_by_id", {})
    # A move may have changed this occurrence since the request cache was
    # primed. The caller's current instance is always authoritative.
    node_by_id[int(node.pk)] = node
    return node_by_id


def task_node_chain(request, node: TaskTreeNode) -> list[TaskTreeNode]:
    """Return task occurrences on the mixed task/text ancestor path."""
    node_by_id = _ensure_task_node_permission_context(request, node)
    chain: list[TaskTreeNode] = []
    current = node
    seen: set[int] = set()
    namespace = task_node_tree_namespace(node)
    for _ in range(MAX_TASK_DEPTH):
        current_id = int(current.pk)
        if (
            current_id in seen
            or current.is_deleted
            or current.task.is_deleted
            or task_node_tree_namespace(current) != namespace
        ):
            break
        seen.add(current_id)
        chain.append(current)
        parent_node_id = (
            int(current.parent_node_id)
            if current.parent_node_id is not None
            else _category_ancestor_node_id(request, current.category)
            if current.category_id is not None
            else None
        )
        if parent_node_id is None:
            break
        current = node_by_id.get(parent_node_id)
        if current is None:
            break
    return chain


def task_node_permission_sources(request, node: TaskTreeNode, workspace=None) -> tuple[list[dict], list[dict]]:
    """Task-local roles only; ancestor tasks never grant permissions."""
    direct = [{**entry, "inherited": False, "sourceNodeId": str(node.pk),
               "sourceTaskId": str(node.task_id), "sourceName": node.task.content,
               "sourceKind": "task"} for entry in task_direct_permissions(node.task, request)]
    return direct, list(direct)


def plain_node_permission_level(request, node: TaskTreeNode, workspace=None) -> str:
    if node is None or node.is_deleted or node.task.is_deleted:
        return ""
    return tree_permission_level(request, task_node_tree_namespace(node), workspace)


def task_node_permission_level(request, node: TaskTreeNode, workspace=None) -> str:
    """Position authority belongs exclusively to its containing tree."""
    if node is None or node.is_deleted or node.task.is_deleted:
        return ""
    level = plain_node_permission_level(request, node, workspace)
    if not node.task.is_task:
        return level
    if not can_view_task(request, node.task, workspace):
        return ""
    if level:
        return level
    # Company cards assigned to the caller remain visible, without permitting
    # structural edits or conferring rights on their descendants.
    if node.tree_scope == "company":
        return "view"
    return ""


def task_node_has_task_admin_authority(request, node: TaskTreeNode, workspace=None) -> bool:
    return plain_node_permission_level(request, node, workspace) == "manage"


def can_edit_task_at_node(request, node: TaskTreeNode, workspace=None) -> bool:
    return bool(node and can_view_task_node(request, node, workspace)
                and can_edit_task(request, node.task, workspace))


def _active_task_occurrences(request, task: TaskItem) -> list[TaskTreeNode]:
    node_map = getattr(request, "_task_permission_nodes_by_task", None)
    context_complete = bool(
        getattr(request, "_task_permission_context_complete", False)
    )
    task_id = int(task.pk)
    complete_task_ids = set(
        getattr(request, "_task_permission_complete_task_ids", set())
    )
    if not context_complete and task_id not in complete_task_ids:
        rows = list(
            TaskTreeNode.objects.filter(
                task=task,
                is_deleted=False,
                task__is_deleted=False,
            )
            .select_related("task", "category", "tree_department")
            .prefetch_related(
                "task__assignees",
                "task__recipients",
            )
        )
        prime_task_node_permission_context(
            request,
            rows,
            replace=node_map is None,
        )
        node_map = getattr(request, "_task_permission_nodes_by_task", {})
        node_map.setdefault(task_id, [])
        complete_task_ids.add(task_id)
        setattr(
            request,
            "_task_permission_complete_task_ids",
            complete_task_ids,
        )
    occurrences = list((node_map or {}).get(task_id, ()))
    # A task PATCH can replace assignees/recipients after this request has
    # already loaded occurrence rows. Bind every cached occurrence to the
    # caller's current TaskItem instance so post-save authorization cannot
    # retain roles from the stale related-object cache.
    for occurrence in occurrences:
        occurrence.task = task
    return occurrences


def can_view_task(request, task: TaskItem, workspace=None) -> bool:
    if task is None or task.is_deleted:
        return False
    if task.record_origin == "external":
        from .external_tasks import access_for
        return bool(access_for(request, task))
    if not task.is_task:
        return any(plain_node_permission_level(request, node, workspace)
                   for node in _active_task_occurrences(request, task))
    from .task_deadline_workflow import leader_can_read
    if leader_can_read(request, task):
        return True
    return bool(task_source_permission_level(request, task, workspace)
                or task_direct_permission_level(request, task, workspace)
                or (task.assignee_department_id
                    and department_tree_permission_levels(request, workspace).get(task.assignee_department_id)))


def can_edit_task(request, task: TaskItem, workspace=None) -> bool:
    if task is None or task.is_deleted:
        return False
    if task.record_origin == "external":
        return False
    if not task.is_task:
        return any(plain_node_permission_level(request, node, workspace) == "manage"
                   for node in _active_task_occurrences(request, task))
    if is_company_admin(request, workspace):
        return can_manage_task_lifecycle(request, task, workspace) or can_accept_task(request, task, workspace)
    return (task_source_permission_level(request, task, workspace) == "manage"
            or task_direct_permission_level(request, task, workspace) == "manage")


def can_manage_task_tree_namespace(
    request,
    namespace: tuple[str, int | None, str, int | None] | None,
    workspace=None,
) -> bool:
    cache = getattr(request, "_task_tree_manage_cache", None)
    if cache is None:
        cache = {}
        setattr(request, "_task_tree_manage_cache", cache)
    if namespace not in cache:
        cache[namespace] = _can_manage_task_tree_namespace(request, namespace, workspace)
    return cache[namespace]


def _can_manage_task_tree_namespace(request, namespace, workspace=None) -> bool:
    """Authorize structural writes at a tree root.

    Task content ownership is deliberately not consulted here. A person can
    edit a shared task without necessarily being allowed to rearrange every
    occurrence of that task, and the reverse can also be true.
    """
    if namespace is None:
        return False
    if is_company_admin(request, workspace):
        return True
    scope, department_id, user_id, view_id = namespace
    if scope == TaskItem.ORIGIN_COMPANY:
        return company_tree_permission_level(request, workspace) == "manage"
    if scope == TaskItem.ORIGIN_PERSON and view_id is None and TaskUserView.objects.filter(
        owner_user_id=user_id, key="personal", is_deleted=True,
    ).exists():
        return False
    if view_id is not None:
        view = TaskUserView.objects.filter(pk=view_id, is_deleted=False, key__in=["", "personal", "memo"]).first()
        return bool(
            view and view.owner_user_id == user_id
            and user_view_permission_level(request, view_id) == "manage"
        )
    if scope == TaskItem.ORIGIN_PERSON and user_id != request_user_id(request):
        return personal_view_permission_level(request, user_id) == "manage"
    if scope == TaskItem.ORIGIN_DEPARTMENT and department_id is not None:
        try:
            department = selectable_task_departments().get(pk=department_id)
        except TaskDepartment.DoesNotExist:
            return False
        return can_send_from_department(request, department, workspace)
    if is_company_admin(request, workspace):
        return True
    if scope == TaskItem.ORIGIN_PERSON:
        return bool(
            user_id and user_id == request_user_id(request)
            and (view_id is None or TaskUserView.objects.filter(
                pk=view_id, owner_user_id=user_id, key="", is_deleted=False,
            ).exists())
        )
    return False


def can_create_task_node(request, *, namespace, parent_node=None, category=None, workspace=None) -> bool:
    if not can_manage_task_tree_namespace(request, namespace, workspace):
        return False
    if parent_node is not None:
        return bool(not parent_node.is_deleted
                    and task_node_tree_namespace(parent_node) == namespace
                    and can_view_task_node(request, parent_node, workspace))
    if category is not None:
        return (category_tree_namespace(category) == namespace
                and can_view_category(request, category, workspace))
    return True


def can_move_task_node(request, node: TaskTreeNode, workspace=None) -> bool:
    if node is None or node.is_deleted or node.task.is_deleted:
        return False
    if not can_view_task_node(request, node, workspace):
        return False
    # Rearranging an occurrence always needs its containing tree's authority;
    # being the shared task's assignee does not grant structural privileges.
    return can_create_task_node(
        request,
        namespace=task_node_tree_namespace(node),
        parent_node=node.parent_node,
        category=node.category,
        workspace=workspace,
    )


def can_remove_task_node(request, node: TaskTreeNode, workspace=None) -> bool:
    if node is not None and node.task.record_origin == "external":
        # A source grant controls content, never ownership of local positions.
        # Keep this exception confined to removal: it grants no view, move,
        # copy, creation or source-content authority.
        return bool(
            not node.is_deleted and not node.task.is_deleted
            and node.pk != node.task.original_node_id
            and can_manage_task_tree_namespace(request, task_node_tree_namespace(node), workspace)
        )
    return bool(
        node is not None
        and can_view_task_node(request, node, workspace)
        and can_move_task_node(request, node, workspace)
    )


def can_view_task_node(request, node: TaskTreeNode, workspace=None) -> bool:
    return bool(task_node_permission_level(request, node, workspace))


def _department_projection_context(
    request,
    *,
    department_id: int | None = None,
    workspace=None,
    admin: bool | None = None,
    user_id: str | None = None,
) -> tuple[set[int], set[str]]:
    """Build the authorized local-department projection context.

    The second return value contains string department IDs for legacy
    recipient rows whose nullable department FK was lost. An explicitly
    selected department is still subject to membership checks for non-admins.
    """
    user_id = request_user_id(request) if user_id is None else user_id
    department_ids: set[int] = set()
    if department_id is not None:
        selected_department_id = int(department_id)
        if department_tree_permission_level(request, selected_department_id):
            department_ids = {selected_department_id}
    else:
        department_ids = set(department_tree_permission_levels(request))

    return department_ids, {str(value) for value in department_ids}


def _matches_department_projection(
    task: TaskItem,
    *,
    department_ids: set[int],
    department_id_strings: set[str],
) -> bool:
    """Whether a task belongs to an already-authorized department scope."""
    if not department_ids:
        return False
    namespace = task_tree_namespace(task)
    if namespace is None:
        return False
    tree_scope, tree_department_id, _tree_user_id, _view_id = namespace
    if (
        tree_scope == TaskItem.ORIGIN_DEPARTMENT
        and tree_department_id in department_ids
    ):
        return True
    if tree_scope != TaskItem.ORIGIN_COMPANY:
        return False
    # A person's membership must not fan a point-to-point employee assignment
    # out to every department tree they happen to belong to. Department views
    # contain only work owned by that department or explicitly dispatched by
    # the company to that department.
    return (
        (
            task.origin_scope == TaskItem.ORIGIN_DEPARTMENT
            and task.origin_department_id in department_ids
        )
        or any(
            task.origin_scope == TaskItem.ORIGIN_COMPANY
            and recipient.recipient_type == TaskRecipient.TYPE_DEPARTMENT
            and (
                recipient.department_id in department_ids
                or (
                    recipient.department_id is None
                    and identity(recipient.target_id) in department_id_strings
                )
            )
            for recipient in task.recipients.all()
        )
    )


def _task_view_scopes(
    task: TaskItem,
    request,
    workspace=None,
    *,
    user_id: str,
    admin: bool | None = None,
    department_ids: set[int] | None = None,
    department_id_strings: set[str] | None = None,
) -> set[str]:
    """Return the direct (non-contextual) view scopes for one task."""
    if task is None or task.is_deleted:
        return set()
    if task.record_origin == "external":
        return {"personal"} if can_view_task(request, task, workspace) else set()
    namespace = task_tree_namespace(task)
    if namespace is None:
        return set()
    tree_scope, tree_department_id, tree_user_id, _view_id = namespace
    admin = is_company_admin(request, workspace) if admin is None else admin
    direct_visible = can_view_task(request, task, workspace)
    scopes: set[str] = set()
    if tree_scope == TaskItem.ORIGIN_COMPANY and (admin or direct_visible):
        scopes.add(TaskItem.ORIGIN_COMPANY)
    # Personal contains explicit employee assignments and a person's own
    # personal-origin work. Department-recipient fan-out remains exclusive to
    # department views.
    if (
        task_has_employee_recipient(task, user_id)
        or (
            tree_scope == TaskItem.ORIGIN_PERSON
            and tree_user_id == user_id
        )
    ):
        scopes.add("personal")
    if (
        department_ids
        and (
            (
                tree_scope == TaskItem.ORIGIN_DEPARTMENT
                and tree_department_id in department_ids
            )
            or (
                tree_scope == TaskItem.ORIGIN_COMPANY
                and (
                    _matches_department_projection(
                        task,
                        department_ids=department_ids,
                        department_id_strings=department_id_strings or set(),
                    )
                )
            )
        )
    ):
        scopes.add(TaskItem.ORIGIN_DEPARTMENT)
    return scopes


def task_view_scopes(
    task: TaskItem,
    request,
    workspace=None,
    *,
    department_id: int | None = None,
) -> set[str]:
    """Return ``company``, ``department`` and/or ``personal`` scopes for a task."""
    user_id = request_user_id(request)
    admin = is_company_admin(request, workspace)
    department_ids, department_id_strings = _department_projection_context(
        request,
        department_id=department_id,
        workspace=workspace,
        admin=admin,
        user_id=user_id,
    )
    return _task_view_scopes(
        task,
        request,
        workspace,
        user_id=user_id,
        admin=admin,
        department_ids=department_ids,
        department_id_strings=department_id_strings,
    )


def can_view_task_in_projection(
    request,
    task: TaskItem,
    workspace=None,
    *,
    department_id: int | None = None,
) -> bool:
    """Return whether a task is visible in any caller-owned workspace scope."""
    return bool(
        task_view_scopes(
            task,
            request,
            workspace,
            department_id=department_id,
        )
    )


def tasks_for_view(
    tasks: Iterable[TaskItem],
    request,
    view: str,
    *,
    department_id: int | None = None,
    workspace=None,
) -> list[TaskItem]:
    """Return a de-duplicated, server-authorized task list for a workspace tab.

    Scoped requests are the authoritative contract. ``all`` remains a
    compatibility union, but must not be used to infer which one of several
    departments owns a projected ancestor.
    """
    projected, _direct_scopes, _ancestor_scopes = task_projection_for_view(
        tasks,
        request,
        view,
        department_id=department_id,
        workspace=workspace,
    )
    return projected


def task_projection_for_view(
    tasks: Iterable[TaskItem],
    request,
    view: str,
    *,
    department_id: int | None = None,
    workspace=None,
) -> tuple[list[TaskItem], dict[int, set[str]], dict[int, set[str]]]:
    """Build one view projection, including the complete task ancestor path.

    The two maps distinguish tasks that directly match a view from tasks that
    are returned only to preserve a path to a matching descendant.  A task
    can be direct in one scope and contextual in another when ``view=all``.
    Only rows supplied through ``tasks`` participate in the closure so callers
    retain control of the base queryset and deleted rows cannot be resurrected
    by following a foreign key.
    """
    rows = list(tasks)
    by_id = {int(task.pk): task for task in rows}
    user_id = request_user_id(request)
    admin = is_company_admin(request, workspace)
    department_context = (set(), set())
    if view in {TaskItem.ORIGIN_DEPARTMENT, "all"}:
        department_context = _department_projection_context(
            request,
            department_id=department_id,
            workspace=workspace,
            admin=admin,
            user_id=user_id,
        )
    department_ids, department_id_strings = department_context

    if view == TaskItem.ORIGIN_COMPANY:
        requested_scopes = {TaskItem.ORIGIN_COMPANY}
    elif view == TaskItem.ORIGIN_DEPARTMENT:
        requested_scopes = {TaskItem.ORIGIN_DEPARTMENT}
    elif view in {"person", "personal", "employee"}:
        requested_scopes = {"personal"}
    elif view == "all":
        requested_scopes = {
            TaskItem.ORIGIN_COMPANY,
            TaskItem.ORIGIN_DEPARTMENT,
            "personal",
        }
    else:
        direct_rows = [
            task for task in rows
            if can_view_task(request, task, workspace)
        ]
        direct = {
            int(task.pk): set()
            for task in direct_rows
        }
        return direct_rows, direct, {}

    direct_scopes: dict[int, set[str]] = {}
    projected_scopes: dict[int, set[str]] = {}
    for task in rows:
        task_id = int(task.pk)
        scopes = _task_view_scopes(
            task,
            request,
            workspace,
            user_id=user_id,
            admin=admin,
            department_ids=department_ids,
            department_id_strings=department_id_strings,
        ) & requested_scopes
        if not scopes:
            continue
        direct_scopes[task_id] = set(scopes)
        projected_scopes[task_id] = set(scopes)

    for task_id, scopes in list(direct_scopes.items()):
        current = by_id.get(task_id)
        namespace = task_tree_namespace(current)
        seen = {task_id}
        for _ in range(MAX_TASK_DEPTH):
            parent_id = int(current.parent_id) if current and current.parent_id else None
            if parent_id is None or parent_id in seen:
                break
            parent = by_id.get(parent_id)
            if parent is None or task_tree_namespace(parent) != namespace:
                break
            projected_scopes.setdefault(parent_id, set()).update(scopes)
            seen.add(parent_id)
            current = parent

    ancestor_scopes = {
        task_id: scopes - direct_scopes.get(task_id, set())
        for task_id, scopes in projected_scopes.items()
        if scopes - direct_scopes.get(task_id, set())
    }
    projected_rows = [
        task for task in rows
        if int(task.pk) in projected_scopes
    ]
    return projected_rows, direct_scopes, ancestor_scopes


def validate_parent(task: TaskItem | None, parent: TaskItem | None) -> None:
    if parent is None:
        return
    if parent.is_deleted:
        raise TaskDomainError("上级任务不存在或已删除", code="PARENT_NOT_FOUND", status=400)
    if task is not None and task_tree_namespace(task) != task_tree_namespace(parent):
        raise TaskDomainError(
            "任务不能跨公司、部门或个人任务树移动",
            code="TREE_SCOPE_MISMATCH",
        )
    if task is not None and parent.pk == task.pk:
        raise TaskDomainError("任务不能成为自己的上级", code="TASK_CYCLE", status=400)
    current = parent
    seen: set[int] = set()
    parent_chain_depth = 0
    while current is not None:
        current_id = int(current.pk)
        if current_id in seen:
            raise TaskDomainError("任务层级存在循环", code="TASK_CYCLE", status=400)
        if current.is_deleted:
            raise TaskDomainError("上级任务不存在或已删除", code="PARENT_NOT_FOUND", status=400)
        seen.add(current_id)
        if task is not None and current_id == task.pk:
            raise TaskDomainError("不能移动到自己的下级任务下", code="TASK_CYCLE", status=400)
        if task is not None and current.parent_id == task.pk:
            raise TaskDomainError("不能移动到自己的下级任务下", code="TASK_CYCLE", status=400)
        parent_chain_depth += 1
        if parent_chain_depth > MAX_TASK_DEPTH:
            raise TaskDomainError(
                f"任务层级不能超过 {MAX_TASK_DEPTH} 层",
                code="TASK_DEPTH_EXCEEDED",
                status=400,
            )
        current = current.parent

    # A move changes the depth of every descendant, not just the moved node.
    # Calculate the existing subtree height so a deep branch cannot be placed
    # below an already-deep parent and silently exceed the tree contract.
    subtree_height = 1
    if task is not None and task.pk is not None:
        children: dict[int, set[int]] = defaultdict(set)
        for child_id, child_parent_id in TaskItem.objects.filter(is_deleted=False).values_list("id", "parent_id"):
            if child_parent_id is not None:
                children[int(child_parent_id)].add(int(child_id))
        stack: list[tuple[int, int]] = [(int(task.pk), 1)]
        subtree_seen: set[int] = set()
        while stack:
            node_id, depth = stack.pop()
            if node_id in subtree_seen:
                raise TaskDomainError("任务层级存在循环", code="TASK_CYCLE", status=400)
            subtree_seen.add(node_id)
            subtree_height = max(subtree_height, depth)
            if depth > MAX_TASK_DEPTH:
                raise TaskDomainError(
                    f"任务层级不能超过 {MAX_TASK_DEPTH} 层",
                    code="TASK_DEPTH_EXCEEDED",
                    status=400,
                )
            stack.extend((child_id, depth + 1) for child_id in children.get(node_id, ()))

    if parent_chain_depth + subtree_height > MAX_TASK_DEPTH:
        raise TaskDomainError(
            f"任务层级不能超过 {MAX_TASK_DEPTH} 层",
            code="TASK_DEPTH_EXCEEDED",
            status=400,
        )


def validate_task_node_parent(
    node: TaskTreeNode | None,
    parent_node: TaskTreeNode | None,
    *,
    category: TaskCategory | None = None,
    task_id: int | None = None,
    destination_namespace: tuple[str, int | None, str] | None = None,
) -> None:
    """Validate one occurrence in the mixed text/task structure tree."""
    moving_task_id = int(node.task_id) if node is not None else int(task_id or 0)
    if not moving_task_id:
        raise TaskDomainError("任务节点缺少任务", code="TASK_NOT_FOUND", status=404)

    if destination_namespace is None:
        destination_namespace = (
            task_node_tree_namespace(parent_node)
            if parent_node is not None
            else category_tree_namespace(category)
            if category is not None
            else task_node_tree_namespace(node)
        )
    if destination_namespace is None:
        raise TaskDomainError("任务树归属无效", code="INVALID_TREE_SCOPE")
    categories, nodes = _active_structure_maps()
    destination_ref = (
        ("node", int(parent_node.pk))
        if parent_node is not None
        else ("category", int(category.pk))
        if category is not None
        else None
    )
    moving_ref = ("node", int(node.pk)) if node is not None else None
    parent_chain_depth, _ = _mixed_ancestor_depth(
        destination_ref,
        categories,
        nodes,
        namespace=destination_namespace,
        forbidden_ref=moving_ref,
    )
    if node is None:
        return
    subtree_height, _ = _mixed_subtree_height(
        moving_ref,
        categories,
        nodes,
    )
    if parent_chain_depth + subtree_height > MAX_TASK_DEPTH:
        raise TaskDomainError(
            f"任务层级不能超过 {MAX_TASK_DEPTH} 层",
            code="TASK_DEPTH_EXCEEDED",
        )


def normalize_origin_scope(value) -> str:
    normalized = text(value).lower()
    aliases = {
        "company": TaskItem.ORIGIN_COMPANY, "公司": TaskItem.ORIGIN_COMPANY,
        "department": TaskItem.ORIGIN_DEPARTMENT, "应用部门": TaskItem.ORIGIN_DEPARTMENT,
        "person": TaskItem.ORIGIN_PERSON, "employee": TaskItem.ORIGIN_PERSON,
        "user": TaskItem.ORIGIN_PERSON, "个人": TaskItem.ORIGIN_PERSON,
    }
    scope = aliases.get(normalized)
    if not scope:
        raise TaskDomainError("发送范围必须是公司、部门或个人", code="INVALID_ORIGIN_SCOPE")
    return scope


def employee_directory_maps(employees: Iterable[dict]) -> tuple[dict[str, dict], dict[str, str]]:
    by_id: dict[str, dict] = {}
    for row in employees:
        if not isinstance(row, dict):
            continue
        user_id = identity(row.get("userId") or row.get("user_id") or row.get("id"))
        if not user_id:
            continue
        status = text(row.get("status")).lower()
        account_status = text(row.get("accountStatus") or row.get("account_status")).lower()
        if status not in {"active", "在职"} or account_status not in {"enabled", "启用"}:
            continue
        by_id[user_id] = row
    names = {
        user_id: text(row.get("name") or row.get("rawName") or user_id, maximum=255)
        for user_id, row in by_id.items()
    }
    return by_id, names


def normalize_assignees(values, *, employees: Iterable[dict]) -> list[dict]:
    """Resolve an ordered, de-duplicated assignee list against Auth."""
    if values in (None, ""):
        values = []
    if not isinstance(values, list):
        raise TaskDomainError("负责人必须是数组", code="INVALID_ASSIGNEE")
    if len(values) > MAX_ASSIGNEES:
        raise TaskDomainError(
            f"负责人不能超过 {MAX_ASSIGNEES} 人",
            code="ASSIGNEE_LIMIT",
        )

    employee_by_id, employee_names = employee_directory_maps(employees)
    normalized = []
    seen = set()
    for value in values:
        if isinstance(value, dict):
            raw_value = (
                value.get("id")
                or value.get("userId")
                or value.get("user_id")
                or value.get("assigneeUserId")
            )
        elif isinstance(value, bool) or not isinstance(value, (str, int)):
            raise TaskDomainError("负责人格式错误", code="INVALID_ASSIGNEE")
        else:
            raw_value = value
        user_id = str(raw_value if raw_value is not None else "").strip()
        if (
            not user_id
            or len(user_id) > MAX_ID_LENGTH
            or user_id not in employee_by_id
        ):
            raise TaskDomainError(
                "负责人不存在、已离职或账号已停用",
                code="ASSIGNEE_NOT_FOUND",
            )
        if user_id in seen:
            continue
        seen.add(user_id)
        normalized.append({"id": user_id, "name": employee_names[user_id]})
    return normalized


def normalize_assignee(value, *, employees: Iterable[dict]) -> tuple[str, str]:
    """Compatibility wrapper for the original single-assignee contract."""
    normalized = normalize_assignees(
        [] if value in (None, "") else [value],
        employees=employees,
    )
    if not normalized:
        return "", ""
    return normalized[0]["id"], normalized[0]["name"]


def normalize_recipients(
    raw_recipients,
    *,
    employees: Iterable[dict],
    origin_scope: str,
    origin_department: TaskDepartment | None,
) -> list[dict]:
    from .department_usage import business_departments
    if not isinstance(raw_recipients, list) or not raw_recipients:
        raise TaskDomainError("请至少选择一个发送对象", code="RECIPIENT_REQUIRED")
    if len(raw_recipients) > MAX_RECIPIENTS:
        raise TaskDomainError(
            f"发送对象不能超过 {MAX_RECIPIENTS} 个",
            code="RECIPIENT_LIMIT",
            status=400,
        )
    employee_by_id, employee_names = employee_directory_maps(employees)
    normalized: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for index, raw in enumerate(raw_recipients):
        if not isinstance(raw, dict):
            raise TaskDomainError(f"第{index + 1}个发送对象格式错误", code="INVALID_RECIPIENT")
        recipient_type = text(raw.get("type") or raw.get("recipientType") or raw.get("scopeType")).lower()
        if recipient_type in {"person", "employee", "user"}:
            recipient_type = TaskRecipient.TYPE_EMPLOYEE
        elif recipient_type in {"department", "dept"}:
            recipient_type = TaskRecipient.TYPE_DEPARTMENT
        else:
            raise TaskDomainError("发送对象类型无效", code="INVALID_RECIPIENT")
        raw_target_id = str(raw.get("id") or raw.get("targetId") or raw.get("userId") or raw.get("departmentId") or "").strip()
        if len(raw_target_id) > 64:
            raise TaskDomainError("发送对象ID过长", code="INVALID_RECIPIENT")
        target_id = raw_target_id
        if not target_id:
            raise TaskDomainError("发送对象缺少ID", code="INVALID_RECIPIENT")
        if recipient_type == TaskRecipient.TYPE_DEPARTMENT:
            if origin_scope == TaskItem.ORIGIN_PERSON:
                raise TaskDomainError("个人任务只能发送给具体人员", code="INVALID_RECIPIENT")
            if origin_scope == TaskItem.ORIGIN_DEPARTMENT:
                # A department acts as the sender for its own dispatches, but
                # the next hand-off is always to named people.  Allowing a
                # department recipient here would blur ownership and make a
                # department task recursively fan out to unrelated teams;
                # company-origin tasks remain the only source that can target
                # a whole department.
                raise TaskDomainError("部门任务只能发送给具体人员", code="INVALID_RECIPIENT")
            try:
                department = business_departments().get(pk=int(target_id))
            except (TaskDepartment.DoesNotExist, TypeError, ValueError):
                raise TaskDomainError("发送对象部门不存在或已停用", code="RECIPIENT_NOT_FOUND", status=400) from None
            # Canonicalize numeric department IDs before de-duplicating, so
            # equivalent values such as ``1`` and ``01`` cannot hit the
            # database uniqueness constraint later in the transaction.
            target_id = str(department.pk)
            key = (recipient_type, target_id)
            if key in seen:
                continue
            seen.add(key)
            normalized.append({
                "type": recipient_type,
                "id": str(department.pk),
                "name": department.name,
                "department": department,
            })
            continue
        key = (recipient_type, target_id)
        if key in seen:
            continue
        seen.add(key)
        if target_id not in employee_by_id:
            raise TaskDomainError("发送对象人员不存在、已离职或账号已停用", code="RECIPIENT_NOT_FOUND", status=400)
        normalized.append({
            "type": recipient_type,
            "id": target_id,
            "name": employee_names[target_id],
            "department": None,
        })
    if not normalized:
        raise TaskDomainError("请至少选择一个有效发送对象", code="RECIPIENT_REQUIRED")
    return normalized


def normalize_content(value, *, required: bool = True) -> str:
    content = text(value)
    if required and not content:
        raise TaskDomainError("任务内容不能为空", code="CONTENT_REQUIRED")
    return content


def normalize_task_date(
    value,
    *,
    label: str = "日期",
    code: str = "INVALID_TASK_DATE",
) -> date | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise TaskDomainError(
            f"{label}格式应为 YYYY-MM-DD",
            code=code,
        )
    normalized = value.strip()
    if not normalized:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", normalized) is None:
        raise TaskDomainError(
            f"{label}格式应为 YYYY-MM-DD",
            code=code,
        )
    try:
        return date.fromisoformat(normalized)
    except ValueError:
        raise TaskDomainError(
            f"{label}格式应为 YYYY-MM-DD",
            code=code,
        ) from None


def normalize_planning_horizon(value) -> str:
    if value not in (TaskItem.PLANNING_HORIZON_SHORT, TaskItem.PLANNING_HORIZON_LONG):
        raise TaskDomainError("任务类型必须是短期或长期", code="INVALID_PLANNING_HORIZON")
    return value


def bump_workspace_revision(workspace: TaskWorkspace, *, actor_id: str = "") -> str:
    workspace.revision = max(1, int(workspace.revision or 1)) + 1
    if actor_id:
        workspace.updated_by = actor_id
    workspace.save(update_fields=["revision", "updated_by", "updated_at"])
    return str(workspace.revision)
