"""Resolve business posts from direct assignments and current organization scopes."""
from ..models import AppBusinessRoleAssignment, AppPermissionRule
from ..org_client import get_auth_organization_snapshot, get_auth_user_department_scope
from ..permissions import BUSINESS_PERMISSION_CODES, _employee_directory


def configured_user_roles(user_id, authenticated_roles=()):
    user_id = str(user_id or "").strip()
    if not user_id:
        return set()
    roles = set(authenticated_roles) | set(
        AppBusinessRoleAssignment.objects.filter(employee_id=user_id).values_list("role", flat=True)
    )
    rules = list(AppPermissionRule.objects.filter(permission__in=BUSINESS_PERMISSION_CODES))
    scope = None
    for role in BUSINESS_PERMISSION_CODES:
        sources = [rule for rule in rules if rule.permission == role]
        if any(rule.scope_type == "excludedEmployee" and rule.target_id == user_id for rule in sources):
            roles.discard(role)
            continue
        if any(rule.scope_type == "employee" and rule.target_id == user_id for rule in sources):
            roles.add(role)
        department_rules = [rule for rule in sources if rule.scope_type in {"department", "departmentSub"}]
        if role in roles or not department_rules:
            continue
        if scope is None:
            scope = get_auth_user_department_scope(user_id)
        if any(rule.target_id in scope["directDepartmentIds" if rule.scope_type == "department" else "ancestorDepartmentIds"]
               for rule in department_rules):
            roles.add(role)
    return roles


def business_role_member_ids(role, *, organization_snapshot=None):
    """Resolve a picker once per directory snapshot rather than querying each user."""
    rules = list(AppPermissionRule.objects.filter(permission=role)) if role in BUSINESS_PERMISSION_CODES else []
    members = set(AppBusinessRoleAssignment.objects.filter(role=role).values_list("employee_id", flat=True))
    members.update(rule.target_id for rule in rules if rule.scope_type == "employee")
    excluded = {rule.target_id for rule in rules if rule.scope_type == "excludedEmployee"}
    department_rules = [rule for rule in rules if rule.scope_type in {"department", "departmentSub"}]
    if department_rules:
        departments, employees, _revision = organization_snapshot if organization_snapshot is not None else get_auth_organization_snapshot()
        parents = {str(row.get("deptId") or row.get("id")): str(row.get("parentDeptId") or "") for row in departments}
        for user_id, employee in _employee_directory(employees).items():
            direct = {str(row.get("deptId") or row.get("id")) for row in employee.get("departments", [])}
            ancestors = set(direct)
            pending = list(direct)
            while pending:
                parent = parents.get(pending.pop())
                if parent and parent not in ancestors:
                    ancestors.add(parent)
                    pending.append(parent)
            if any(rule.target_id in (direct if rule.scope_type == "department" else ancestors) for rule in department_rules):
                members.add(user_id)
    return members - excluded
