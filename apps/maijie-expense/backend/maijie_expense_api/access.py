"""Request-scoped organization and claim access. Never infer identity from forms."""
from .models import ExpenseClaim, ExpenseRoleAssignment, ExpenseRoleRule
from .org_client import get_auth_organization_snapshot
from .workflow_returns import active_node_actions


def user_id(request):
    return str(getattr(request, "auth_user_id", "") or "").strip()


def organization(request):
    if not hasattr(request, "expense_org"):
        departments, employees, revision = get_auth_organization_snapshot()
        request.expense_org = (
            {str(row.get("deptId") or row.get("id")): row for row in departments},
            {str(row.get("userId") or row.get("id")): row for row in employees}, revision,
        )
    return request.expense_org


def employee_departments(employee):
    return [row for row in employee.get("departments", []) if isinstance(row, dict)] if employee else []


def identity_department(request):
    _, employees, _ = organization(request)
    departments = employee_departments(employees.get(user_id(request)))
    return (str(departments[0].get("deptId") or departments[0].get("id") or ""), str(departments[0].get("name") or "")) if departments else ("", "")


def roles(request):
    if not hasattr(request, "expense_roles"):
        request.expense_roles = {role for role, _label in ExpenseRoleAssignment.ROLE_CHOICES if user_id(request) in role_members(request, role)}
    return request.expense_roles


def is_admin(request):
    return bool(getattr(request, "auth_can_use_system_admin", False)) or "admin" in roles(request)


def can_apply(request):
    return is_admin(request) or ExpenseRoleAssignment.ROLE_APPLICANT in roles(request)


def module_access_ids(request):
    """Effective app roles plus the current Auth-verified whitelist identity.

    The directory does not expose arbitrary users' whitelist capabilities. Other
    targets must have an explicit effective app role; never infer their platform
    capabilities or inherit the actor's whitelist.
    """
    ids = set().union(*(role_members(request, role) for role, _ in ExpenseRoleAssignment.ROLE_CHOICES))
    if getattr(request, "auth_can_use_system_admin", False):
        ids.add(user_id(request))
    return ids


def has_module_access(request, target_id=None):
    return str(target_id if target_id is not None else user_id(request)) in module_access_ids(request)


def role_members(request, role):
    if not hasattr(request, "expense_role_members"):
        request.expense_role_members = {}
        rules = list(ExpenseRoleRule.objects.values("role", "scope_type", "target_id"))
        if rules:
            from .views import _materialize_role_assignments
            departments, employees, _ = organization(request)
            assignments = _materialize_role_assignments(rules, list(departments.values()), list(employees.values()), "")
            members = [(assignment.user_id, assignment.role) for assignment in assignments]
        else:
            members = ExpenseRoleAssignment.objects.values_list("user_id", "role")
        # The new applicant default must not hide legacy assignments for the
        # original roles on installations that have not converted them to rules.
        if rules and all(rule["role"] == ExpenseRoleAssignment.ROLE_APPLICANT for rule in rules):
            members.extend(ExpenseRoleAssignment.objects.exclude(role=ExpenseRoleAssignment.ROLE_APPLICANT).values_list("user_id", "role"))
        for uid, assigned_role in members:
            request.expense_role_members.setdefault(assigned_role, set()).add(uid)
    return request.expense_role_members.get(role, set())


def eligible_ids(request, claim, node):
    _, employees, _ = organization(request)
    ids = {str(value) for value in node.get("assigneeIds", [])} & employees.keys()
    source = node.get("assignmentSource", "explicit")
    department_id = claim.department_id
    if not department_id:
        applicant_departments = employee_departments(employees.get(claim.applicant_id))
        department_id = str(applicant_departments[0].get("deptId") or applicant_departments[0].get("id") or "") if applicant_departments else ""
    if source == "role":
        role = node.get("assignmentRole", "approver")
        ids = role_members(request, role) & employees.keys()
        if node.get("mode") == "会签":
            ids &= set(node.get("assigneeIds", []))
        if role == "approver":
            ids = {uid for uid in ids if any(str(dept.get("deptId") or dept.get("id")) == department_id for dept in employee_departments(employees[uid]))}
    if source == "department":
        departments, _, _ = organization(request)
        ids &= {str(uid) for uid in departments.get(department_id, {}).get("managerUserIds", [])}
    if source == "explicit" and node.get("roleBoundIds"):
        revoked = set(node["roleBoundIds"]) - (role_members(request, "approver") | role_members(request, "finance"))
        ids -= revoked
    if source == "systemAdmin":
        return {user_id(request)} if bool(getattr(request, "auth_can_use_system_admin", False)) else set()
    # Legacy unassigned nodes are scoped dynamically, never globally for business approval.
    if not node.get("assigneeIds"):
        role = "finance" if node.get("stage") in {"finance", "payment"} or node.get("owner") in {"财务", "付款人"} or any(word in str(node.get("name", "")) for word in ["财务", "付款"]) else "approver"
        ids = role_members(request, role) & employees.keys()
        if role == "approver":
            ids = {uid for uid in ids if any(str(dept.get("deptId") or dept.get("id")) == department_id for dept in employee_departments(employees[uid]))}
    return ids & module_access_ids(request)


def can_approve_claim(request, claim):
    if claim.status not in {"approving", "finance", "payment"}:
        return False
    workflow = claim.workflow_snapshot or []
    node = workflow[claim.workflow_index] if claim.workflow_index < len(workflow) else {}
    if any(action.action == "approve" and action.actor_id == user_id(request) for action in active_node_actions(claim, node)):
        return False
    if claim.status == "payment" and node.get("mode") == "会签":
        if user_id(request) not in node.get("assigneeIds", []):
            return False
    elif is_admin(request):
        return True
    if user_id(request) not in eligible_ids(request, claim, node):
        return False
    return True


def can_amend_claim(request, claim):
    """Pending reviewers and effective administrators can amend active claims."""
    if request is None or not user_id(request) or claim.status not in {"approving", "finance", "payment"}:
        return False
    if getattr(claim, "payment_record", None) is not None:
        return False
    workflow = claim.workflow_snapshot or []
    node = workflow[claim.workflow_index] if 0 <= claim.workflow_index < len(workflow) else {}
    if node.get("type") != "approval":
        return False
    if is_admin(request):
        return True
    return (claim.applicant_id != user_id(request) and can_approve_claim(request, claim)
            and user_id(request) in eligible_ids(request, claim, node))


def can_view_approval_claim(request, claim):
    if is_admin(request):
        return True
    if any(action.actor_id == user_id(request) and action.action in {"approve", "return", "add_approver"} for action in claim.approval_actions.all()):
        return True
    for node in claim.workflow_snapshot or []:
        if node.get("type") == "approval" and user_id(request) in eligible_ids(request, claim, node):
            return True
    return False


def can_read_claim(request, claim):
    if claim.applicant_id == user_id(request) or is_admin(request):
        return True
    if any(row.recipient_id == user_id(request) for row in claim.cc_records.all()):
        return True
    if "finance" in roles(request) and claim.status != "draft":
        return True
    if "approver" in roles(request) and claim.status != "draft":
        department_id, _ = identity_department(request)
        _, employees, _ = organization(request)
        claim_department_ids = {str(dept.get("deptId") or dept.get("id")) for dept in employee_departments(employees.get(claim.applicant_id))}
        if department_id and (claim.department_id == department_id or not claim.department_id and department_id in claim_department_ids):
            return True
    return can_view_approval_claim(request, claim)


def can_approve(request):
    if is_admin(request) or roles(request) & {"approver", "finance"}:
        return True
    return any(can_view_approval_claim(request, claim) for claim in ExpenseClaim.objects.exclude(status="draft").prefetch_related("approval_actions"))
