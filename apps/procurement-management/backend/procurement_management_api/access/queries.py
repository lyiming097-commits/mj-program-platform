"""One live Auth organization snapshot per request; no role inheritance from other Apps."""

from dataclasses import dataclass
from functools import cached_property
from ..org_client import get_auth_organization_snapshot
from ..permissions import _employee_directory
from ..models import AppPermissionRule
from ..shared.authentication import raw_request
from ..shared.errors import require
from .models import BusinessRoleRule


def department_scope(employee, departments):
    direct = {str(x) for x in employee.get("departmentIds", [])}
    direct.update(
        str(x.get("deptId") or x.get("id")) for x in employee.get("departments", [])
    )
    parents = {
        str(x.get("deptId") or x.get("id")): str(x.get("parentDeptId") or "")
        for x in departments
    }
    ancestors = set(direct)
    for dept in direct:
        visited = set()
        while dept and dept not in visited:
            visited.add(dept)
            ancestors.add(dept)
            dept = parents.get(dept, "")
    return direct, ancestors


def _granted(user_id, employee, departments, rules):
    direct, ancestors = department_scope(employee, departments)
    rules = list(rules)
    if any(rule.scope_type == "excludedEmployee" and rule.target_id == user_id for rule in rules):
        return False
    return any(
        rule.scope_type == "employee" and rule.target_id == user_id
        or rule.scope_type == "department" and rule.target_id in direct
        or rule.scope_type == "departmentSub" and rule.target_id in ancestors
        for rule in rules
    )


def roles_for(user_id, departments, employees, rules=None, admin_rules=None):
    employee = _employee_directory(employees).get(user_id)
    if employee is None:
        return frozenset()
    roles = set()
    if _granted(user_id, employee, departments,
                admin_rules if admin_rules is not None else AppPermissionRule.objects.filter(permission="admin")):
        roles.add("admin")
    business_rules = list(rules if rules is not None else BusinessRoleRule.objects.all())
    for role in ("supervisor", "purchaser", "finance"):
        if _granted(user_id, employee, departments, [rule for rule in business_rules if rule.role == role]):
            roles.add(role)
    return frozenset(roles)


@dataclass
class AccessContext:
    user_id: str
    actor_user_id: str
    is_proxy: bool
    is_system_admin: bool
    roles: frozenset
    departments: list
    employees: list
    org_revision: int

    @property
    def can_use_business(self):
        return bool(self.roles.intersection({"admin", "supervisor", "purchaser"}))

    @property
    def can_approve(self):
        return bool(self.roles.intersection({"admin", "supervisor"}))

    @property
    def can_view_all_reserves(self):
        return bool(self.roles.intersection({"admin", "supervisor"}))

    def require_approve(self):
        require(self.can_approve, "需要应用管理员或采购主管审批权限", code="APPROVAL_REQUIRED", status=403)

    @property
    def can_use_finance(self):
        return self.is_system_admin or "finance" in self.roles

    @property
    def can_read_settlement(self):
        return self.can_use_business or self.can_use_finance

    def require_finance(self):
        require(self.can_use_finance, "需要独立财务岗位权限", code="FINANCE_REQUIRED", status=403)

    def require_settlement(self):
        require(self.can_read_settlement, "需要采购或财务岗位权限", code="ROLE_REQUIRED", status=403)

    @property
    def can_manage_settings(self):
        return "admin" in self.roles

    def require_business(self):
        require(self.can_use_business, "需要采购应用权限", code="ROLE_REQUIRED", status=403)

    @cached_property
    def admin_rules(self):
        return list(AppPermissionRule.objects.filter(permission="admin"))

    @cached_property
    def business_rules(self):
        return list(BusinessRoleRule.objects.all())

    def employee_roles(self, user_id, rules=None):
        if user_id == self.user_id:
            return self.roles
        return roles_for(user_id, self.departments, self.employees,
                         self.business_rules if rules is None else rules, self.admin_rules)

    def employee(self, user_id, *, business=False, approval=False):
        row = _employee_directory(self.employees).get(user_id)
        require(row is not None, "人员不存在、已离职或账号已停用")
        if approval:
            require(bool(self.employee_roles(user_id).intersection({"admin", "supervisor"})),
                    "指定审批人需要应用管理员或采购主管权限")
        if business:
            require(
                bool(self.employee_roles(user_id).intersection({"admin", "supervisor", "purchaser"})),
                "指定人员没有采购应用权限",
            )
        return row


def context(request):
    source = raw_request(request)
    if not hasattr(source, "_procurement_context"):
        user_id = str(getattr(source, "auth_user_id", "") or "")
        require(user_id, "请登录", code="UNAUTHENTICATED", status=401)
        # Auth already resolves this capability for the effective user, including
        # proxy sessions. Never infer it from directory flags or the actor.
        system_admin = getattr(source, "auth_can_use_system_admin", False) is True
        departments, employees, revision = get_auth_organization_snapshot()
        require(
            system_admin or user_id in _employee_directory(employees),
            "有效身份已停用或不在 Auth 目录中",
            code="INACTIVE_USER",
            status=403,
        )
        source._procurement_context = AccessContext(
            user_id,
            str(getattr(source, "auth_actor_user_id", "") or user_id),
            bool(getattr(source, "auth_is_proxy", False)),
            system_admin,
            frozenset({"admin"}) if system_admin else roles_for(user_id, departments, employees),
            departments,
            employees,
            revision,
        )
    return source._procurement_context


def require_admin(request):
    require(
        context(request).can_manage_settings,
        "需要应用管理员权限",
        code="APP_ADMIN_REQUIRED",
        status=403,
    )
