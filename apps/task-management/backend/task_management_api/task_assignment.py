"""Department assignment is distinct from people and legacy delivery recipients."""

from .models import TaskDepartment
from .task_permissions import TaskDomainError, normalize_assignees, task_source_namespace
from .department_usage import business_departments, department_display_ids


def assignment_scope(task):
    return task_source_namespace(task)[0]


def normalize_assignment(*, namespace, people, department_id, employees, departments, request, existing_department=None):
    scope, source_department_id = namespace[:2]
    if isinstance(department_id, bool) or not isinstance(department_id, (str, int, type(None))):
        raise TaskDomainError("部门格式错误", code="INVALID_ASSIGNEE_DEPARTMENT")
    assignees = normalize_assignees(people, employees=employees)
    if len(assignees) > 1:
        raise TaskDomainError("请选择一位负责人", code="INVALID_ASSIGNEES")
    raw_department = str(department_id or "").strip()
    if assignees and raw_department:
        raise TaskDomainError("只能选择一个部门或一位人员", code="ASSIGNMENT_TYPE_CONFLICT")
    if scope == "company" and assignees:
        raise TaskDomainError("公司任务只能分配给部门", code="COMPANY_ASSIGNMENT_REQUIRES_DEPARTMENT")
    if scope not in {"company", "department"} and raw_department:
        raise TaskDomainError("个人任务只能分配给人员", code="ASSIGNMENT_REQUIRES_EMPLOYEE")
    department = None
    if raw_department:
        try:
            pk = int(raw_department)
            if not 0 < pk < 2**63:
                raise ValueError
            # Full detail saves echo the existing assignment. Consolidation
            # must not prevent editing an old task or silently reassign it.
            if existing_department is not None and existing_department.pk == pk:
                return assignees, existing_department
            department = business_departments(request=request).get(pk=pk)
        except (TaskDepartment.DoesNotExist, ValueError, TypeError):
            raise TaskDomainError("所选部门不存在或已停用", code="ASSIGNEE_DEPARTMENT_NOT_FOUND") from None
        if scope == "department":
            # The source namespace is immutable even when editing a reference.
            # Absorbed physical trees share the displayed department identity.
            if not hasattr(request, "_task_assignment_display_ids"):
                request._task_assignment_display_ids = department_display_ids(departments, request=request)
            display_ids = request._task_assignment_display_ids
            if display_ids.get(source_department_id, source_department_id) == display_ids.get(pk, pk):
                raise TaskDomainError("部门不能将任务分配给本部门", code="DEPARTMENT_SELF_ASSIGNMENT")
    return assignees, department


def smallest_departments(person, departments):
    """Return the deepest actual memberships, never invent a descendant membership.

    More than one unrelated leaf remains ambiguous and requires a human choice.
    """
    by_id = {str(row.get("deptId") or row.get("id")): row for row in departments}
    members = {str(row.get("deptId") or row.get("id")) for row in person.get("departments", [])}
    members &= by_id.keys()
    ancestors = set()
    for member in members:
        current, seen = member, {member}
        while current in by_id:
            parent = str(by_id[current].get("parentDeptId") or "")
            if not parent or parent in seen:
                break
            ancestors.add(parent)
            seen.add(parent)
            current = parent
    return [by_id[member] for member in sorted(members - ancestors)]
