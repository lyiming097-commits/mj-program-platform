from __future__ import annotations

from typing import Iterable

from django.db import transaction
from django.db.models import Q

from .models import AppPermissionRule
from ..shared.integrations.org_client import (
    AuthOrgClientError,
    get_auth_user_department_scope,
    get_auth_user_management_scope,
)


APP_PERMISSION_ADMIN = AppPermissionRule.PERMISSION_ADMIN
APP_PERMISSION_PROJECT_ADMIN = AppPermissionRule.PERMISSION_PROJECT_ADMIN
APP_ROLE_PROJECT_PARTICIPANT = "project_participant"
APP_ROLE_CODES = (
    APP_PERMISSION_ADMIN,
    APP_PERMISSION_PROJECT_ADMIN,
)
APP_SESSION_ROLE_CODES = (*APP_ROLE_CODES, APP_ROLE_PROJECT_PARTICIPANT)
APP_PERMISSION_LABELS = {
    APP_PERMISSION_ADMIN: "总管理",
    APP_PERMISSION_PROJECT_ADMIN: "项目管理",
    APP_ROLE_PROJECT_PARTICIPANT: "项目参与者",
}
APP_PERMISSION_CODES = {APP_PERMISSION_ADMIN, *AppPermissionRule.PERMISSION_CODES}

APP_CAPABILITY_BUSINESS_ACCESS = "business.access"
APP_CAPABILITY_PERMISSION_MANAGE = "permission.manage"
APP_CAPABILITY_CONFIGURATION_MANAGE = "configuration.manage"
APP_CAPABILITY_AUDIT_VIEW = "audit.view"
APP_CAPABILITY_REQUIREMENT_CREATE = "requirement.create"
APP_CAPABILITY_PROJECT_EDIT_PARTICIPATING = "project.edit.participating"
APP_CAPABILITY_REQUIREMENT_EDIT_SCOPED = "requirement.edit.scoped"
APP_CAPABILITY_TASK_EDIT_SCOPED = "task.edit.scoped"
APP_CAPABILITY_ATTACHMENT_MANAGE_SCOPED = "attachment.manage.scoped"
APP_CAPABILITY_PROJECT_PARTICIPANT_MANAGE = "project.participant.manage"
APP_CAPABILITY_DIRECTORY_REFRESH = "directory.refresh"

BUSINESS_READ_CAPABILITIES = {
    APP_CAPABILITY_BUSINESS_ACCESS,
    "requirement.view",
    "project.view",
    "task.view",
    "template.view",
    "version.view",
    "directory.view",
}
BUSINESS_MANAGE_CAPABILITIES = {
    "personnel.manage",
    APP_CAPABILITY_REQUIREMENT_CREATE,
    "requirement.edit",
    "requirement.review",
    "requirement.convert",
    "project.edit",
    "project.advance",
    "project.rollback",
    "project.pause",
    "task.edit",
    "task.assign",
    "template.manage",
    "version.manage",
    APP_CAPABILITY_DIRECTORY_REFRESH,
}
BUSINESS_MANAGE_CAPABILITIES.add(APP_CAPABILITY_PROJECT_PARTICIPANT_MANAGE)
APP_ROLE_CAPABILITIES = {
    APP_PERMISSION_ADMIN: BUSINESS_READ_CAPABILITIES | BUSINESS_MANAGE_CAPABILITIES | {
        APP_CAPABILITY_PERMISSION_MANAGE,
        APP_CAPABILITY_CONFIGURATION_MANAGE,
        APP_CAPABILITY_AUDIT_VIEW,
    },
    APP_PERMISSION_PROJECT_ADMIN: BUSINESS_READ_CAPABILITIES | BUSINESS_MANAGE_CAPABILITIES,
}
PROJECT_PARTICIPANT_CAPABILITIES = {
    APP_CAPABILITY_BUSINESS_ACCESS,
    "requirement.view",
    "project.view",
    "task.view",
    "version.view",
    "directory.view",
    APP_CAPABILITY_DIRECTORY_REFRESH,
    APP_CAPABILITY_PROJECT_EDIT_PARTICIPATING,
    APP_CAPABILITY_REQUIREMENT_EDIT_SCOPED,
    APP_CAPABILITY_TASK_EDIT_SCOPED,
    APP_CAPABILITY_ATTACHMENT_MANAGE_SCOPED,
}
APP_SCOPE_DEPARTMENT = AppPermissionRule.SCOPE_DEPARTMENT
APP_SCOPE_DEPARTMENT_WITH_SUB = AppPermissionRule.SCOPE_DEPARTMENT_WITH_SUB
APP_SCOPE_EMPLOYEE = AppPermissionRule.SCOPE_EMPLOYEE
APP_SCOPE_EXCLUDED_EMPLOYEE = AppPermissionRule.SCOPE_EXCLUDED_EMPLOYEE
APP_SCOPE_LABELS = {
    APP_SCOPE_DEPARTMENT: "部门",
    APP_SCOPE_DEPARTMENT_WITH_SUB: "部门及下级",
    APP_SCOPE_EMPLOYEE: "成员",
    APP_SCOPE_EXCLUDED_EMPLOYEE: "排除成员",
}
APP_PERMISSION_SCOPES = {
    APP_SCOPE_DEPARTMENT,
    APP_SCOPE_DEPARTMENT_WITH_SUB,
    APP_SCOPE_EMPLOYEE,
    APP_SCOPE_EXCLUDED_EMPLOYEE,
}

MAX_PERMISSION_RULES = 2000
MAX_TARGET_ID_LENGTH = 64
MAX_TARGET_NAME_LENGTH = 255
MAX_ACTOR_ID_LENGTH = 64
MAX_SORT_ORDER = 2_147_483_647


def _text(value) -> str:
    return str(value or "").strip()


def _normalize_sort_order(value, fallback: int) -> int:
    if value is None or value == "":
        return fallback
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("权限排序值必须是整数") from exc
    if parsed < 0 or parsed > MAX_SORT_ORDER:
        raise ValueError(f"权限排序值必须在 0 到 {MAX_SORT_ORDER} 之间")
    return parsed


def _normalize_permission_items(items: Iterable[dict]) -> list[dict]:
    if not isinstance(items, list):
        raise ValueError("权限数据格式错误")
    if len(items) > MAX_PERMISSION_RULES:
        raise ValueError(f"权限规则不能超过 {MAX_PERMISSION_RULES} 条")

    normalized: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError(f"第{index + 1}条权限规则格式错误")
        permission = _text(item.get("permissionCode") or item.get("permission"))
        scope_type = _text(item.get("scopeType") or item.get("scope_type"))
        target_id = _text(item.get("targetId") or item.get("target_id"))
        submitted_name = _text(item.get("targetName") or item.get("target_name"))

        if permission not in APP_PERMISSION_CODES:
            raise ValueError(f"第{index + 1}条权限规则的权限类型无效")
        if scope_type not in APP_PERMISSION_SCOPES:
            raise ValueError(f"第{index + 1}条权限规则的范围类型无效")
        if not target_id:
            raise ValueError(f"第{index + 1}条权限规则缺少目标")
        if len(target_id) > MAX_TARGET_ID_LENGTH:
            raise ValueError(f"第{index + 1}条权限规则的目标ID过长")
        if len(submitted_name) > MAX_TARGET_NAME_LENGTH:
            raise ValueError(f"第{index + 1}条权限规则的目标名称过长")

        key = (permission, scope_type, target_id)
        if key in seen:
            raise ValueError(f"第{index + 1}条权限规则重复")
        seen.add(key)
        normalized.append({
            "permission_code": permission,
            "scope_type": scope_type,
            "target_id": target_id,
            "target_name_snapshot": submitted_name,
            "sort_order": _normalize_sort_order(
                item.get("sortOrder") if item.get("sortOrder") is not None else item.get("sort_order"),
                index,
            ),
        })
    return normalized


def _department_directory(departments: Iterable[dict]) -> dict[str, dict]:
    result: dict[str, dict] = {}
    for row in departments:
        if not isinstance(row, dict):
            continue
        target_id = _text(row.get("deptId") or row.get("id"))
        if target_id:
            result[target_id] = row
    return result


def _employee_is_active(employee: dict) -> bool:
    status = _text(employee.get("status")).lower()
    account_status = _text(employee.get("accountStatus") or employee.get("account_status")).lower()
    return status in {"active", "在职"} and account_status in {"enabled", "启用"}


def _employee_directory(employees: Iterable[dict]) -> dict[str, dict]:
    result: dict[str, dict] = {}
    for row in employees:
        if not isinstance(row, dict) or not _employee_is_active(row):
            continue
        target_id = _text(row.get("userId") or row.get("id"))
        if target_id:
            result[target_id] = row
    return result


def _canonical_name(row: dict, *, fallback: str) -> str:
    name = _text(row.get("rawName") or row.get("name")) or fallback
    if len(name) > MAX_TARGET_NAME_LENGTH:
        raise ValueError(f"组织架构目标名称过长：{fallback}")
    return name


def _validate_permission_targets(
    items: list[dict],
    *,
    departments: Iterable[dict],
    employees: Iterable[dict],
) -> None:
    department_by_id = _department_directory(departments)
    employee_by_id = _employee_directory(employees)

    for item in items:
        target_id = item["target_id"]
        if item["scope_type"] in {APP_SCOPE_DEPARTMENT, APP_SCOPE_DEPARTMENT_WITH_SUB}:
            try:
                int(target_id)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"权限部门ID不合法：{target_id}") from exc
            department = department_by_id.get(target_id)
            if department is None:
                raise ValueError(f"权限部门不存在：{target_id}")
            item["target_name_snapshot"] = _canonical_name(department, fallback=target_id)
            continue

        employee = employee_by_id.get(target_id)
        if employee is None:
            raise ValueError(f"权限人员不存在、已离职或账号已停用：{target_id}")
        item["target_name_snapshot"] = _canonical_name(employee, fallback=target_id)


def serialize_app_permission_rule(rule: AppPermissionRule) -> dict:
    return {
        "id": rule.id,
        # Keep the old JSON key for the current settings page while exposing the
        # explicit name used by the domain model.
        "permission": rule.permission_code,
        "permissionCode": rule.permission_code,
        "permissionLabel": APP_PERMISSION_LABELS.get(rule.permission_code, rule.permission_code),
        "scopeType": rule.scope_type,
        "scopeLabel": APP_SCOPE_LABELS.get(rule.scope_type, rule.scope_type),
        "targetId": rule.target_id,
        "targetName": rule.target_name_snapshot,
        "targetNameSnapshot": rule.target_name_snapshot,
        "sortOrder": rule.sort_order,
        "createdBy": rule.created_by_user_id,
        "createdAt": rule.created_at.isoformat() if rule.created_at else "",
        "updatedAt": rule.updated_at.isoformat() if rule.updated_at else "",
    }


def list_app_permission_rules() -> list[dict]:
    return [
        serialize_app_permission_rule(rule)
        for rule in AppPermissionRule.objects.filter(scope_type__in=APP_PERMISSION_SCOPES)
    ]


@transaction.atomic
def replace_app_permission_rules(
    items: list[dict],
    *,
    departments: Iterable[dict],
    employees: Iterable[dict],
    actor_user_id: str = "",
) -> list[dict]:
    normalized_items = _normalize_permission_items(items)
    _validate_permission_targets(
        normalized_items,
        departments=departments,
        employees=employees,
    )
    actor_user_id = _text(actor_user_id)
    if len(actor_user_id) > MAX_ACTOR_ID_LENGTH:
        raise ValueError("操作人ID过长")

    AppPermissionRule.objects.all().delete()
    AppPermissionRule.objects.bulk_create([
        AppPermissionRule(
            permission_code=item["permission_code"],
            scope_type=item["scope_type"],
            target_id=item["target_id"],
            target_name_snapshot=item["target_name_snapshot"],
            sort_order=item["sort_order"],
            created_by_user_id=actor_user_id,
        )
        for item in normalized_items
    ])
    return list_app_permission_rules()


def _roles_for_scope(
    user_id: str,
    rules: list[AppPermissionRule],
    *,
    direct_department_ids: set[str],
    ancestor_department_ids: set[str],
) -> list[str]:
    roles: list[str] = []
    for role_code in APP_ROLE_CODES:
        role_rules = [rule for rule in rules if rule.permission_code == role_code]
        if any(
            rule.scope_type == APP_SCOPE_EXCLUDED_EMPLOYEE
            and _text(rule.target_id) == user_id
            for rule in role_rules
        ):
            continue
        if any(
            (
                rule.scope_type == APP_SCOPE_EMPLOYEE
                and _text(rule.target_id) == user_id
            ) or (
                rule.scope_type == APP_SCOPE_DEPARTMENT
                and _text(rule.target_id) in direct_department_ids
            ) or (
                rule.scope_type == APP_SCOPE_DEPARTMENT_WITH_SUB
                and _text(rule.target_id) in ancestor_department_ids
            )
            for rule in role_rules
        ):
            roles.append(role_code)
    return roles


def _get_user_direct_app_roles(user_id: str) -> list[str]:
    normalized_user_id = _text(user_id)
    if not normalized_user_id:
        return []

    rules = list(
        AppPermissionRule.objects.filter(
            permission_code__in=APP_ROLE_CODES,
            scope_type__in=APP_PERMISSION_SCOPES,
        ).only("permission_code", "scope_type", "target_id")
    )
    if not rules:
        return []

    employee_rules = [
        rule
        for rule in rules
        if rule.scope_type in {APP_SCOPE_EMPLOYEE, APP_SCOPE_EXCLUDED_EMPLOYEE}
    ]
    roles = _roles_for_scope(
        normalized_user_id,
        employee_rules,
        direct_department_ids=set(),
        ancestor_department_ids=set(),
    )
    excluded_role_codes = {
        rule.permission_code
        for rule in employee_rules
        if rule.scope_type == APP_SCOPE_EXCLUDED_EMPLOYEE
        and _text(rule.target_id) == normalized_user_id
    }
    department_role_codes = {
        rule.permission_code
        for rule in rules
        if rule.scope_type in {APP_SCOPE_DEPARTMENT, APP_SCOPE_DEPARTMENT_WITH_SUB}
    }
    if not (department_role_codes - excluded_role_codes):
        return roles

    direct_department_ids: set[str] = set()
    ancestor_department_ids: set[str] = set()
    try:
        scope = get_auth_user_department_scope(normalized_user_id)
    except AuthOrgClientError:
        return [role for role in APP_ROLE_CODES if role in roles]
    direct_department_ids = scope["directDepartmentIds"]
    ancestor_department_ids = scope["ancestorDepartmentIds"]
    return _roles_for_scope(
        normalized_user_id,
        rules,
        direct_department_ids=direct_department_ids,
        ancestor_department_ids=ancestor_department_ids,
    )


def _active_task_assignments():
    from ..tasks.models import ProjectTask

    return ProjectTask.objects.filter(
        deleted_at__isnull=True,
        project__deleted_at__isnull=True,
    ).exclude(assignee_user_id="").exclude(assignee_user_id__startswith="external:").order_by()


def _participant_project_ids(user_ids: set[str]) -> set[int]:
    user_ids = {_text(user_id) for user_id in user_ids if _text(user_id) and not _text(user_id).startswith("external:")}
    if not user_ids:
        return set()
    from ..projects.models import DevelopmentProject, ProjectParticipant

    explicit_projects = set(
        ProjectParticipant.objects.filter(
            user_id__in=user_ids,
            project__deleted_at__isnull=True,
        ).values_list("project_id", flat=True)
    )
    assigned_projects = set(
        _active_task_assignments().filter(assignee_user_id__in=user_ids)
        .values_list("project_id", flat=True).distinct()
    )
    owned_projects = set(DevelopmentProject.objects.filter(
        owner_user_id__in=user_ids, deleted_at__isnull=True,
    ).values_list("pk", flat=True))
    return explicit_projects | assigned_projects | owned_projects


def _employee_department_scope(employee: dict) -> tuple[set[str], set[str]]:
    direct_ids: set[str] = set()
    ancestor_ids: set[str] = set()
    departments = (
        employee.get("departments")
        if isinstance(employee.get("departments"), list)
        else []
    )
    for department in departments:
        if not isinstance(department, dict):
            continue
        department_id = _text(department.get("deptId") or department.get("id"))
        if department_id:
            direct_ids.add(department_id)
            ancestor_ids.add(department_id)
        path = (
            department.get("departmentPath")
            if isinstance(department.get("departmentPath"), list)
            else []
        )
        for ancestor in path:
            if not isinstance(ancestor, dict):
                continue
            ancestor_id = _text(ancestor.get("deptId") or ancestor.get("id"))
            if ancestor_id:
                ancestor_ids.add(ancestor_id)
    return direct_ids, ancestor_ids


def get_user_access_context(user_id: str) -> dict:
    normalized_user_id = _text(user_id)
    direct_roles = _get_user_direct_app_roles(normalized_user_id)
    effective_app_roles = set(direct_roles)
    participant_project_ids = _participant_project_ids({normalized_user_id})
    managed_employee_user_ids: set[str] = set()
    manager_type = ""
    is_top_level_manager = False

    try:
        management_scope = get_auth_user_management_scope(normalized_user_id)
    except AuthOrgClientError:
        management_scope = None

    if management_scope:
        manager_type = _text(management_scope.get("managerType"))
        is_top_level_manager = management_scope.get("isTopLevelManager") is True
        employees = (
            management_scope.get("employees")
            if isinstance(management_scope.get("employees"), list)
            else []
        )
        if employees:
            rules = list(
                AppPermissionRule.objects.filter(
                    permission_code__in=APP_ROLE_CODES,
                    scope_type__in=APP_PERMISSION_SCOPES,
                ).only("permission_code", "scope_type", "target_id")
            )
            for employee in employees:
                employee_id = _text(employee.get("userId") or employee.get("id"))
                if not employee_id or employee_id == normalized_user_id:
                    continue
                managed_employee_user_ids.add(employee_id)
                direct_department_ids, ancestor_department_ids = _employee_department_scope(employee)
                effective_app_roles.update(_roles_for_scope(
                    employee_id,
                    rules,
                    direct_department_ids=direct_department_ids,
                    ancestor_department_ids=ancestor_department_ids,
                ))
        participant_project_ids.update(_participant_project_ids(managed_employee_user_ids))

    roles = [role for role in APP_ROLE_CODES if role in effective_app_roles]
    capabilities: set[str] = set()
    for role in roles:
        capabilities.update(APP_ROLE_CAPABILITIES.get(role, set()))

    if participant_project_ids:
        capabilities.update(PROJECT_PARTICIPANT_CAPABILITIES)
        roles.append(APP_ROLE_PROJECT_PARTICIPANT)

    return {
        "directRoles": direct_roles,
        "roles": roles,
        "capabilities": capabilities,
        "managerType": manager_type,
        "isTopLevelManager": is_top_level_manager,
        "managedEmployeeUserIds": managed_employee_user_ids,
        "participantProjectIds": participant_project_ids,
        "requirementOwnerUserIds": set(),
        "taskExecutorUserIds": set(),
    }


def get_user_app_roles(user_id: str) -> list[str]:
    return list(get_user_access_context(user_id)["roles"])


def _effective_app_role(roles: Iterable[str]) -> str:
    assigned = set(roles)
    return next((role for role in APP_SESSION_ROLE_CODES if role in assigned), "")


def user_has_role(user_id: str, role_code: str) -> bool:
    return _text(role_code) in get_user_app_roles(user_id)


def user_has_permission(user_id: str, permission_code: str) -> bool:
    normalized_permission = _text(permission_code)
    context = get_user_access_context(user_id)
    if normalized_permission in APP_PERMISSION_CODES:
        return normalized_permission in context["roles"]
    return normalized_permission in context["capabilities"]


def get_user_app_permission(user_id: str) -> str:
    return _effective_app_role(get_user_access_context(user_id)["roles"])


def get_request_access_context(request) -> dict:
    cached = getattr(request, "_dev_management_access_context", None)
    if cached is not None:
        return cached
    if getattr(request, "auth_can_use_system_admin", False) is True:
        cached = {
            "directRoles": [APP_PERMISSION_ADMIN],
            "roles": [APP_PERMISSION_ADMIN],
            "capabilities": set(APP_ROLE_CAPABILITIES[APP_PERMISSION_ADMIN]),
            "managerType": "",
            "isTopLevelManager": False,
            "managedEmployeeUserIds": set(),
            "participantProjectIds": set(),
            "requirementOwnerUserIds": set(),
            "taskExecutorUserIds": set(),
        }
    else:
        cached = get_user_access_context(getattr(request, "auth_user_id", ""))
    if getattr(request, "auth_can_use_system_admin", False) is True:
        cached["capabilities"].add(APP_CAPABILITY_AUDIT_VIEW)
    setattr(request, "_dev_management_access_context", cached)
    return cached


def get_request_app_roles(request) -> list[str]:
    return list(get_request_access_context(request)["roles"])


def get_request_app_capabilities(request) -> list[str]:
    return sorted(get_request_access_context(request)["capabilities"])


def request_has_permission(request, permission_code: str) -> bool:
    normalized_permission = _text(permission_code)
    context = get_request_access_context(request)
    if normalized_permission in APP_PERMISSION_CODES:
        return normalized_permission in context["roles"]
    return normalized_permission in context["capabilities"]


def get_request_app_permission(request) -> str:
    return _effective_app_role(get_request_access_context(request)["roles"])


def request_can_edit_project(request, project) -> bool:
    if request_has_permission(request, "project.edit"):
        return True
    try:
        project_id = int(project.pk)
    except (TypeError, ValueError):
        return False
    return project_id in get_request_access_context(request)["participantProjectIds"]


def request_can_view_project(request, project) -> bool:
    if _has_global_business_access(request):
        return True
    try:
        project_id = int(project.pk)
    except (TypeError, ValueError):
        return False
    return project_id in get_request_access_context(request)["participantProjectIds"]


def request_can_manage_project(request, project=None) -> bool:
    if request_has_permission(request, "project.edit"):
        return True
    return project is not None and request_can_edit_project(request, project)


def request_can_manage_project_participants(request, project=None) -> bool:
    return request_has_permission(request, APP_CAPABILITY_PROJECT_PARTICIPANT_MANAGE) or (
        project is not None and request_can_manage_project(request, project)
    )


def request_can_use_assignment_directory(request) -> bool:
    return request_has_permission(request, "project.edit") or bool(
        get_request_access_context(request)["participantProjectIds"]
    )


def request_requirement_access(request, requirement) -> str:
    if request_has_permission(request, "requirement.edit"):
        return "manage"
    context = get_request_access_context(request)
    cached_links = getattr(requirement, "_prefetched_objects_cache", {}).get("project_links")
    if cached_links is None:
        active_project_ids = set(requirement.project_links.filter(
            project__deleted_at__isnull=True,
        ).values_list("project_id", flat=True))
    else:
        active_project_ids = {
            link.project_id
            for link in cached_links
            if getattr(link.project, "deleted_at", None) is None
        }
    if active_project_ids and active_project_ids.issubset(context["participantProjectIds"]):
        return "content"
    return "read"


def request_software_defect_access(request, defect) -> str:
    if request_has_permission(request, "requirement.edit"):
        return "manage"
    context = get_request_access_context(request)
    cached_links = getattr(defect, "_prefetched_objects_cache", {}).get("project_links")
    if cached_links is None:
        active_project_ids = set(defect.project_links.filter(
            project__deleted_at__isnull=True,
        ).values_list("project_id", flat=True))
    else:
        active_project_ids = {
            link.project_id
            for link in cached_links
            if getattr(link.project, "deleted_at", None) is None
        }
    if active_project_ids and active_project_ids.issubset(context["participantProjectIds"]):
        return "content"
    return "read"


def request_can_view_requirement(request, requirement) -> bool:
    if _has_global_business_access(request) or request_has_permission(request, "requirement.edit"):
        return True
    context = get_request_access_context(request)
    cached_links = getattr(requirement, "_prefetched_objects_cache", {}).get("project_links")
    if cached_links is None:
        return requirement.project_links.filter(
            project_id__in=context["participantProjectIds"],
            project__deleted_at__isnull=True,
        ).exists()
    return any(
        link.project_id in context["participantProjectIds"]
        and getattr(link.project, "deleted_at", None) is None
        for link in cached_links
    )


def request_task_access(request, task) -> str:
    if request_has_permission(request, "task.edit"):
        return "manage"
    context = get_request_access_context(request)
    if int(task.project_id) in context["participantProjectIds"]:
        return "manage"
    return "read"


def _has_global_business_access(request) -> bool:
    return request_has_permission(request, "project.edit")


def scope_project_queryset(request, queryset):
    if _has_global_business_access(request):
        return queryset
    return queryset.filter(pk__in=get_request_access_context(request)["participantProjectIds"])


def scope_requirement_queryset(request, queryset):
    if _has_global_business_access(request) or request_has_permission(request, "requirement.edit"):
        return queryset
    project_ids = get_request_access_context(request)["participantProjectIds"]
    return queryset.filter(
        project_links__project_id__in=project_ids,
        project_links__project__deleted_at__isnull=True,
    ).distinct()


def scope_software_defect_queryset(request, queryset):
    if _has_global_business_access(request) or request_has_permission(request, "requirement.edit"):
        return queryset
    project_ids = get_request_access_context(request)["participantProjectIds"]
    return queryset.filter(
        project_links__project_id__in=project_ids,
        project_links__project__deleted_at__isnull=True,
    ).distinct()


def scope_task_queryset(request, queryset):
    if _has_global_business_access(request):
        return queryset
    return queryset.filter(project_id__in=get_request_access_context(request)["participantProjectIds"])


def get_request_version_product_ids(request) -> set[int]:
    if _has_global_business_access(request):
        return set()
    from ..projects.models import DevelopmentProject, ProjectProduct

    project_ids = get_request_access_context(request)["participantProjectIds"]
    product_ids = set(DevelopmentProject.objects.filter(
        pk__in=project_ids,
        deleted_at__isnull=True,
        product_archive_id__isnull=False,
    ).values_list("product_archive_id", flat=True))
    product_ids.update(ProjectProduct.objects.filter(
        project_id__in=project_ids, project__deleted_at__isnull=True, product_source="archive",
    ).values_list("product_archive_id", flat=True))
    return product_ids


def get_request_version_custom_product_ids(request) -> set[int]:
    if _has_global_business_access(request):
        return set()
    from ..projects.models import DevelopmentProject, ProjectProduct

    project_ids = get_request_access_context(request)["participantProjectIds"]
    product_ids = set(DevelopmentProject.objects.filter(
        pk__in=project_ids,
        deleted_at__isnull=True,
        product_source="custom",
        custom_product_id__isnull=False,
    ).values_list("custom_product_id", flat=True))
    product_ids.update(ProjectProduct.objects.filter(
        project_id__in=project_ids, project__deleted_at__isnull=True, product_source="custom",
    ).values_list("custom_product_id", flat=True))
    return product_ids


def get_request_catalog_product_ids(request) -> set[int] | None:
    from ..versions.main_access import has_main_access
    if has_main_access(request):
        return None
    if _has_global_business_access(request):
        return None
    from ..projects.models import DevelopmentProject
    from ..requirements.models import DevelopmentRequirement

    project_ids = get_request_access_context(request)["participantProjectIds"]
    product_ids = get_request_version_product_ids(request)
    product_ids.update(DevelopmentRequirement.objects.filter(
        deleted_at__isnull=True,
        product_archive_id__isnull=False,
        project_links__project_id__in=project_ids,
        project_links__project__deleted_at__isnull=True,
    ).values_list("product_archive_id", flat=True))
    return product_ids


def _legacy_scope_version_branch_queryset(request, queryset):
    try:
        allowed = request_has_permission(request, "version.view")
    except AuthOrgClientError:
        allowed = False
    if not allowed:
        return queryset.none()
    if _has_global_business_access(request):
        return queryset
    return queryset.filter(
        Q(
            product_source="archive",
            product_archive_id__in=get_request_version_product_ids(request),
        )
        | Q(
            product_source="custom",
            custom_product_id__in=get_request_version_custom_product_ids(request),
        )
    )


def _legacy_scope_version_queryset(request, queryset):
    try:
        allowed = request_has_permission(request, "version.view")
    except AuthOrgClientError:
        allowed = False
    if not allowed:
        return queryset.none()
    if _has_global_business_access(request):
        return queryset
    return queryset.filter(
        Q(
            branch__product_source="archive",
            branch__product_archive_id__in=get_request_version_product_ids(request),
        )
        | Q(
            branch__product_source="custom",
            branch__custom_product_id__in=get_request_version_custom_product_ids(request),
        )
    )


def visible_employee_user_ids(request) -> set[str] | None:
    if _has_global_business_access(request):
        return None
    from ..projects.models import ProjectParticipant

    project_ids = get_request_access_context(request)["participantProjectIds"]
    explicit_user_ids = set(ProjectParticipant.objects.filter(
        project_id__in=project_ids,
        project__deleted_at__isnull=True,
    ).values_list("user_id", flat=True))
    assigned_user_ids = set(
        _active_task_assignments().filter(project_id__in=project_ids)
        .values_list("assignee_user_id", flat=True).distinct()
    )
    return explicit_user_ids | assigned_user_ids


def scope_version_branch_queryset(request, queryset):
    from ..versions.main_access import scope_branches
    return scope_branches(request, queryset, lambda items: _legacy_scope_version_branch_queryset(request, items))


def scope_version_queryset(request, queryset):
    from ..versions.main_access import scope_versions
    return scope_versions(request, queryset, lambda items: _legacy_scope_version_queryset(request, items))


def _legacy_scope_attachment_queryset(request, queryset):
    if _has_global_business_access(request):
        return queryset
    from django.db.models import Q

    context = get_request_access_context(request)
    project_ids = context["participantProjectIds"]
    product_ids = get_request_version_product_ids(request)
    custom_product_ids = get_request_version_custom_product_ids(request)
    user_id = _text(getattr(request, "auth_user_id", ""))
    return queryset.filter(
        Q(
            requirement_links__requirement__project_links__project_id__in=project_ids,
            requirement_links__requirement__project_links__project__deleted_at__isnull=True,
        )
        | Q(
            software_defect_links__software_defect__project_links__project_id__in=project_ids,
            software_defect_links__software_defect__project_links__project__deleted_at__isnull=True,
        )
        | Q(task_links__task__project_id__in=project_ids)
        | Q(stage_output_links__stage_output__project_stage__project_id__in=project_ids)
        | Q(weekly_report_links__report__project_id__in=project_ids, weekly_report_links__report__project__deleted_at__isnull=True, weekly_report_links__report__submitted_at__isnull=False)
        | Q(version_links__version_log__branch__product_archive_id__in=product_ids)
        | Q(version_links__version_log__branch__custom_product_id__in=custom_product_ids)
        | Q(
            uploaded_by_user_id=user_id,
            requirement_links__isnull=True,
            software_defect_links__isnull=True,
            task_links__isnull=True,
            stage_output_links__isnull=True,
            version_links__isnull=True,
            development_material_links__isnull=True,
            weekly_report_links__isnull=True,
        )
    ).distinct()


def scope_attachment_queryset(request, queryset):
    from ..versions.main_access import branch_kinds, main_access, attachment_kinds
    kinds = branch_kinds(request)
    access = main_access(request)
    blocked = [identity for identity, kind in kinds.items() if kind and not access.get(kind, {}).get("read", False)]
    allowed = [identity for identity, kind in kinds.items() if kind and access.get(kind, {}).get("read", False)]
    try:
        legacy = _legacy_scope_attachment_queryset(request, queryset)
    except AuthOrgClientError:
        legacy = queryset.none()
    from ..development_materials.services import allowed as materials_allowed
    can_read_materials = materials_allowed(request)
    if not can_read_materials:
        legacy = legacy.exclude(development_material_links__isnull=False)
    material_scope = Q(development_material_links__isnull=False, development_material_links__workspace__deleted_at__isnull=True, development_material_links__folder__deleted_at__isnull=True) if can_read_materials else Q(pk__in=[])
    protected = attachment_kinds(request)
    blocked_files = [identity for identity, keys in protected.items() if any(not access.get(key, {}).get("read", False) for key in keys)]
    allowed_files = [identity for identity, keys in protected.items() if keys and all(access.get(key, {}).get("read", False) for key in keys)]
    result = queryset.filter(
        Q(pk__in=legacy.values("pk")) | Q(version_links__version_log__branch_id__in=allowed,
                                         version_links__version_log__deleted_at__isnull=True,
                                         version_links__version_log__branch__deleted_at__isnull=True,
                                         version_links__retention_deleted_at__isnull=True)
        | material_scope | Q(pk__in=allowed_files)
    ).exclude(version_links__version_log__branch_id__in=blocked).exclude(pk__in=blocked_files).distinct()
    from django.utils import timezone
    from ..projects.models import DevelopmentProject, ProjectWeeklyReportUpload
    from ..projects.weekly_reports import draft_owner
    permitted_projects = scope_project_queryset(request, DevelopmentProject.objects.filter(deleted_at__isnull=True))
    drafts = ProjectWeeklyReportUpload.objects.filter(project__in=permitted_projects, expires_at__gt=timezone.now(), **draft_owner(request))
    return result.filter(Q(weekly_report_upload__isnull=True) | Q(weekly_report_upload__in=drafts)).exclude(
        weekly_report_links__report__project__deleted_at__isnull=False)



def request_can_view_attachment(request, attachment) -> bool:
    from ..attachments.services import AttachmentService
    return scope_attachment_queryset(
        request,
        AttachmentService.queryset().filter(pk=attachment.pk),
    ).exists()
