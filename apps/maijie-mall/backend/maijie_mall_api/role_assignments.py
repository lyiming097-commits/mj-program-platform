from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import AppUser, Role, RoleAssignmentConfig, RoleAssignmentRule
from .org_client import AuthOrgError, organization_user


ROLE_CODES = (
    "salesperson",
    "project_manager",
    "a1_price_editor",
    "anomaly_reviewer",
    "anomaly_sales_manager", "anomaly_sales_supervisor", "anomaly_business", "anomaly_finance",
    "product_manager",
    "solution_direct_importer",
    "fallback_price_viewer", "fallback_price_maintainer",
    "admin",
)
ROLE_NOTES = {
    "a1_price_editor": "在已有项目、方案、模板和临时产品编辑权限范围内维护 A1 单价；不扩大可见范围，不授予 A0/BOM 或权限管理能力。商城管理员默认拥有。",
    "fallback_price_viewer": "可查看、搜索兜底库物料与 A1；含税 A0、含税成本由维护权限控制。",
    "fallback_price_maintainer": "可查看和增删改兜底库全部物料及价格；不授予项目价格或权限配置管理能力。",
    "anomaly_sales_manager": "可查看方案异常及全部说明，仅填写和修改销售经理栏。",
    "anomaly_sales_supervisor": "可查看方案异常及全部说明，仅填写和修改销售主管栏。",
    "anomaly_business": "可查看方案异常及全部说明，仅填写和修改商务栏。",
    "anomaly_finance": "可查看方案异常及全部说明，仅填写和修改财务栏。",
    "salesperson": "可浏览商城并使用购物车，管理本人可见的项目、方案和任务，以及自己创建的临时商品。",
    "project_manager": "包含业务员权限，可创建和维护公司方案模板及分类，确认、修改和撤销商城方案异常审核。",
    "anomaly_reviewer": "可查看全部方案异常，确认非异常、修改审核说明和撤销审核；适用于财务、商务、销售等协作人员，操作保留历史。",
    "product_manager": "包含业务员权限，可维护全部临时商品、审核商品转正，并查看正式商品的成本、供应商、采购周期和内部备注。",
    "solution_direct_importer": "在已有方案编辑权限的基础上，可使用方案 Excel 直接录入模式；直接录入的数据不会自动匹配商品。",
    "admin": "拥有商城全部权限，包括商城类目、项目删除、角色授权和审计日志管理。",
}
VALID_SCOPES = {
    RoleAssignmentRule.SCOPE_DEPARTMENT,
    RoleAssignmentRule.SCOPE_DEPARTMENT_WITH_SUB,
    RoleAssignmentRule.SCOPE_EMPLOYEE,
    RoleAssignmentRule.SCOPE_EXCLUDED_EMPLOYEE,
}


def assignment_config():
    config, _ = RoleAssignmentConfig.objects.get_or_create(key="default")
    return config


def fixed_roles():
    roles = {role.code: role for role in Role.objects.filter(code__in=ROLE_CODES, status="active")}
    return [
        {
            "id": roles[code].id,
            "code": code,
            "name": roles[code].name,
            "note": ROLE_NOTES[code],
        }
        for code in ROLE_CODES
        if code in roles
    ]


def serialize_rule(rule):
    return {
        "id": rule.id,
        "roleCode": rule.role.code,
        "scopeType": rule.scope_type,
        "targetId": rule.target_id,
        "targetName": rule.target_name,
        "sortOrder": rule.sort_order,
    }


def list_rules():
    return [serialize_rule(rule) for rule in RoleAssignmentRule.objects.select_related("role").all()]


def refresh_user_organization(user):
    if user.can_use_system_admin or not assignment_config().configured:
        return user
    if user.org_synced_at and user.org_synced_at >= timezone.now() - timedelta(seconds=60):
        return user
    try:
        employee, revision = organization_user(user.auth_user_id)
    except AuthOrgError:
        return user
    if not employee:
        direct_ids, ancestor_ids = [], []
    else:
        direct_ids, ancestor_ids = [], []
        for department in employee.get("departments") or []:
            department_id = str(department.get("deptId") or "").strip()
            if department_id:
                direct_ids.append(department_id)
            for path_item in department.get("departmentPath") or []:
                path_id = str(path_item.get("deptId") or "").strip()
                if path_id:
                    ancestor_ids.append(path_id)
        user.name = str(employee.get("name") or employee.get("rawName") or user.name)
        user.avatar_url = str(employee.get("avatarUrl") or user.avatar_url)
    user.department_ids = sorted(set(direct_ids))
    user.department_ancestor_ids = sorted(set(ancestor_ids) | set(direct_ids))
    user.org_revision = revision
    user.org_synced_at = timezone.now()
    user.save(update_fields=[
        "name", "avatar_url", "department_ids", "department_ancestor_ids",
        "org_revision", "org_synced_at", "updated_at",
    ])
    return user


def effective_role_codes(user):
    if user.can_use_system_admin:
        return ["admin"]
    if not assignment_config().configured:
        return list(user.roles.filter(status="active").values_list("code", flat=True))
    refresh_user_organization(user)
    user_id = str(user.auth_user_id)
    direct_departments = {str(value) for value in user.department_ids or []}
    ancestor_departments = {str(value) for value in user.department_ancestor_ids or []}
    rules = list(RoleAssignmentRule.objects.select_related("role").filter(role__status="active"))
    excluded = {
        rule.role.code
        for rule in rules
        if rule.scope_type == RoleAssignmentRule.SCOPE_EXCLUDED_EMPLOYEE and rule.target_id == user_id
    }
    matched = set()
    for rule in rules:
        if rule.role.code in excluded:
            continue
        if rule.scope_type == RoleAssignmentRule.SCOPE_EMPLOYEE and rule.target_id == user_id:
            matched.add(rule.role.code)
        elif rule.scope_type == RoleAssignmentRule.SCOPE_DEPARTMENT and rule.target_id in direct_departments:
            matched.add(rule.role.code)
        elif rule.scope_type == RoleAssignmentRule.SCOPE_DEPARTMENT_WITH_SUB and rule.target_id in ancestor_departments:
            matched.add(rule.role.code)
    return [code for code in ROLE_CODES if code in matched]


def normalize_rules(items, departments, employees):
    roles = {role.code: role for role in Role.objects.filter(code__in=ROLE_CODES, status="active")}
    department_by_id = {str(item.get("deptId") or "").strip(): item for item in departments}
    employee_by_id = {str(item.get("userId") or "").strip(): item for item in employees}
    normalized, seen = [], set()
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError(f"第{index + 1}条授权规则格式错误")
        role_code = str(item.get("roleCode") or item.get("role_code") or "").strip()
        scope_type = str(item.get("scopeType") or item.get("scope_type") or "").strip()
        target_id = str(item.get("targetId") or item.get("target_id") or "").strip()
        if role_code not in roles or scope_type not in VALID_SCOPES or not target_id:
            raise ValueError(f"第{index + 1}条授权规则缺少有效角色、范围或目标")
        key = (role_code, scope_type, target_id)
        if key in seen:
            raise ValueError(f"第{index + 1}条授权规则重复")
        seen.add(key)
        if scope_type in {RoleAssignmentRule.SCOPE_DEPARTMENT, RoleAssignmentRule.SCOPE_DEPARTMENT_WITH_SUB}:
            target = department_by_id.get(target_id)
            if not target:
                raise ValueError(f"授权部门不存在：{target_id}")
            target_name = str(target.get("name") or "").strip()
        else:
            target = employee_by_id.get(target_id)
            if not target:
                raise ValueError(f"授权人员不存在或账号不可用：{target_id}")
            target_name = str(target.get("name") or target.get("rawName") or "").strip()
        normalized.append({
            "role": roles[role_code],
            "scope_type": scope_type,
            "target_id": target_id,
            "target_name": target_name,
            "sort_order": max(0, int(item.get("sortOrder") or index)),
        })
    return normalized


def discard_stale_existing_employee_rules(items, employees):
    """Drop saved rules invalidated by directory changes without accepting new invalid targets."""
    active_employee_ids = {
        str(item.get("userId") or "").strip()
        for item in employees
        if str(item.get("userId") or "").strip()
    }
    employee_scopes = {
        RoleAssignmentRule.SCOPE_EMPLOYEE,
        RoleAssignmentRule.SCOPE_EXCLUDED_EMPLOYEE,
    }
    stale_keys = {
        (role_code, scope_type, target_id)
        for role_code, scope_type, target_id in RoleAssignmentRule.objects.filter(
            scope_type__in=employee_scopes,
        ).values_list("role__code", "scope_type", "target_id")
        if target_id not in active_employee_ids
    }
    if not stale_keys:
        return items, []

    retained, discarded, seen_discarded = [], [], set()
    for item in items:
        if not isinstance(item, dict):
            retained.append(item)
            continue
        key = (
            str(item.get("roleCode") or item.get("role_code") or "").strip(),
            str(item.get("scopeType") or item.get("scope_type") or "").strip(),
            str(item.get("targetId") or item.get("target_id") or "").strip(),
        )
        if key in stale_keys and key not in seen_discarded:
            discarded.append(key)
            seen_discarded.add(key)
            continue
        retained.append(item)
    return retained, discarded


def replace_rules(items, *, actor_user_id):
    with transaction.atomic():
        RoleAssignmentRule.objects.all().delete()
        RoleAssignmentRule.objects.bulk_create([
            RoleAssignmentRule(**item, created_by=actor_user_id)
            for item in items
        ])
    return list_rules()
