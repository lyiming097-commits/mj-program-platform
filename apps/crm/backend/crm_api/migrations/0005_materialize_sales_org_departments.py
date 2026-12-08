from collections import defaultdict, deque

from django.db import migrations, transaction


CRM_CUSTOM_DEPARTMENT_ID_BASE = 900_000_000_000
CRM_SCOPE_DEPARTMENT = "department"
CRM_SCOPE_EMPLOYEE = "employee"
CRM_SALES_ORG_SETTING_KEY = "default"
EMPLOYEE_STATUS_ACTIVE = "在职"


def _normalize_id(value) -> str:
    return str(value or "").strip()


def _normalize_items(items) -> list:
    return items if isinstance(items, list) else []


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


def _sales_department_keys(items: list[dict]) -> list[str]:
    keys = []
    for region in items:
        if not isinstance(region, dict):
            continue
        for department in _normalize_items(region.get("departments")):
            if not isinstance(department, dict):
                continue
            department_key = _normalize_id(department.get("id"))
            if department_key:
                keys.append(department_key)
    return keys


def _ensure_sales_department_identity_map(SalesDepartmentIdentity, items: list[dict]) -> dict[str, int]:
    department_keys = _sales_department_keys(items)
    if not department_keys:
        return {}
    identity_map = {
        row.department_key: int(row.department_id)
        for row in SalesDepartmentIdentity.objects.filter(department_key__in=department_keys)
    }
    missing_keys = [key for key in department_keys if key not in identity_map]
    if missing_keys:
        identities = list(SalesDepartmentIdentity.objects.order_by("department_id"))
        next_department_id = max(
            [CRM_CUSTOM_DEPARTMENT_ID_BASE - 1, *(int(row.department_id) for row in identities)],
        ) + 1
        for department_key in missing_keys:
            identity = SalesDepartmentIdentity.objects.create(
                department_key=department_key,
                department_id=next_department_id,
            )
            identity_map[department_key] = int(identity.department_id)
            next_department_id += 1
    return {key: identity_map[key] for key in department_keys}


def _collect_descendant_department_ids(department_ids, children_by_parent) -> set[int]:
    result = set()
    queue = deque(int(dept_id) for dept_id in department_ids)
    while queue:
        dept_id = int(queue.popleft())
        if dept_id in result:
            continue
        result.add(dept_id)
        queue.extend(children_by_parent.get(dept_id, []))
    return result


def materialize_sales_org_departments(apps, schema_editor):
    Department = apps.get_model("crm_api", "Department")
    DepartmentEmployee = apps.get_model("crm_api", "DepartmentEmployee")
    Employee = apps.get_model("crm_api", "Employee")
    SalesDepartmentIdentity = apps.get_model("crm_api", "CrmSalesDepartmentIdentity")
    SalesOrgSetting = apps.get_model("crm_api", "CrmSalesOrgSetting")

    setting = SalesOrgSetting.objects.filter(setting_key=CRM_SALES_ORG_SETTING_KEY).first()
    items = _normalize_items(setting.items if setting is not None else [])
    if not items:
        return

    department_identity_map = _ensure_sales_department_identity_map(SalesDepartmentIdentity, items)
    employees = {
        employee.user_id: employee
        for employee in Employee.objects.filter(status=EMPLOYEE_STATUS_ACTIVE).only("user_id", "name")
    }

    root_department_ids = set()
    for region in items:
        if not isinstance(region, dict):
            continue
        for department in _normalize_items(region.get("departments")):
            if not isinstance(department, dict):
                continue
            for source in _normalize_items(department.get("sources")):
                if not isinstance(source, dict):
                    continue
                if _normalize_id(source.get("type")) != CRM_SCOPE_DEPARTMENT:
                    continue
                try:
                    root_department_ids.add(int(_normalize_id(source.get("targetId") or source.get("target_id"))))
                except (TypeError, ValueError):
                    pass

    children_by_parent = defaultdict(list)
    if root_department_ids:
        for dept_id, parent_dept_id in (
            Department.objects
            .filter(dept_id__lt=CRM_CUSTOM_DEPARTMENT_ID_BASE)
            .values_list("dept_id", "parent_dept_id")
        ):
            parent_id = int(parent_dept_id) if parent_dept_id is not None else None
            children_by_parent[parent_id].append(int(dept_id))
    descendant_department_ids_by_root = {
        department_id: _collect_descendant_department_ids({department_id}, children_by_parent)
        for department_id in root_department_ids
    }

    all_source_department_ids = set()
    for department_ids in descendant_department_ids_by_root.values():
        all_source_department_ids.update(department_ids)
    department_employee_ids_by_department = defaultdict(set)
    if all_source_department_ids:
        for department_id, employee_id in (
            DepartmentEmployee.objects
            .filter(department_id__in=all_source_department_ids)
            .values_list("department_id", "employee_id")
        ):
            user_id = _normalize_id(employee_id)
            if user_id and user_id in employees:
                department_employee_ids_by_department[int(department_id)].add(user_id)

    department_rows = []
    relation_pairs = set()
    for region in items:
        if not isinstance(region, dict):
            continue
        supervisor_user_id = _normalize_id(region.get("supervisorUserId") or region.get("supervisor_user_id"))
        for department in _normalize_items(region.get("departments")):
            if not isinstance(department, dict):
                continue
            department_key = _normalize_id(department.get("id"))
            if department_key not in department_identity_map:
                continue
            department_id = int(department_identity_map[department_key])
            department_name = _normalize_id(department.get("name")) or str(department_id)
            excluded_user_ids = {
                _normalize_id(user_id)
                for user_id in (department.get("excludedUserIds") if isinstance(department.get("excludedUserIds"), list) else [])
                if _normalize_id(user_id)
            }
            user_ids = set()
            for source in _normalize_items(department.get("sources")):
                if not isinstance(source, dict):
                    continue
                source_type = _normalize_id(source.get("type"))
                target_id = _normalize_id(source.get("targetId") or source.get("target_id"))
                if not source_type or not target_id:
                    continue
                if source_type == CRM_SCOPE_EMPLOYEE:
                    if target_id in employees:
                        user_ids.add(target_id)
                elif source_type == CRM_SCOPE_DEPARTMENT:
                    try:
                        root_department_id = int(target_id)
                    except (TypeError, ValueError):
                        continue
                    include_sub_departments = _sales_org_bool(
                        source.get("includeSubDepartments")
                        if "includeSubDepartments" in source
                        else source.get("include_sub_departments"),
                        default=True,
                    )
                    source_department_ids = (
                        descendant_department_ids_by_root.get(root_department_id, {root_department_id})
                        if include_sub_departments
                        else {root_department_id}
                    )
                    for source_department_id in source_department_ids:
                        user_ids.update(department_employee_ids_by_department.get(int(source_department_id), set()))
            user_ids = {user_id for user_id in user_ids if user_id and user_id not in excluded_user_ids}
            member_levels = department.get("memberLevels") if isinstance(department.get("memberLevels"), dict) else {}
            leader_user_ids = sorted(
                user_id
                for user_id in user_ids
                if _normalize_id(member_levels.get(user_id)) == "组长"
            )
            department_rows.append({
                "dept_id": department_id,
                "name": department_name,
                "manager_user_id": leader_user_ids[0] if leader_user_ids else supervisor_user_id,
            })
            for user_id in user_ids:
                relation_pairs.add((department_id, user_id))

    department_ids = {row["dept_id"] for row in department_rows}
    with transaction.atomic():
        DepartmentEmployee.objects.filter(department_id__gte=CRM_CUSTOM_DEPARTMENT_ID_BASE).delete()
        Department.objects.filter(dept_id__gte=CRM_CUSTOM_DEPARTMENT_ID_BASE).exclude(dept_id__in=department_ids).delete()
        for row in department_rows:
            Department.objects.update_or_create(
                dept_id=row["dept_id"],
                defaults={
                    "name": row["name"],
                    "manager_user_id": row["manager_user_id"],
                    "parent_dept_id": None,
                },
            )
        DepartmentEmployee.objects.bulk_create(
            [
                DepartmentEmployee(department_id=department_id, employee_id=user_id)
                for department_id, user_id in sorted(relation_pairs)
            ],
            ignore_conflicts=True,
        )


class Migration(migrations.Migration):

    dependencies = [
        ("crm_api", "0004_crmopportunity_cable_fields"),
    ]

    operations = [
        migrations.RunPython(materialize_sales_org_departments, migrations.RunPython.noop),
    ]
