from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .models import Department, DepartmentManager, DepartmentMembership, Employee, InitialDirectoryImport


def health(_request):
    return JsonResponse({"ok": True})


def health_live(_request):
    return JsonResponse({"ok": True})


def health_ready(_request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        return JsonResponse({"ok": False, "code": "DATABASE_UNAVAILABLE", "database": "unavailable"}, status=503)
    return JsonResponse({"ok": True, "database": "ok"})


@never_cache
@require_GET
def organization_directory(request):
    if request.auth_introspection.get("canManagePlatformSettings") is not True:
        return JsonResponse({"error": "当前账号没有人事组织目录查看权限。"}, status=403)
    if not InitialDirectoryImport.objects.exists():
        return JsonResponse({"error": "人事组织目录尚未初始化。"}, status=503)

    departments = list(Department.objects.values("code", "name", "pinyin", "pinyin_initials", "parent_id", "enabled"))
    employees = list(Employee.objects.filter(status=Employee.ACTIVE).values(
        "staff_id", "name", "pinyin", "pinyin_initials", "status",
    ))
    memberships = list(DepartmentMembership.objects.filter(employee__status=Employee.ACTIVE)
                       .values_list("department_id", "employee_id").order_by("department_id", "employee_id"))
    managers = list(DepartmentManager.objects.filter(employee__status=Employee.ACTIVE)
                    .values_list("department_id", "employee_id"))
    return JsonResponse({
        "departments": departments,
        "employees": employees,
        "memberships": memberships,
        "managers": managers,
    })
