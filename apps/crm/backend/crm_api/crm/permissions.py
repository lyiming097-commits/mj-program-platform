from __future__ import annotations

from collections import defaultdict, deque
from copy import deepcopy
import time
import re
from typing import Iterable

from django.db import transaction

from ..models import (
    CrmOrganizationSyncState,
    CrmSalesDepartmentIdentity,
    CrmSalesDepartureHandoverPlan,
    CrmPermissionRule,
    CrmSalesOrgSetting,
    Department,
    DepartmentEmployee,
    Employee,
)
from ..org.queries import get_request_permission_user_id, request_can_use_system_admin


CRM_PERMISSION_ADMIN = CrmPermissionRule.PERMISSION_ADMIN
CRM_PERMISSION_USER = CrmPermissionRule.PERMISSION_USER
CRM_PERMISSION_ATTENDANCE = CrmPermissionRule.PERMISSION_ATTENDANCE
CRM_PERMISSION_OPPORTUNITY = CrmPermissionRule.PERMISSION_OPPORTUNITY
CRM_PERMISSION_SOLUTION = CrmPermissionRule.PERMISSION_SOLUTION
CRM_PERMISSION_LABELS = {
    CRM_PERMISSION_ADMIN: "CRM管理员",
    CRM_PERMISSION_USER: "CRM销售管理",
    CRM_PERMISSION_ATTENDANCE: "考勤管理设置",
    CRM_PERMISSION_OPPORTUNITY: "商机客户跟踪管理设置",
    CRM_PERMISSION_SOLUTION: "方案人员",
}
CRM_SCOPE_DEPARTMENT = CrmPermissionRule.SCOPE_DEPARTMENT
CRM_SCOPE_DEPARTMENT_WITH_SUB = CrmPermissionRule.SCOPE_DEPARTMENT_WITH_SUB
CRM_SCOPE_EMPLOYEE = CrmPermissionRule.SCOPE_EMPLOYEE
CRM_SCOPE_EXCLUDED_EMPLOYEE = CrmPermissionRule.SCOPE_EXCLUDED_EMPLOYEE
CRM_SCOPE_LABELS = {
    CRM_SCOPE_DEPARTMENT: "部门",
    CRM_SCOPE_DEPARTMENT_WITH_SUB: "部门及下级",
    CRM_SCOPE_EMPLOYEE: "成员",
    CRM_SCOPE_EXCLUDED_EMPLOYEE: "排除成员",
}
CRM_PERMISSION_RANK = {
    "": 0,
    CRM_PERMISSION_OPPORTUNITY: 1,
    CRM_PERMISSION_USER: 1,
    CRM_PERMISSION_ADMIN: 2,
    CRM_PERMISSION_ATTENDANCE: 0,
    CRM_PERMISSION_SOLUTION: 0,
}
CRM_SALES_ORG_SETTING_KEY = "default"
CRM_CUSTOM_DEPARTMENT_ID_BASE = 900_000_000_000
CRM_SALES_ORG_MEMBER_LEVELS = {"组长", "副组长", "组员"}
CRM_SALES_ORG_SALES_GRADES = {"高级业务员", "中级业务员", "初级业务员"}
CRM_SALES_ORG_DEFAULT_MEMBER_LEVEL = "组员"
CRM_SALES_ORG_OTHER_REGION_ID = "crm-region-other"
CRM_SALES_ORG_OTHER_REGION_NAME = "其他部门"
CRM_SALES_ORG_OTHER_DEPARTMENT_ID = "crm-dept-other"
CRM_SALES_ORG_OTHER_DEPARTMENT_NAME = "其他部门"
CRM_SALES_ORG_MEMBER_LEVEL_ORDER = {
    "组长": 0,
    "副组长": 1,
    "组员": 2,
}
CRM_SALES_ORG_SCOPE_CACHE_TTL = 60
_CRM_SALES_ORG_SCOPE_CACHE: dict[str, tuple] = {}


def _normalize_id(value) -> str:
    return str(value or "").strip()


def _valid_permission(value: str) -> bool:
    return value in {
        CRM_PERMISSION_ADMIN,
        CRM_PERMISSION_USER,
        CRM_PERMISSION_ATTENDANCE,
        CRM_PERMISSION_OPPORTUNITY,
        CRM_PERMISSION_SOLUTION,
    }


def _valid_scope(value: str) -> bool:
    return value in {
        CRM_SCOPE_DEPARTMENT,
        CRM_SCOPE_DEPARTMENT_WITH_SUB,
        CRM_SCOPE_EMPLOYEE,
        CRM_SCOPE_EXCLUDED_EMPLOYEE,
    }


def request_is_crm_admin(request) -> bool:
    return get_user_crm_permission(
        get_request_permission_user_id(request),
        system_admin_access=request_can_use_system_admin(request),
    ) == CRM_PERMISSION_ADMIN


def request_can_access_crm(request) -> bool:
    return get_user_crm_scope(
        get_request_permission_user_id(request),
        system_admin_access=request_can_use_system_admin(request),
    )["can_access_crm"]


def _max_permission(left: str, right: str) -> str:
    return left if CRM_PERMISSION_RANK.get(left, 0) >= CRM_PERMISSION_RANK.get(right, 0) else right


def _collect_descendant_department_ids(
    department_ids: Iterable[int],
    children_by_parent: dict[int | None, list[int]],
) -> set[int]:
    result: set[int] = set()
    queue: deque[int] = deque(int(dept_id) for dept_id in department_ids)
    while queue:
        dept_id = int(queue.popleft())
        if dept_id in result:
            continue
        result.add(dept_id)
        queue.extend(children_by_parent.get(dept_id, []))
    return result


def _department_ids_with_ancestors(department_ids: Iterable[int]) -> set[int]:
    normalized_department_ids = {int(dept_id) for dept_id in department_ids}
    if not normalized_department_ids:
        return set()
    parent_by_id = {
        int(dept_id): int(parent_dept_id) if parent_dept_id is not None else None
        for dept_id, parent_dept_id in Department.objects.values_list("dept_id", "parent_dept_id")
    }
    result: set[int] = set()
    for department_id in normalized_department_ids:
        current_id = int(department_id)
        while current_id is not None and current_id not in result:
            result.add(current_id)
            current_id = parent_by_id.get(current_id)
    return result


def _empty_crm_scope(user_id: str, enabled_department_ids: set[int] | None = None) -> dict:
    return {
        "user_id": _normalize_id(user_id),
        "permission": "",
        "is_admin": False,
        "has_attendance_permission": False,
        "has_opportunity_readonly_permission": False,
        "has_solution_permission": False,
        "has_business_opportunity_access": False,
        "has_business_customer_full_access": False,
        "can_access_crm": False,
        "can_view_all_opportunities": False,
        "can_view_all_visits": False,
        "can_manage_crm": False,
        "enabled_department_ids": enabled_department_ids or set(),
        "enabled_department_names": set(),
        "own_department_ids": set(),
        "managed_department_ids": set(),
        "accessible_department_ids": set(),
        "accessible_department_names": set(),
        "accessible_user_ids": set(),
        "accessible_names": set(),
        "business_owner_user_ids": set(),
    }


def _sales_department_keys(items: list[dict]) -> list[str]:
    keys: list[str] = []
    for region in items:
        if not isinstance(region, dict):
            continue
        for department in _normalize_sales_org_items(region.get("departments")):
            if not isinstance(department, dict):
                continue
            department_key = _normalize_id(department.get("id"))
            if department_key:
                keys.append(department_key)
    return keys


def _ensure_sales_department_identity_map(items: list[dict]) -> dict[str, int]:
    department_keys = _sales_department_keys(items)
    if not department_keys:
        return {}
    existing_map = {
        row.department_key: int(row.department_id)
        for row in CrmSalesDepartmentIdentity.objects.filter(department_key__in=department_keys)
    }
    if all(key in existing_map for key in department_keys):
        return {key: existing_map[key] for key in department_keys}
    with transaction.atomic():
        CrmSalesOrgSetting.objects.select_for_update().filter(
            setting_key=CRM_SALES_ORG_SETTING_KEY,
        ).first()
        identities = list(CrmSalesDepartmentIdentity.objects.select_for_update().order_by("department_id"))
        identity_map = {row.department_key: int(row.department_id) for row in identities}
        missing_keys = [key for key in department_keys if key not in identity_map]
        next_department_id = max(
            [CRM_CUSTOM_DEPARTMENT_ID_BASE - 1, *(int(row.department_id) for row in identities)],
        ) + 1
        for department_key in missing_keys:
            identity = CrmSalesDepartmentIdentity.objects.create(
                department_key=department_key,
                department_id=next_department_id,
            )
            identity_map[department_key] = int(identity.department_id)
            next_department_id += 1
    return {key: identity_map[key] for key in department_keys}


def _sales_department_numeric_id(department: dict, identity_map: dict[str, int]) -> int:
    department_key = _normalize_id(department.get("id"))
    try:
        return int(identity_map[department_key])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"销售部门缺少稳定编号：{department_key or '未知部门'}") from exc


def _normalize_sales_org_member_level(level) -> str:
    value = _normalize_id(level)
    return value if value in CRM_SALES_ORG_MEMBER_LEVELS else CRM_SALES_ORG_DEFAULT_MEMBER_LEVEL


def _sales_org_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _sales_org_bool(value, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "y", "on"}:
        return True
    if normalized in {"0", "false", "no", "n", "off"}:
        return False
    return default


def _normalize_sales_org_items(items) -> list[dict]:
    return items if isinstance(items, list) else []


def _crm_sales_org_setting() -> CrmSalesOrgSetting | None:
    return CrmSalesOrgSetting.objects.filter(setting_key=CRM_SALES_ORG_SETTING_KEY).first()


def _crm_sales_org_items() -> list[dict]:
    setting = _crm_sales_org_setting()
    if setting is None:
        return []
    return _normalize_sales_org_items(setting.items)


def _departed_crm_sales_historical_members() -> list[dict]:
    inactive_employees = {
        employee.user_id: employee
        for employee in Employee.objects.filter(status=Employee.STATUS_INACTIVE).only("user_id", "name")
    }
    if not inactive_employees:
        return []
    members = []
    plans = CrmSalesDepartureHandoverPlan.objects.filter(
        employee_user_id__in=set(inactive_employees),
    ).order_by("employee_name", "employee_user_id")
    for plan in plans:
        department_ids = plan.department_ids if isinstance(plan.department_ids, list) else []
        department_names = plan.department_names if isinstance(plan.department_names, list) else []
        if not department_ids and not department_names:
            continue
        employee = inactive_employees.get(plan.employee_user_id)
        name = _normalize_id(plan.employee_name or getattr(employee, "name", ""))
        if not name:
            continue
        members.append({
            "name": name,
            "userId": _normalize_id(plan.employee_user_id),
            "status": "离职",
        })
    return members


def _with_departed_crm_sales_members(items: list[dict]) -> list[dict]:
    departed_members = _departed_crm_sales_historical_members()
    if not departed_members:
        return deepcopy(items)

    result = deepcopy(items)
    other_region = next(
        (
            region
            for region in result
            if isinstance(region, dict)
            and _normalize_id(region.get("id")) == CRM_SALES_ORG_OTHER_REGION_ID
        ),
        None,
    )
    if other_region is None:
        other_region = {
            "id": CRM_SALES_ORG_OTHER_REGION_ID,
            "name": CRM_SALES_ORG_OTHER_REGION_NAME,
            "supervisorUserId": "",
            "departments": [],
        }
        result.append(other_region)
    other_region["name"] = CRM_SALES_ORG_OTHER_REGION_NAME
    other_region["supervisorUserId"] = ""
    departments = other_region.get("departments") if isinstance(other_region.get("departments"), list) else []
    other_region["departments"] = departments
    other_department = next(
        (
            department
            for department in departments
            if isinstance(department, dict)
            and _normalize_id(department.get("id")) == CRM_SALES_ORG_OTHER_DEPARTMENT_ID
        ),
        None,
    )
    if other_department is None:
        other_department = {
            "id": CRM_SALES_ORG_OTHER_DEPARTMENT_ID,
            "name": CRM_SALES_ORG_OTHER_DEPARTMENT_NAME,
            "sources": [],
            "excludedUserIds": [],
            "memberLevels": {},
            "memberMentors": {},
            "memberBusinessUsers": {},
            "memberPlannedRegions": {},
            "historicalMembers": [],
        }
        departments.append(other_department)
    other_department["name"] = CRM_SALES_ORG_OTHER_DEPARTMENT_NAME

    historical_members = (
        deepcopy(other_department.get("historicalMembers"))
        if isinstance(other_department.get("historicalMembers"), list)
        else []
    )
    existing_user_ids = {
        _normalize_id(member.get("userId") or member.get("user_id"))
        for member in historical_members
        if isinstance(member, dict) and _normalize_id(member.get("userId") or member.get("user_id"))
    }
    blank_user_id_index_by_name = {
        _normalize_id(member.get("name")): index
        for index, member in enumerate(historical_members)
        if isinstance(member, dict)
        and _normalize_id(member.get("name"))
        and not _normalize_id(member.get("userId") or member.get("user_id"))
    }
    for member in departed_members:
        user_id = member["userId"]
        if user_id in existing_user_ids:
            continue
        blank_index = blank_user_id_index_by_name.get(member["name"])
        if blank_index is not None:
            historical_members[blank_index] = member
        else:
            historical_members.append(member)
        existing_user_ids.add(user_id)
    other_department["historicalMembers"] = historical_members
    return result


def get_crm_sales_org_setting_items() -> list[dict]:
    from .sales_territories import project_legacy_settings
    return project_legacy_settings(_with_departed_crm_sales_members(_crm_sales_org_items()))


def get_crm_sales_org_setting_items_for_department_ids(department_ids: set[int] | None) -> list[dict]:
    items = get_crm_sales_org_setting_items()
    if department_ids is None:
        return items
    allowed_ids = {int(department_id) for department_id in department_ids}
    result = []
    identity_map = _ensure_sales_department_identity_map(items)
    for region in items:
        if not isinstance(region, dict):
            continue
        departments = []
        for department in _normalize_sales_org_items(region.get("departments")):
            department_id = _sales_department_numeric_id(department, identity_map)
            if department_id in allowed_ids and isinstance(department, dict):
                departments.append(department)
        if departments:
            result.append({**region, "departments": departments})
    return result


def invalidate_crm_sales_org_scope_cache() -> None:
    _CRM_SALES_ORG_SCOPE_CACHE.clear()


def _clean_sales_org_text(value, *, max_length: int = 255) -> str:
    return _normalize_id(value)[:max_length]


def normalize_crm_sales_org_settings_items(items) -> list[dict]:
    normalized: list[dict] = []
    if not isinstance(items, list):
        raise ValueError("销售组织必须是列表")
    seen_region_ids: set[str] = set()
    seen_department_ids: set[str] = set()
    for region_index, raw_region in enumerate(items):
        if not isinstance(raw_region, dict):
            raise ValueError(f"第{region_index + 1}个大区格式错误")
        region_id = _clean_sales_org_text(raw_region.get("id"), max_length=96)
        region_name = _clean_sales_org_text(raw_region.get("name"), max_length=128)
        if not region_id or not region_name:
            raise ValueError(f"第{region_index + 1}个大区缺少ID或名称")
        if region_id in seen_region_ids:
            raise ValueError(f"大区ID重复：{region_id}")
        seen_region_ids.add(region_id)
        region = {
            "id": region_id,
            "name": CRM_SALES_ORG_OTHER_REGION_NAME if region_id == CRM_SALES_ORG_OTHER_REGION_ID else region_name,
            "supervisorUserId": _clean_sales_org_text(
                raw_region.get("supervisorUserId") or raw_region.get("supervisor_user_id"),
                max_length=64,
            ) if region_id != CRM_SALES_ORG_OTHER_REGION_ID else "",
            "departments": [],
        }
        if not isinstance(raw_region.get("departments"), list):
            raise ValueError(f"大区“{region_name}”的部门格式错误")
        raw_departments = raw_region.get("departments")
        for department_index, raw_department in enumerate(raw_departments):
            if not isinstance(raw_department, dict):
                raise ValueError(f"大区“{region_name}”第{department_index + 1}个部门格式错误")
            department_id = _clean_sales_org_text(raw_department.get("id"), max_length=96)
            department_name = _clean_sales_org_text(raw_department.get("name"), max_length=128)
            if not department_id or not department_name:
                raise ValueError(f"大区“{region_name}”第{department_index + 1}个部门缺少ID或名称")
            if department_id in seen_department_ids:
                raise ValueError(f"销售部门ID重复：{department_id}")
            if region_id == CRM_SALES_ORG_OTHER_REGION_ID and department_id != CRM_SALES_ORG_OTHER_DEPARTMENT_ID:
                raise ValueError("其他部门大区不能新增其他销售部门")
            if department_id == CRM_SALES_ORG_OTHER_DEPARTMENT_ID and region_id != CRM_SALES_ORG_OTHER_REGION_ID:
                raise ValueError("其他部门必须放在其他部门大区")
            seen_department_ids.add(department_id)
            department = {
                "id": department_id,
                "name": (
                    CRM_SALES_ORG_OTHER_DEPARTMENT_NAME
                    if department_id == CRM_SALES_ORG_OTHER_DEPARTMENT_ID
                    else department_name
                ),
                "sources": [],
                "excludedUserIds": [],
                "memberLevels": {},
                "memberSalesGrades": {},
                "memberMentors": {},
                "memberBusinessUsers": {},
                "memberPlannedRegions": {},
                "historicalMembers": [],
            }

            seen_sources: set[tuple[str, str]] = set()
            if not isinstance(raw_department.get("sources"), list):
                raise ValueError(f"销售部门“{department_name}”的人员来源格式错误")
            raw_sources = raw_department.get("sources")
            for raw_source in raw_sources:
                if not isinstance(raw_source, dict):
                    raise ValueError(f"销售部门“{department_name}”存在格式错误的人员来源")
                source_type = _clean_sales_org_text(raw_source.get("type"), max_length=16)
                target_id = _clean_sales_org_text(raw_source.get("targetId") or raw_source.get("target_id"), max_length=64)
                if source_type not in {CRM_SCOPE_DEPARTMENT, CRM_SCOPE_EMPLOYEE} or not target_id:
                    raise ValueError(f"销售部门“{department_name}”存在无效的人员来源")
                if department_id == CRM_SALES_ORG_OTHER_DEPARTMENT_ID and source_type != CRM_SCOPE_EMPLOYEE:
                    raise ValueError("其他部门只能直接添加在职人员")
                key = (source_type, target_id)
                if key in seen_sources:
                    raise ValueError(f"销售部门“{department_name}”存在重复的人员来源")
                seen_sources.add(key)
                source = {
                    "id": _clean_sales_org_text(raw_source.get("id"), max_length=96) or f"{department_id}-source-{len(seen_sources)}",
                    "type": source_type,
                    "targetId": target_id,
                    "targetName": _clean_sales_org_text(
                        raw_source.get("targetName") or raw_source.get("target_name"),
                        max_length=255,
                    ),
                }
                if source_type == CRM_SCOPE_DEPARTMENT:
                    raw_include_sub_departments = (
                        raw_source.get("includeSubDepartments")
                        if "includeSubDepartments" in raw_source
                        else raw_source.get("include_sub_departments")
                    )
                    source["includeSubDepartments"] = _sales_org_bool(raw_include_sub_departments, default=True)
                department["sources"].append(source)

            seen_excluded: set[str] = set()
            raw_excluded = raw_department.get("excludedUserIds") if isinstance(raw_department.get("excludedUserIds"), list) else []
            for raw_user_id in raw_excluded:
                user_id = _clean_sales_org_text(raw_user_id, max_length=64)
                if user_id and user_id not in seen_excluded:
                    seen_excluded.add(user_id)
                    department["excludedUserIds"].append(user_id)

            raw_levels = raw_department.get("memberLevels") if isinstance(raw_department.get("memberLevels"), dict) else {}
            for raw_user_id, raw_level in raw_levels.items():
                user_id = _clean_sales_org_text(raw_user_id, max_length=64)
                level = _clean_sales_org_text(raw_level, max_length=16)
                if user_id:
                    if level not in CRM_SALES_ORG_MEMBER_LEVELS:
                        raise ValueError(f"销售部门“{department_name}”存在无效的成员级别")
                    department["memberLevels"][user_id] = level

            raw_grades = raw_department.get("memberSalesGrades", {})
            if not isinstance(raw_grades, dict):
                raise ValueError(f"销售部门“{department_name}”的业务员级别格式错误")
            for raw_user_id, raw_grade in raw_grades.items():
                user_id = _clean_sales_org_text(raw_user_id, max_length=64)
                grade = _normalize_id(raw_grade)
                if grade and grade not in CRM_SALES_ORG_SALES_GRADES:
                    raise ValueError(f"销售部门“{department_name}”存在无效的业务员级别")
                if user_id and grade:
                    department["memberSalesGrades"][user_id] = grade

            raw_mentors = raw_department.get("memberMentors") if isinstance(raw_department.get("memberMentors"), dict) else {}
            for raw_user_id, raw_mentor_user_id in raw_mentors.items():
                user_id = _clean_sales_org_text(raw_user_id, max_length=64)
                mentor_user_id = _clean_sales_org_text(raw_mentor_user_id, max_length=64)
                if user_id and mentor_user_id and user_id != mentor_user_id:
                    department["memberMentors"][user_id] = mentor_user_id

            raw_business_users = (
                raw_department.get("memberBusinessUsers")
                if isinstance(raw_department.get("memberBusinessUsers"), dict)
                else raw_department.get("member_business_users")
                if isinstance(raw_department.get("member_business_users"), dict)
                else {}
            )
            for raw_user_id, raw_business_user_id in raw_business_users.items():
                user_id = _clean_sales_org_text(raw_user_id, max_length=64)
                business_user_id = _clean_sales_org_text(raw_business_user_id, max_length=64)
                if user_id and business_user_id and user_id != business_user_id:
                    department["memberBusinessUsers"][user_id] = business_user_id

            raw_regions = raw_department.get("memberPlannedRegions") if isinstance(raw_department.get("memberPlannedRegions"), dict) else {}
            for raw_user_id, raw_provinces in raw_regions.items():
                user_id = _clean_sales_org_text(raw_user_id, max_length=64)
                if not user_id or not isinstance(raw_provinces, list):
                    continue
                provinces: list[str] = []
                seen_provinces: set[str] = set()
                for raw_province in raw_provinces:
                    province = _clean_sales_org_text(raw_province, max_length=64)
                    if province and province not in seen_provinces:
                        seen_provinces.add(province)
                        provinces.append(province)
                if provinces:
                    department["memberPlannedRegions"][user_id] = provinces
            raw_codes = raw_department.get("memberPlannedRegionCodes", {})
            if isinstance(raw_codes, dict):
                department["memberPlannedRegionCodes"] = {str(user): [str(code) for code in codes if re.fullmatch(r"[0-9]{6}", str(code))]
                    for user, codes in raw_codes.items() if isinstance(codes, list)}

            raw_historical_members = raw_department.get("historicalMembers")
            if raw_historical_members is None:
                raw_historical_members = raw_department.get("historical_members", [])
            if not isinstance(raw_historical_members, list):
                raise ValueError(f"销售部门“{department_name}”的历史人员格式错误")
            if raw_historical_members and department_id != CRM_SALES_ORG_OTHER_DEPARTMENT_ID:
                raise ValueError("历史人员只能归入其他部门")
            seen_historical_members: set[str] = set()
            for raw_member in raw_historical_members:
                if not isinstance(raw_member, dict):
                    raise ValueError("其他部门存在格式错误的历史人员")
                name = _clean_sales_org_text(raw_member.get("name"), max_length=255)
                user_id = _clean_sales_org_text(
                    raw_member.get("userId") or raw_member.get("user_id"),
                    max_length=64,
                )
                status = _clean_sales_org_text(raw_member.get("status"), max_length=16) or "离职"
                if not name:
                    raise ValueError("其他部门历史人员缺少姓名")
                member_key = f"id:{user_id}" if user_id else f"name:{name}"
                if member_key in seen_historical_members:
                    continue
                seen_historical_members.add(member_key)
                department["historicalMembers"].append({
                    "name": name,
                    "userId": user_id,
                    "status": status,
                })

            region["departments"].append(department)
        if region_id == CRM_SALES_ORG_OTHER_REGION_ID and not any(
            department["id"] == CRM_SALES_ORG_OTHER_DEPARTMENT_ID
            for department in region["departments"]
        ):
            raise ValueError("其他部门大区缺少其他部门")
        normalized.append(region)
    return normalized


def _validate_crm_sales_org_references(items: list[dict]) -> None:
    department_ids: set[int] = set()
    active_employee_ids: set[str] = set()
    for region in items:
        supervisor_user_id = _normalize_id(region.get("supervisorUserId"))
        if supervisor_user_id:
            active_employee_ids.add(supervisor_user_id)
        for department in _normalize_sales_org_items(region.get("departments")):
            for source in _normalize_sales_org_items(department.get("sources")):
                target_id = _normalize_id(source.get("targetId"))
                if source.get("type") == CRM_SCOPE_DEPARTMENT:
                    try:
                        department_ids.add(int(target_id))
                    except (TypeError, ValueError) as exc:
                        raise ValueError(f"人员来源部门ID不合法：{target_id}") from exc
                elif source.get("type") == CRM_SCOPE_EMPLOYEE:
                    active_employee_ids.add(target_id)
    existing_department_ids = set(
        Department.objects.filter(dept_id__in=department_ids, dept_id__lt=CRM_CUSTOM_DEPARTMENT_ID_BASE)
        .values_list("dept_id", flat=True)
    )
    missing_department_ids = department_ids - {int(value) for value in existing_department_ids}
    if missing_department_ids:
        raise ValueError(f"人员来源部门不存在：{sorted(missing_department_ids)[0]}")
    existing_employee_ids = set(
        Employee.objects.filter(
            user_id__in=active_employee_ids,
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        )
        .values_list("user_id", flat=True)
    )
    missing_employee_ids = active_employee_ids - {str(value) for value in existing_employee_ids}
    if missing_employee_ids:
        raise ValueError(f"销售组织成员不存在、已离职或已禁用：{sorted(missing_employee_ids)[0]}")


def crm_sales_org_source_memberships(items: list[dict]) -> dict[str, set[str]]:
    """Resolve source membership without creating CRM departments or changing data."""
    employees = {
        employee.user_id: employee for employee in Employee.objects.filter(
            status=Employee.STATUS_ACTIVE, account_status=Employee.ACCOUNT_ENABLED,
        )
    }
    children: dict[int | None, list[int]] = defaultdict(list)
    for department_id, parent_id in Department.objects.filter(dept_id__lt=CRM_CUSTOM_DEPARTMENT_ID_BASE).values_list("dept_id", "parent_dept_id"):
        children[parent_id].append(department_id)
    relations: dict[int, set[str]] = defaultdict(set)
    for department_id, employee_id in DepartmentEmployee.objects.filter(
        department_id__lt=CRM_CUSTOM_DEPARTMENT_ID_BASE,
    ).values_list("department_id", "employee_id"):
        relations[department_id].add(employee_id)
    descendants = {}
    result = {}
    for region in items:
        for department in region.get("departments", []):
            members = set()
            for source in department.get("sources", []):
                if source.get("type") == CRM_SCOPE_DEPARTMENT:
                    root = int(source["targetId"])
                    if root not in descendants:
                        descendants[root] = _collect_descendant_department_ids({root}, children)
                members.update(_crm_sales_org_source_user_ids(
                    source, employees, department_employee_ids_by_department=relations,
                    descendant_department_ids_by_root=descendants,
                ))
            result[department["id"]] = members
    return result


def _validate_unassigned_sales_members(items: list[dict]) -> None:
    from .sales_org_repair import UNASSIGNED_DEPARTMENT_ID, referenced_member_ids

    unassigned = next((d for r in items for d in r.get("departments", []) if d["id"] == UNASSIGNED_DEPARTMENT_ID), None)
    if unassigned is None:
        return
    memberships = crm_sales_org_source_memberships(items)
    for user_id in referenced_member_ids(unassigned):
        matches = [key for key, users in memberships.items() if key != UNASSIGNED_DEPARTMENT_ID and user_id in users]
        if len(matches) == 1:
            raise ValueError("已有销售部门的人员不能写入未分配部门，请刷新页面后重新编辑")


def replace_crm_sales_org_settings(items, *, actor_user_id: str = "", preserved_department_keys=None) -> list[dict]:
    from .sales_territories import validate_legacy_region_edit
    # Older editors do not send sales grades. Omission preserves them; {} clears them.
    previous_departments = {
        _normalize_id(department.get("id")): department
        for region in _crm_sales_org_items()
        for department in region.get("departments", [])
    }
    items = deepcopy(items)
    if isinstance(items, list):
        for region in items:
            if not isinstance(region, dict) or not isinstance(region.get("departments"), list):
                continue
            for department in region["departments"]:
                if isinstance(department, dict) and "memberSalesGrades" not in department:
                    previous = previous_departments.get(_clean_sales_org_text(department.get("id"), max_length=96), {})
                    department["memberSalesGrades"] = deepcopy(previous.get("memberSalesGrades", {}))
    normalized_items = normalize_crm_sales_org_settings_items(items)
    validate_legacy_region_edit(normalized_items, _crm_sales_org_items(), preserved_department_keys=preserved_department_keys)
    normalized_items = normalize_crm_sales_org_settings_items(
        _with_departed_crm_sales_members(normalized_items),
    )
    _validate_crm_sales_org_references(normalized_items)
    _validate_unassigned_sales_members(normalized_items)
    # Region assignments have one store: sales-territories. Display projections
    # submitted with organization edits must never become a second region source.
    for region in normalized_items:
        for department in region.get("departments", []):
            for field in ("memberPlannedRegions", "memberPlannedRegionCodes", "memberTerritorySummaries"):
                department.pop(field, None)
    actor_user_id = _normalize_id(actor_user_id)
    with transaction.atomic():
        setting, created = CrmSalesOrgSetting.objects.select_for_update().get_or_create(
            setting_key=CRM_SALES_ORG_SETTING_KEY,
            defaults={"created_by": actor_user_id},
        )
        _ensure_sales_department_identity_map(normalized_items)
        setting.items = normalized_items
        setting.updated_by = actor_user_id
        if created and not setting.created_by:
            setting.created_by = actor_user_id
        setting.save()
        invalidate_crm_sales_org_scope_cache()
        _materialize_crm_sales_org_departments(build_crm_sales_org_scope())
        from .attendance_management import sync_attendance_roster
        transaction.on_commit(sync_attendance_roster)
    return normalized_items


def _materialize_crm_sales_org_departments(scope: dict) -> None:
    department_rows = list(scope.get("departments") or [])
    department_ids = {int(row["deptId"]) for row in department_rows}
    with transaction.atomic():
        DepartmentEmployee.objects.filter(department_id__gte=CRM_CUSTOM_DEPARTMENT_ID_BASE).delete()
        Department.objects.filter(dept_id__gte=CRM_CUSTOM_DEPARTMENT_ID_BASE).exclude(dept_id__in=department_ids).delete()
        for row in department_rows:
            department_id = int(row["deptId"])
            Department.objects.update_or_create(
                dept_id=department_id,
                defaults={
                    "name": _normalize_id(row.get("name")) or str(department_id),
                    "manager_user_id": _normalize_id(row.get("managerUserId")),
                    "parent_dept_id": None,
                },
            )
        relations = []
        for department_id in department_ids:
            for user_id in sorted(scope.get("department_user_ids", {}).get(department_id, set())):
                relations.append(DepartmentEmployee(department_id=department_id, employee_id=user_id))
        if relations:
            DepartmentEmployee.objects.bulk_create(relations, ignore_conflicts=True)


def ensure_crm_sales_org_departments_materialized() -> bool:
    scope = build_crm_sales_org_scope()
    if not scope["configured"]:
        return False
    department_ids = {int(row["deptId"]) for row in scope.get("departments") or []}
    if not department_ids:
        return True
    expected_relations = {
        (int(department_id), str(user_id))
        for department_id in department_ids
        for user_id in scope.get("department_user_ids", {}).get(int(department_id), set())
        if str(user_id or "").strip()
    }
    current_relations = {
        (int(department_id), str(employee_id))
        for department_id, employee_id in DepartmentEmployee.objects.filter(
            department_id__in=department_ids,
        ).values_list("department_id", "employee_id")
    }
    departments_count = Department.objects.filter(dept_id__in=department_ids).count()
    if departments_count != len(department_ids) or current_relations != expected_relations:
        _materialize_crm_sales_org_departments(scope)
    return True


def _crm_sales_org_source_user_ids(
    source: dict,
    employees: dict[str, Employee],
    *,
    department_employee_ids_by_department: dict[int, set[str]],
    descendant_department_ids_by_root: dict[int, set[int]],
) -> set[str]:
    source_type = _normalize_id(source.get("type"))
    target_id = _normalize_id(source.get("targetId") or source.get("target_id"))
    if not source_type or not target_id:
        return set()
    if source_type == CRM_SCOPE_EMPLOYEE:
        return {target_id} if target_id in employees else set()
    if source_type == CRM_SCOPE_DEPARTMENT:
        try:
            root_department_id = int(target_id)
        except (TypeError, ValueError):
            return set()
        include_sub_departments = _sales_org_bool(
            source.get("includeSubDepartments")
            if "includeSubDepartments" in source
            else source.get("include_sub_departments"),
            default=True,
        )
        department_ids = (
            descendant_department_ids_by_root.get(root_department_id, {root_department_id})
            if include_sub_departments
            else {root_department_id}
        )
        result: set[str] = set()
        for department_id in department_ids:
            result.update(department_employee_ids_by_department.get(int(department_id), set()))
        return {user_id for user_id in result if user_id in employees}
    return set()


def build_crm_sales_org_scope() -> dict:
    now = time.time()
    snapshot_version = CrmOrganizationSyncState.objects.filter(
        state_key=CrmOrganizationSyncState.AUTH_STATE_KEY,
    ).values_list("synced_at", flat=True).first()
    setting = _crm_sales_org_setting()
    version = (snapshot_version, setting.updated_at if setting is not None else None)
    cached = _CRM_SALES_ORG_SCOPE_CACHE.get("entry")
    if cached is not None:
        cached_version, expires_at, cached_scope = cached
        if cached_version == version and expires_at > now:
            return deepcopy(cached_scope)

    items = _normalize_sales_org_items(setting.items if setting is not None else [])
    department_identity_map = _ensure_sales_department_identity_map(items)
    employees = {
        employee.user_id: employee
        for employee in Employee.objects.filter(
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        )
    }

    root_department_ids: set[int] = set()
    for region in items:
        if not isinstance(region, dict):
            continue
        for department in _normalize_sales_org_items(region.get("departments")):
            if not isinstance(department, dict):
                continue
            for source in _normalize_sales_org_items(department.get("sources")):
                if not isinstance(source, dict):
                    continue
                source_type = _normalize_id(source.get("type"))
                target_id = _normalize_id(source.get("targetId") or source.get("target_id"))
                if not target_id:
                    continue
                if source_type == CRM_SCOPE_DEPARTMENT:
                    try:
                        root_department_ids.add(int(target_id))
                    except (TypeError, ValueError):
                        pass

    children_by_parent: dict[int | None, list[int]] = defaultdict(list)
    if root_department_ids:
        for dept_id, parent_dept_id in Department.objects.values_list("dept_id", "parent_dept_id"):
            parent_id = int(parent_dept_id) if parent_dept_id is not None else None
            children_by_parent[parent_id].append(int(dept_id))
    descendant_department_ids_by_root = {
        department_id: _collect_descendant_department_ids({department_id}, children_by_parent)
        for department_id in root_department_ids
    }
    all_source_department_ids: set[int] = set()
    for department_ids in descendant_department_ids_by_root.values():
        all_source_department_ids.update(department_ids)
    department_employee_ids_by_department: dict[int, set[str]] = defaultdict(set)
    if all_source_department_ids:
        for department_id, employee_id in DepartmentEmployee.objects.filter(department_id__in=all_source_department_ids).values_list("department_id", "employee_id"):
            user_id = _normalize_id(employee_id)
            if user_id:
                department_employee_ids_by_department[int(department_id)].add(user_id)

    departments: list[dict] = []
    order_map: dict[int, int] = {}
    employee_department_ids: dict[str, set[int]] = defaultdict(set)
    employee_department_members: dict[str, dict[int, dict]] = defaultdict(dict)
    department_user_ids: dict[int, set[str]] = defaultdict(set)
    department_name_by_id: dict[int, str] = {}
    supervised_user_ids_by_user: dict[str, set[str]] = defaultdict(set)
    supervised_department_ids_by_user: dict[str, set[int]] = defaultdict(set)
    leader_user_ids_by_user: dict[str, set[str]] = defaultdict(set)
    leader_department_ids_by_user: dict[str, set[int]] = defaultdict(set)
    deputy_user_ids_by_user: dict[str, set[str]] = defaultdict(set)
    deputy_department_ids_by_user: dict[str, set[int]] = defaultdict(set)
    mentor_user_ids_by_user: dict[str, set[str]] = defaultdict(set)
    mentor_department_ids_by_user: dict[str, set[int]] = defaultdict(set)
    business_owner_user_ids_by_user: dict[str, set[str]] = defaultdict(set)
    configured = False

    for region in items:
        if not isinstance(region, dict):
            continue
        region_name = _normalize_id(region.get("name"))
        supervisor_user_id = _normalize_id(region.get("supervisorUserId") or region.get("supervisor_user_id"))
        for department in _normalize_sales_org_items(region.get("departments")):
            if not isinstance(department, dict):
                continue
            department_id = _sales_department_numeric_id(department, department_identity_map)
            department_name = _normalize_id(department.get("name")) or f"CRM部门{len(departments) + 1}"
            department_name_by_id[department_id] = department_name
            order_map[department_id] = len(order_map)
            departments.append({
                "deptId": department_id,
                "id": str(department_id),
                "name": department_name,
                "parentDeptId": None,
                "managerUserId": supervisor_user_id,
                "sortOrder": order_map[department_id],
                "regionName": region_name,
                "custom": True,
            })
            sources = _normalize_sales_org_items(department.get("sources"))
            excluded_user_ids = {
                _normalize_id(user_id)
                for user_id in (department.get("excludedUserIds") if isinstance(department.get("excludedUserIds"), list) else [])
                if _normalize_id(user_id)
            }
            user_ids: set[str] = set()
            for source in sources:
                if isinstance(source, dict):
                    user_ids.update(_crm_sales_org_source_user_ids(
                        source,
                        employees,
                        department_employee_ids_by_department=department_employee_ids_by_department,
                        descendant_department_ids_by_root=descendant_department_ids_by_root,
                    ))
            user_ids = {user_id for user_id in user_ids if user_id and user_id not in excluded_user_ids}
            for user_id in user_ids:
                employee_department_ids[user_id].add(department_id)
                department_user_ids[department_id].add(user_id)
            member_levels = {
                user_id: _normalize_sales_org_member_level(
                    (department.get("memberLevels") if isinstance(department.get("memberLevels"), dict) else {}).get(user_id)
                )
                for user_id in user_ids
            }
            leader_user_ids = sorted(
                user_id for user_id, level in member_levels.items() if level == "组长"
            )
            departments[-1]["managerUserId"] = leader_user_ids[0] if leader_user_ids else supervisor_user_id
            sorted_user_ids = sorted(user_ids, key=lambda item: str(getattr(employees.get(item), "name", "") or item))
            for member_order, user_id in enumerate(sorted_user_ids):
                employee_department_members[user_id][department_id] = {
                    "memberLevel": member_levels.get(user_id, CRM_SALES_ORG_DEFAULT_MEMBER_LEVEL),
                    "memberOrder": member_order,
                }
            if supervisor_user_id in employees:
                supervised_department_ids_by_user[supervisor_user_id].add(department_id)
                supervised_user_ids_by_user[supervisor_user_id].update(user_ids)

            department_member_user_ids = {
                user_id
                for user_id in user_ids
                if member_levels.get(user_id, CRM_SALES_ORG_DEFAULT_MEMBER_LEVEL) == CRM_SALES_ORG_DEFAULT_MEMBER_LEVEL
            }
            for user_id, level in member_levels.items():
                if level == "组长":
                    leader_department_ids_by_user[user_id].add(department_id)
                    leader_user_ids_by_user[user_id].update(user_ids)
                elif level == "副组长":
                    deputy_department_ids_by_user[user_id].add(department_id)
                    deputy_user_ids_by_user[user_id].update(department_member_user_ids)

            raw_mentors = department.get("memberMentors") if isinstance(department.get("memberMentors"), dict) else {}
            for raw_user_id, raw_mentor_user_id in raw_mentors.items():
                user_id = _normalize_id(raw_user_id)
                mentor_user_id = _normalize_id(raw_mentor_user_id)
                if (
                    not user_id
                    or not mentor_user_id
                    or user_id not in user_ids
                    or mentor_user_id not in employees
                    or user_id == mentor_user_id
                ):
                    continue
                mentor_user_ids_by_user[mentor_user_id].add(user_id)
                mentor_department_ids_by_user[mentor_user_id].add(department_id)

            raw_business_users = department.get("memberBusinessUsers") if isinstance(department.get("memberBusinessUsers"), dict) else {}
            for raw_owner_user_id, raw_business_user_id in raw_business_users.items():
                owner_user_id = _normalize_id(raw_owner_user_id)
                business_user_id = _normalize_id(raw_business_user_id)
                if (
                    not owner_user_id
                    or not business_user_id
                    or owner_user_id not in user_ids
                    or business_user_id not in employees
                    or owner_user_id == business_user_id
                ):
                    continue
                business_owner_user_ids_by_user[business_user_id].add(owner_user_id)

    all_user_ids = set(employee_department_ids)
    scope = {
        "configured": setting is not None,
        "departments": departments,
        "department_ids": set(order_map),
        "department_name_by_id": department_name_by_id,
        "department_order": order_map,
        "department_id_by_key": department_identity_map,
        "employee_department_ids": employee_department_ids,
        "employee_department_members": employee_department_members,
        "department_user_ids": department_user_ids,
        "user_ids": all_user_ids,
        "supervised_user_ids_by_user": supervised_user_ids_by_user,
        "supervised_department_ids_by_user": supervised_department_ids_by_user,
        "leader_user_ids_by_user": leader_user_ids_by_user,
        "leader_department_ids_by_user": leader_department_ids_by_user,
        "deputy_user_ids_by_user": deputy_user_ids_by_user,
        "deputy_department_ids_by_user": deputy_department_ids_by_user,
        "mentor_user_ids_by_user": mentor_user_ids_by_user,
        "mentor_department_ids_by_user": mentor_department_ids_by_user,
        "business_owner_user_ids_by_user": business_owner_user_ids_by_user,
    }
    _CRM_SALES_ORG_SCOPE_CACHE["entry"] = (version, now + CRM_SALES_ORG_SCOPE_CACHE_TTL, deepcopy(scope))
    return scope


def crm_sales_org_is_configured() -> bool:
    return bool(build_crm_sales_org_scope()["configured"])


def get_crm_sales_org_department_rows(department_ids: set[int] | None = None) -> list[dict]:
    """Business department directory; historical-only buckets are not choices."""
    scope = build_crm_sales_org_scope()
    if not scope["configured"]:
        return []
    allowed_ids = {int(dept_id) for dept_id in department_ids} if department_ids is not None else None
    historical_department_id = scope["department_id_by_key"].get(CRM_SALES_ORG_OTHER_DEPARTMENT_ID)
    rows = []
    for row in scope["departments"]:
        department_id = int(row["deptId"])
        if allowed_ids is not None and department_id not in allowed_ids:
            continue
        if department_id == historical_department_id and not scope["department_user_ids"].get(department_id):
            continue
        rows.append(dict(row))
    return rows


def get_crm_sales_org_department_rows_for_user_ids(
    user_ids: Iterable[str],
    *,
    department_ids: set[int] | None = None,
) -> dict[str, list[dict]]:
    normalized_user_ids = {
        _normalize_id(user_id)
        for user_id in user_ids
        if _normalize_id(user_id)
    }
    scope = build_crm_sales_org_scope()
    if not scope["configured"]:
        return {}
    allowed_ids = set(scope["department_ids"])
    if department_ids is not None:
        allowed_ids &= {int(dept_id) for dept_id in department_ids}
    department_by_id = {int(row["deptId"]): dict(row) for row in scope["departments"]}
    rows_by_user: dict[str, list[dict]] = {user_id: [] for user_id in normalized_user_ids}
    for user_id in normalized_user_ids:
        for department_id in sorted(
            set(scope["employee_department_ids"].get(user_id, set())) & allowed_ids,
            key=lambda item: scope["department_order"].get(int(item), 10_000_000),
        ):
            row = department_by_id.get(int(department_id))
            if row is not None:
                member = scope["employee_department_members"].get(user_id, {}).get(int(department_id), {})
                rows_by_user[user_id].append({
                    **dict(row),
                    "memberLevel": member.get("memberLevel") or CRM_SALES_ORG_DEFAULT_MEMBER_LEVEL,
                    "memberLevelOrder": CRM_SALES_ORG_MEMBER_LEVEL_ORDER.get(
                        member.get("memberLevel") or CRM_SALES_ORG_DEFAULT_MEMBER_LEVEL,
                        99,
                    ),
                    "memberOrder": _sales_org_int(member.get("memberOrder"), 0),
                })
    return rows_by_user


def get_crm_sales_org_user_ids_for_department_ids(department_ids: set[int] | None = None) -> set[str]:
    scope = build_crm_sales_org_scope()
    if not scope["configured"]:
        return set()
    if department_ids is None:
        return set(scope["user_ids"])
    user_ids: set[str] = set()
    for department_id in {int(dept_id) for dept_id in department_ids}:
        user_ids.update(scope["department_user_ids"].get(department_id, set()))
    return user_ids


def get_crm_sales_org_related_users_by_province() -> dict[str, list[dict]]:
    from .sales_territories import assignment_map
    if CrmSalesOrgSetting.objects.filter(setting_key='sales-territories').exists():
        from .region_directory import local_snapshot
        directory = local_snapshot()
        if directory is None:
            return {}
        assignments = assignment_map(directory)
        result = defaultdict(list)
        for employee in Employee.objects.filter(user_id__in=get_crm_sales_org_user_ids_for_department_ids(), status=Employee.STATUS_ACTIVE, account_status=Employee.ACCOUNT_ENABLED):
            for code in assignments.get(employee.user_id, []):
                row = directory.by_code.get(code)
                if row and row['level'] == 'province':
                    result[row['name']].append({'userId': employee.user_id, 'name': employee.name})
        return dict(result)
    return {}


def get_user_crm_scope(user_id: str, *, system_admin_access: bool = False) -> dict:
    normalized_user_id = _normalize_id(user_id)
    valid_rule_scope_types = [
        CRM_SCOPE_DEPARTMENT,
        CRM_SCOPE_DEPARTMENT_WITH_SUB,
        CRM_SCOPE_EMPLOYEE,
        CRM_SCOPE_EXCLUDED_EMPLOYEE,
    ]
    rules = list(
        CrmPermissionRule.objects.filter(scope_type__in=valid_rule_scope_types)
        .only("permission", "scope_type", "target_id")
    )
    custom_scope = build_crm_sales_org_scope()
    if custom_scope["configured"]:
        enabled_department_ids = set(custom_scope["department_ids"])
        if not normalized_user_id:
            return _empty_crm_scope(normalized_user_id, enabled_department_ids)

        permission = ""
        if system_admin_access:
            permission = _max_permission(permission, CRM_PERMISSION_ADMIN)
        has_attendance_permission = permission == CRM_PERMISSION_ADMIN
        has_opportunity_readonly_permission = False
        has_solution_permission = False

        user_department_ids = {
            int(dept_id)
            for dept_id in DepartmentEmployee.objects.filter(employee_id=normalized_user_id)
            .values_list("department_id", flat=True)
        }
        user_department_and_ancestor_ids = _department_ids_with_ancestors(user_department_ids) if any(
            rule.scope_type == CRM_SCOPE_DEPARTMENT_WITH_SUB for rule in rules
        ) else set(user_department_ids)
        excluded_permissions = _excluded_permissions_for_user(rules, normalized_user_id)

        for rule in rules:
            if rule.scope_type == CRM_SCOPE_EXCLUDED_EMPLOYEE or rule.permission in excluded_permissions:
                continue
            if rule.permission == CRM_PERMISSION_USER:
                continue
            if not _rule_matches_user(
                rule,
                normalized_user_id,
                user_department_ids=user_department_ids,
                user_department_and_ancestor_ids=user_department_and_ancestor_ids,
            ):
                continue
            if rule.permission == CRM_PERMISSION_ATTENDANCE:
                has_attendance_permission = True
                continue
            if rule.permission == CRM_PERMISSION_OPPORTUNITY:
                has_opportunity_readonly_permission = True
                continue
            if rule.permission == CRM_PERMISSION_SOLUTION:
                has_solution_permission = True
                continue
            permission = _max_permission(permission, rule.permission)

        own_department_ids = set(custom_scope["employee_department_ids"].get(normalized_user_id, set()))
        business_owner_user_ids = set(custom_scope["business_owner_user_ids_by_user"].get(normalized_user_id, set()))
        has_custom_sales_scope = (
            normalized_user_id in custom_scope["user_ids"]
            or bool(custom_scope["supervised_user_ids_by_user"].get(normalized_user_id, set()))
            or bool(custom_scope["leader_user_ids_by_user"].get(normalized_user_id, set()))
            or bool(custom_scope["deputy_user_ids_by_user"].get(normalized_user_id, set()))
            or bool(custom_scope["mentor_user_ids_by_user"].get(normalized_user_id, set()))
            or bool(business_owner_user_ids)
        )
        if permission != CRM_PERMISSION_ADMIN and has_custom_sales_scope:
            permission = _max_permission(permission, CRM_PERMISSION_USER)

        effective_permission = permission or (
            CRM_PERMISSION_ATTENDANCE
            if has_attendance_permission
            else CRM_PERMISSION_OPPORTUNITY
            if has_opportunity_readonly_permission
            else CRM_PERMISSION_SOLUTION
            if has_solution_permission
            else ""
        )
        is_admin = permission == CRM_PERMISSION_ADMIN
        can_access_crm = (
            permission in {CRM_PERMISSION_ADMIN, CRM_PERMISSION_USER}
            or has_attendance_permission
            or has_opportunity_readonly_permission
            or has_solution_permission
        )
        can_view_all_opportunities = is_admin or has_opportunity_readonly_permission
        can_view_all_visits = is_admin or has_attendance_permission
        accessible_user_ids: set[str] = set()
        managed_department_ids: set[int] = set()
        if is_admin:
            accessible_user_ids.update(custom_scope["user_ids"])
            accessible_department_ids = set(enabled_department_ids)
        elif permission == CRM_PERMISSION_USER:
            if normalized_user_id in custom_scope["user_ids"]:
                accessible_user_ids.add(normalized_user_id)
            managed_department_ids.update(custom_scope["supervised_department_ids_by_user"].get(normalized_user_id, set()))
            managed_department_ids.update(custom_scope["leader_department_ids_by_user"].get(normalized_user_id, set()))
            managed_department_ids.update(custom_scope["deputy_department_ids_by_user"].get(normalized_user_id, set()))
            managed_department_ids.update(custom_scope["mentor_department_ids_by_user"].get(normalized_user_id, set()))
            accessible_user_ids.update(custom_scope["supervised_user_ids_by_user"].get(normalized_user_id, set()))
            accessible_user_ids.update(custom_scope["leader_user_ids_by_user"].get(normalized_user_id, set()))
            accessible_user_ids.update(custom_scope["deputy_user_ids_by_user"].get(normalized_user_id, set()))
            accessible_user_ids.update(custom_scope["mentor_user_ids_by_user"].get(normalized_user_id, set()))
            accessible_user_ids &= set(custom_scope["user_ids"])
            accessible_department_ids = (set(own_department_ids) | managed_department_ids) & set(enabled_department_ids)
        else:
            accessible_department_ids = set()

        accessible_names = {
            name
            for name in Employee.objects.filter(
                user_id__in=accessible_user_ids,
                status=Employee.STATUS_ACTIVE,
                account_status=Employee.ACCOUNT_ENABLED,
            ).values_list("name", flat=True)
            if str(name or "").strip()
        } if accessible_user_ids else set()

        department_name_by_id = custom_scope["department_name_by_id"]
        return {
            "user_id": normalized_user_id,
            "permission": effective_permission,
            "is_admin": is_admin,
            "has_attendance_permission": has_attendance_permission,
            "has_opportunity_readonly_permission": has_opportunity_readonly_permission,
            "has_solution_permission": has_solution_permission,
            "has_business_opportunity_access": bool(business_owner_user_ids),
            "has_business_customer_full_access": bool(business_owner_user_ids),
            "can_access_crm": can_access_crm,
            "can_view_all_opportunities": can_view_all_opportunities,
            "can_view_all_visits": can_view_all_visits,
            "can_manage_crm": is_admin,
            "enabled_department_ids": enabled_department_ids,
            "enabled_department_names": {
                name
                for dept_id, name in department_name_by_id.items()
                if dept_id in enabled_department_ids
            },
            "own_department_ids": own_department_ids,
            "managed_department_ids": managed_department_ids,
            "accessible_department_ids": accessible_department_ids,
            "accessible_department_names": {
                name
                for dept_id, name in department_name_by_id.items()
                if dept_id in accessible_department_ids
            },
            "accessible_user_ids": accessible_user_ids,
            "accessible_names": accessible_names,
            "business_owner_user_ids": business_owner_user_ids,
        }

    enabled_department_ids: set[int] = set()
    for rule in rules:
        if rule.permission != CRM_PERMISSION_USER or rule.scope_type != CRM_SCOPE_DEPARTMENT:
            continue
        try:
            enabled_department_ids.add(int(_normalize_id(rule.target_id)))
        except (TypeError, ValueError):
            continue
    if not normalized_user_id:
        return _empty_crm_scope(normalized_user_id, enabled_department_ids)

    departments = list(Department.objects.all().only("dept_id", "name", "parent_dept_id", "manager_user_id"))
    children_by_parent: dict[int | None, list[int]] = defaultdict(list)
    department_name_by_id: dict[int, str] = {}
    direct_managed_department_ids: set[int] = set()
    for department in departments:
        dept_id = int(department.dept_id)
        parent_dept_id = int(department.parent_dept_id) if department.parent_dept_id is not None else None
        children_by_parent[parent_dept_id].append(dept_id)
        if department.name:
            department_name_by_id[dept_id] = department.name
        if _normalize_id(department.manager_user_id) == normalized_user_id:
            direct_managed_department_ids.add(dept_id)

    managed_department_ids = _collect_descendant_department_ids(
        direct_managed_department_ids,
        children_by_parent,
    )

    permission = ""
    if system_admin_access:
        permission = _max_permission(permission, CRM_PERMISSION_ADMIN)
    has_attendance_permission = permission == CRM_PERMISSION_ADMIN
    has_opportunity_readonly_permission = False
    has_solution_permission = False

    user_department_ids = {
        int(dept_id)
        for dept_id in DepartmentEmployee.objects.filter(employee_id=normalized_user_id)
        .values_list("department_id", flat=True)
    }
    user_department_and_ancestor_ids = _department_ids_with_ancestors(user_department_ids) if any(
        rule.scope_type == CRM_SCOPE_DEPARTMENT_WITH_SUB for rule in rules
    ) else set(user_department_ids)
    excluded_permissions = _excluded_permissions_for_user(rules, normalized_user_id)

    for rule in rules:
        if rule.scope_type == CRM_SCOPE_EXCLUDED_EMPLOYEE or rule.permission in excluded_permissions:
            continue
        if not _rule_matches_user(
            rule,
            normalized_user_id,
            user_department_ids=user_department_ids,
            user_department_and_ancestor_ids=user_department_and_ancestor_ids,
        ):
            continue
        if rule.permission == CRM_PERMISSION_ATTENDANCE:
            has_attendance_permission = True
            continue
        if rule.permission == CRM_PERMISSION_OPPORTUNITY:
            has_opportunity_readonly_permission = True
            continue
        if rule.permission == CRM_PERMISSION_SOLUTION:
            has_solution_permission = True
            continue
        permission = _max_permission(permission, rule.permission)

    if not permission and (user_department_ids & enabled_department_ids):
        permission = _max_permission(permission, CRM_PERMISSION_USER)

    if not permission and (managed_department_ids & enabled_department_ids):
        permission = _max_permission(permission, CRM_PERMISSION_USER)

    effective_permission = permission or (
        CRM_PERMISSION_ATTENDANCE
        if has_attendance_permission
        else CRM_PERMISSION_OPPORTUNITY
        if has_opportunity_readonly_permission
        else CRM_PERMISSION_SOLUTION
        if has_solution_permission
        else ""
    )
    is_admin = permission == CRM_PERMISSION_ADMIN
    can_access_crm = (
        permission in {CRM_PERMISSION_ADMIN, CRM_PERMISSION_USER}
        or has_attendance_permission
        or has_opportunity_readonly_permission
        or has_solution_permission
    )
    can_view_all_opportunities = is_admin or has_opportunity_readonly_permission
    can_view_all_visits = is_admin or has_attendance_permission
    if is_admin:
        accessible_department_ids = set(enabled_department_ids)
    elif permission == CRM_PERMISSION_USER:
        accessible_department_ids = (user_department_ids | managed_department_ids) & enabled_department_ids
    else:
        accessible_department_ids = set()

    accessible_user_ids: set[str] = set()
    if permission in {CRM_PERMISSION_ADMIN, CRM_PERMISSION_USER}:
        accessible_user_ids.add(normalized_user_id)
    if is_admin:
        employee_department_ids = enabled_department_ids
    else:
        employee_department_ids = managed_department_ids & enabled_department_ids
    if employee_department_ids:
        accessible_user_ids.update(
            str(employee_id)
            for employee_id in DepartmentEmployee.objects.filter(
                department_id__in=employee_department_ids,
                employee__status=Employee.STATUS_ACTIVE,
                employee__account_status=Employee.ACCOUNT_ENABLED,
            )
            .values_list("employee_id", flat=True)
            if str(employee_id).strip()
        )

    accessible_names = {
        name
        for name in Employee.objects.filter(
            user_id__in=accessible_user_ids,
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        ).values_list("name", flat=True)
        if str(name or "").strip()
    } if accessible_user_ids else set()

    return {
        "user_id": normalized_user_id,
        "permission": effective_permission,
        "is_admin": is_admin,
        "has_attendance_permission": has_attendance_permission,
        "has_opportunity_readonly_permission": has_opportunity_readonly_permission,
        "has_solution_permission": has_solution_permission,
        "has_business_opportunity_access": False,
        "has_business_customer_full_access": False,
        "can_access_crm": can_access_crm,
        "can_view_all_opportunities": can_view_all_opportunities,
        "can_view_all_visits": can_view_all_visits,
        "can_manage_crm": is_admin,
        "enabled_department_ids": enabled_department_ids,
        "enabled_department_names": {
            name
            for dept_id, name in department_name_by_id.items()
            if dept_id in enabled_department_ids
        },
        "own_department_ids": user_department_ids,
        "managed_department_ids": managed_department_ids,
        "accessible_department_ids": accessible_department_ids,
        "accessible_department_names": {
            name
            for dept_id, name in department_name_by_id.items()
            if dept_id in accessible_department_ids
        },
        "accessible_user_ids": accessible_user_ids,
        "accessible_names": accessible_names,
        "business_owner_user_ids": set(),
    }


def get_user_crm_permission(user_id: str, *, system_admin_access: bool = False) -> str:
    return str(get_user_crm_scope(user_id, system_admin_access=system_admin_access)["permission"])


def get_crm_permission_user_ids(permission: str) -> set[str]:
    normalized_permission = _normalize_id(permission)
    if not _valid_permission(normalized_permission):
        return set()

    rules = list(
        CrmPermissionRule.objects.filter(permission=normalized_permission)
        .only("scope_type", "target_id")
    )
    direct_user_ids = {
        _normalize_id(rule.target_id)
        for rule in rules
        if rule.scope_type == CRM_SCOPE_EMPLOYEE and _normalize_id(rule.target_id)
    }
    excluded_user_ids = {
        _normalize_id(rule.target_id)
        for rule in rules
        if rule.scope_type == CRM_SCOPE_EXCLUDED_EMPLOYEE and _normalize_id(rule.target_id)
    }

    department_ids: set[int] = set()
    descendant_root_ids: set[int] = set()
    for rule in rules:
        if rule.scope_type not in {CRM_SCOPE_DEPARTMENT, CRM_SCOPE_DEPARTMENT_WITH_SUB}:
            continue
        try:
            department_id = int(_normalize_id(rule.target_id))
        except (TypeError, ValueError):
            continue
        if rule.scope_type == CRM_SCOPE_DEPARTMENT_WITH_SUB:
            descendant_root_ids.add(department_id)
        else:
            department_ids.add(department_id)

    if descendant_root_ids:
        children_by_parent: dict[int | None, list[int]] = defaultdict(list)
        for department_id, parent_department_id in Department.objects.values_list("dept_id", "parent_dept_id"):
            children_by_parent[
                int(parent_department_id) if parent_department_id is not None else None
            ].append(int(department_id))
        department_ids.update(_collect_descendant_department_ids(descendant_root_ids, children_by_parent))

    if department_ids:
        direct_user_ids.update(
            str(user_id)
            for user_id in DepartmentEmployee.objects.filter(department_id__in=department_ids)
            .values_list("employee_id", flat=True)
            if str(user_id or "").strip()
        )

    candidate_ids = direct_user_ids - excluded_user_ids
    if not candidate_ids:
        return set()
    return {
        str(user_id)
        for user_id in Employee.objects.filter(
            user_id__in=candidate_ids,
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        ).values_list("user_id", flat=True)
        if str(user_id or "").strip()
    }


def _excluded_permissions_for_user(rules: Iterable[CrmPermissionRule], user_id: str) -> set[str]:
    normalized_user_id = _normalize_id(user_id)
    if not normalized_user_id:
        return set()
    return {
        rule.permission
        for rule in rules
        if (
            rule.scope_type == CRM_SCOPE_EXCLUDED_EMPLOYEE
            and _valid_permission(rule.permission)
            and _normalize_id(rule.target_id) == normalized_user_id
        )
    }


def _rule_matches_user(
    rule: CrmPermissionRule,
    user_id: str,
    *,
    user_department_ids: set[int],
    user_department_and_ancestor_ids: set[int] | None = None,
) -> bool:
    target_id = _normalize_id(rule.target_id)
    if not target_id:
        return False
    if rule.scope_type == CRM_SCOPE_EMPLOYEE:
        return target_id == user_id
    if rule.scope_type == CRM_SCOPE_EXCLUDED_EMPLOYEE:
        return target_id == user_id
    if rule.scope_type in {CRM_SCOPE_DEPARTMENT, CRM_SCOPE_DEPARTMENT_WITH_SUB}:
        try:
            dept_id = int(target_id)
        except (TypeError, ValueError):
            return False
        if rule.scope_type == CRM_SCOPE_DEPARTMENT_WITH_SUB:
            return dept_id in (user_department_and_ancestor_ids or user_department_ids)
        return dept_id in user_department_ids
    return False


def serialize_crm_permission_rule(rule: CrmPermissionRule) -> dict:
    return {
        "id": rule.id,
        "permission": rule.permission,
        "permissionLabel": CRM_PERMISSION_LABELS.get(rule.permission, rule.permission),
        "scopeType": rule.scope_type,
        "scopeLabel": CRM_SCOPE_LABELS.get(rule.scope_type, rule.scope_type),
        "targetId": rule.target_id,
        "targetName": rule.target_name,
        "sortOrder": rule.sort_order,
        "createdBy": rule.created_by,
        "createdAt": rule.created_at.isoformat() if rule.created_at else "",
        "updatedAt": rule.updated_at.isoformat() if rule.updated_at else "",
    }


def list_crm_permission_rules() -> list[dict]:
    return [
        serialize_crm_permission_rule(rule)
        for rule in CrmPermissionRule.objects.filter(
            scope_type__in=[
                CRM_SCOPE_DEPARTMENT,
                CRM_SCOPE_DEPARTMENT_WITH_SUB,
                CRM_SCOPE_EMPLOYEE,
                CRM_SCOPE_EXCLUDED_EMPLOYEE,
            ],
        )
    ]


def get_legacy_crm_enabled_department_ids() -> set[int]:
    department_ids: set[int] = set()
    for target_id in CrmPermissionRule.objects.filter(
        scope_type=CRM_SCOPE_DEPARTMENT,
        permission=CRM_PERMISSION_USER,
    ).values_list("target_id", flat=True):
        try:
            department_ids.add(int(_normalize_id(target_id)))
        except (TypeError, ValueError):
            continue
    return department_ids


def get_legacy_crm_enabled_department_order() -> dict[int, int]:
    order_map: dict[int, int] = {}
    for target_id, sort_order in CrmPermissionRule.objects.filter(
        scope_type=CRM_SCOPE_DEPARTMENT,
        permission=CRM_PERMISSION_USER,
    ).order_by("sort_order", "target_name", "target_id").values_list("target_id", "sort_order"):
        try:
            dept_id = int(_normalize_id(target_id))
        except (TypeError, ValueError):
            continue
        order_map.setdefault(dept_id, int(sort_order or 0))
    return order_map


def get_crm_enabled_department_ids() -> set[int]:
    custom_scope = build_crm_sales_org_scope()
    if custom_scope["configured"]:
        return set(custom_scope["department_ids"])
    return get_legacy_crm_enabled_department_ids()


def get_crm_enabled_department_order() -> dict[int, int]:
    custom_scope = build_crm_sales_org_scope()
    if custom_scope["configured"]:
        return dict(custom_scope["department_order"])
    return get_legacy_crm_enabled_department_order()


def sort_departments_by_crm_order(departments: Iterable[Department]) -> list[Department]:
    order_map = get_crm_enabled_department_order()
    return sorted(
        list(departments),
        key=lambda department: (
            order_map.get(int(department.dept_id), 10_000_000),
            str(department.name or ""),
            int(department.dept_id),
        ),
    )


def get_user_own_department_ids(user_id: str) -> set[int]:
    normalized_user_id = _normalize_id(user_id)
    if not normalized_user_id:
        return set()
    return {
        int(dept_id)
        for dept_id in DepartmentEmployee.objects.filter(employee_id=normalized_user_id)
        .values_list("department_id", flat=True)
    }


def get_managed_department_ids(user_id: str, *, include_self_departments: bool = False) -> set[int]:
    normalized_user_id = _normalize_id(user_id)
    if not normalized_user_id:
        return set()
    direct_department_ids = {
        int(dept_id)
        for dept_id in Department.objects.filter(manager_user_id=normalized_user_id)
        .values_list("dept_id", flat=True)
    }
    if include_self_departments:
        direct_department_ids.update(get_user_own_department_ids(normalized_user_id))
    if not direct_department_ids:
        return set()
    children_by_parent: dict[int | None, list[int]] = defaultdict(list)
    for dept_id, parent_dept_id in Department.objects.values_list("dept_id", "parent_dept_id"):
        children_by_parent[parent_dept_id].append(int(dept_id))
    result: set[int] = set()
    queue: deque[int] = deque(direct_department_ids)
    while queue:
        dept_id = int(queue.popleft())
        if dept_id in result:
            continue
        result.add(dept_id)
        queue.extend(children_by_parent.get(dept_id, []))
    return result


def get_user_crm_accessible_department_ids(user_id: str, *, system_admin_access: bool = False) -> set[int]:
    return set(get_user_crm_scope(user_id, system_admin_access=system_admin_access)["accessible_department_ids"])


def get_user_crm_accessible_user_ids(user_id: str, *, system_admin_access: bool = False) -> set[str]:
    return set(get_user_crm_scope(user_id, system_admin_access=system_admin_access)["accessible_user_ids"])


def get_user_crm_accessible_names(user_id: str, *, system_admin_access: bool = False) -> set[str]:
    return set(get_user_crm_scope(user_id, system_admin_access=system_admin_access)["accessible_names"])


def get_crm_enabled_departments() -> list[Department]:
    department_ids = get_crm_enabled_department_ids()
    if not department_ids:
        return []
    return sort_departments_by_crm_order(Department.objects.filter(dept_id__in=department_ids))


def get_user_crm_department_ids(user_id: str, *, system_admin_access: bool = False) -> set[int]:
    enabled_department_ids = get_crm_enabled_department_ids()
    if not enabled_department_ids:
        return set()
    normalized_user_id = _normalize_id(user_id)
    if not normalized_user_id:
        return set()
    scope = get_user_crm_scope(normalized_user_id, system_admin_access=system_admin_access)
    if (
        scope["is_admin"]
        or scope["can_view_all_visits"]
    ):
        return enabled_department_ids
    if build_crm_sales_org_scope()["configured"]:
        return set(scope["accessible_department_ids"])
    user_department_ids = set(
        DepartmentEmployee.objects.filter(employee_id=normalized_user_id)
        .values_list("department_id", flat=True)
    )
    return {int(dept_id) for dept_id in user_department_ids if int(dept_id) in enabled_department_ids}


def get_user_crm_departments(user_id: str, *, system_admin_access: bool = False) -> list[Department]:
    department_ids = get_user_crm_department_ids(user_id, system_admin_access=system_admin_access)
    if not department_ids:
        return []
    return sort_departments_by_crm_order(Department.objects.filter(dept_id__in=department_ids))


def replace_crm_permission_rules(
    items: Iterable[dict],
    *,
    actor_user_id: str = "",
) -> list[dict]:
    normalized_items = _normalize_permission_items(items)
    _validate_permission_targets(normalized_items)
    actor_user_id = _normalize_id(actor_user_id)
    with transaction.atomic():
        CrmPermissionRule.objects.all().delete()
        CrmPermissionRule.objects.bulk_create(
            [
                CrmPermissionRule(
                    permission=item["permission"],
                    scope_type=item["scope_type"],
                    target_id=item["target_id"],
                    target_name=item["target_name"],
                    sort_order=item["sort_order"],
                    created_by=actor_user_id,
                )
                for item in normalized_items
            ],
        )
        from .attendance_management import sync_attendance_roster
        transaction.on_commit(sync_attendance_roster)
    return list_crm_permission_rules()


def _normalize_permission_items(
    items: Iterable[dict],
) -> list[dict]:
    normalized: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError(f"第{index + 1}条权限规则格式错误")
        permission = _normalize_id(item.get("permission"))
        scope_type = _normalize_id(item.get("scopeType") or item.get("scope_type"))
        target_id = _normalize_id(item.get("targetId") or item.get("target_id"))
        if not (_valid_permission(permission) and _valid_scope(scope_type) and target_id):
            raise ValueError(f"第{index + 1}条权限规则缺少有效的权限、范围或目标")
        if permission == CRM_PERMISSION_USER and scope_type != CRM_SCOPE_DEPARTMENT:
            raise ValueError("CRM销售管理权限只能按部门分配")
        if scope_type == CRM_SCOPE_EXCLUDED_EMPLOYEE and permission == CRM_PERMISSION_USER:
            raise ValueError("CRM销售管理权限不能使用排除人员")
        key = (permission, scope_type, target_id)
        if key in seen:
            raise ValueError(f"第{index + 1}条权限规则重复")
        seen.add(key)
        normalized.append(
            {
                "permission": permission,
                "scope_type": scope_type,
                "target_id": target_id,
                "target_name": _resolve_target_name(scope_type, target_id, item.get("targetName") or item.get("target_name")),
                "sort_order": _normalize_sort_order(
                    item.get("sortOrder") if item.get("sortOrder") is not None else item.get("sort_order"),
                    index,
                ),
            }
        )
    return normalized


def _validate_permission_targets(items: list[dict]) -> None:
    department_target_ids: set[int] = set()
    for item in items:
        if item["scope_type"] not in {CRM_SCOPE_DEPARTMENT, CRM_SCOPE_DEPARTMENT_WITH_SUB}:
            continue
        try:
            department_target_ids.add(int(item["target_id"]))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"权限部门ID不合法：{item['target_id']}") from exc
    employee_target_ids = {
        item["target_id"]
        for item in items
        if item["scope_type"] in {CRM_SCOPE_EMPLOYEE, CRM_SCOPE_EXCLUDED_EMPLOYEE}
    }
    departments = {
        int(department.dept_id): department
        for department in Department.objects.filter(
            dept_id__in=department_target_ids,
            dept_id__lt=CRM_CUSTOM_DEPARTMENT_ID_BASE,
        )
    }
    employees = {
        employee.user_id: employee
        for employee in Employee.objects.filter(
            user_id__in=employee_target_ids,
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        )
    }
    missing_department_ids = department_target_ids - set(departments)
    if missing_department_ids:
        raise ValueError(f"权限部门不存在：{min(missing_department_ids)}")
    missing_employee_ids = employee_target_ids - set(employees)
    if missing_employee_ids:
        raise ValueError(f"权限人员不存在、已离职或已禁用：{sorted(missing_employee_ids)[0]}")
    for item in items:
        if item["scope_type"] in {CRM_SCOPE_DEPARTMENT, CRM_SCOPE_DEPARTMENT_WITH_SUB}:
            item["target_name"] = departments[int(item["target_id"])].name
        elif item["scope_type"] in {CRM_SCOPE_EMPLOYEE, CRM_SCOPE_EXCLUDED_EMPLOYEE}:
            item["target_name"] = employees[item["target_id"]].name


def _normalize_sort_order(value, fallback: int) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return max(0, int(fallback))


def _resolve_target_name(scope_type: str, target_id: str, fallback) -> str:
    if scope_type in {CRM_SCOPE_DEPARTMENT, CRM_SCOPE_DEPARTMENT_WITH_SUB}:
        try:
            department = Department.objects.filter(dept_id=int(target_id)).only("name").first()
        except (TypeError, ValueError):
            department = None
        return str(getattr(department, "name", "") or fallback or "").strip()
    if scope_type in {CRM_SCOPE_EMPLOYEE, CRM_SCOPE_EXCLUDED_EMPLOYEE}:
        employee = Employee.objects.filter(user_id=target_id).only("name").first()
        return str(getattr(employee, "name", "") or fallback or "").strip()
    return str(fallback or "").strip()
