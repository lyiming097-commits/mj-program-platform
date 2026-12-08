"""Run inside the Auth service for the one-time HR directory transfer."""

import json
import os

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mj_backend.settings")
django.setup()

from django.db import connection, transaction
from identity_api.models import Department, DepartmentEmployee, DepartmentManager, Employee, OrganizationState
from identity_api.org.organization_access import get_platform_enabled_department_ids
from identity_api.org.queries import pinyin_initials, pinyin_text


def search_fields(name):
    return {
        "name": name,
        "pinyin": pinyin_text(name),
        "pinyin_initials": pinyin_initials(name),
    }


with transaction.atomic():
    with connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")

    revision = OrganizationState.objects.get(pk=1).revision
    enabled = get_platform_enabled_department_ids()
    departments = list(Department.objects.all())
    department_ids = {department.pk for department in departments}
    employees = Employee.objects.filter(identity_source=Employee.IDENTITY_DINGTALK)
    snapshot = {
        "schema_version": 1,
        "source_revision": revision,
        "departments": [
            {
                "code": str(department.pk),
                "parent_id": str(department.parent_dept_id) if department.parent_dept_id in department_ids else None,
                "enabled": department.pk in enabled,
                **search_fields(department.name),
            }
            for department in departments
        ],
        "employees": [
            {"staff_id": employee.pk, "status": employee.status, **search_fields(employee.name)}
            for employee in employees
        ],
        "memberships": [
            {"department_id": str(department_id), "employee_id": employee_id}
            for department_id, employee_id in DepartmentEmployee.objects.filter(employee__in=employees)
            .values_list("department_id", "employee_id")
        ],
        "managers": [
            {"department_id": str(department_id), "employee_id": employee_id, "sort_order": sort_order}
            for department_id, employee_id, sort_order in DepartmentManager.objects.filter(employee__in=employees)
            .values_list("department_id", "employee_id", "sort_order")
        ],
    }

print(json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")))
