"""Strict assignment rules; names are snapshots, identity always uses Auth IDs."""
from copy import deepcopy


def department_managers(departments, employees, department_id):
    return set(ordered_department_managers(departments, employees, department_id))


def ordered_department_managers(departments, employees, department_id):
    """Use the nearest configured supervisors in directory order."""
    visited = set()
    while department_id and department_id not in visited:
        visited.add(department_id)
        department = departments.get(department_id)
        if not department:
            break
        configured = department.get("managerUserIds") or []
        if configured:
            return [uid for uid in map(str, configured) if uid in employees]
        department_id = str(department.get("parentDeptId") or "")
    return []


def reimbursement_workflow(workflow, employees):
    """Build the reviewed business configuration from unique, active Auth users."""
    ids = {}
    for name in ("金丽丽", "邹彦", "李四灵", "尤吉敏"):
        matches = [uid for uid, row in employees.items() if row.get("name") == name]
        if len(matches) != 1:
            raise ValueError(f"{name}必须在有效组织目录中唯一匹配")
        ids[name] = matches[0]
    nodes = {node["id"]: deepcopy(node) for node in workflow}
    if set(nodes) not in ({"apply", "department", "finance", "payment", "result-cc", "archive"}, {"apply", "department", "finance", "finance-review", "payment", "result-cc", "archive"}):
        raise ValueError("当前流程不是标准报销流程，请人工核对，禁止覆盖自定义流程")
    nodes["department"].update(assignmentRule="departmentManager", assigneeIds=[], assigneeNames=[], description="对应部门主管审批；子组未设置主管时沿组织上级查找")
    initial = {**nodes["finance"], "name": "财务初审", "assigneeIds": [ids["金丽丽"]], "assigneeNames": ["金丽丽"], "description": "金丽丽初审", "required": True}
    review = {**initial, "id": "finance-review", "name": "财务复审", "assigneeIds": [ids["邹彦"]], "assigneeNames": ["邹彦"], "description": "邹彦复审"}
    nodes["payment"].update(assignmentRule="company", assigneeIds=[], assigneeNames=[], required=True, description="迈杰：李四灵；优学、宝诺：尤吉敏", companyAssignees={
        "杭州迈杰教育科技有限公司": ids["李四灵"],
        "浙江优学时代教育装备有限公司": ids["尤吉敏"],
        "杭州宝诺智能科技有限公司": ids["尤吉敏"],
    })
    return [nodes["apply"], nodes["department"], initial, review, nodes["payment"], nodes["result-cc"], nodes["archive"]]
