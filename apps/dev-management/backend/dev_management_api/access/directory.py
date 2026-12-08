"""Minimal business-directory projection; never exposes organization management data."""


def assignment_employee(row):
    result = {key: row.get(key, "") for key in (
        "userId", "name", "rawName", "pinyin", "pinyinInitials", "avatarUrl",
    )}
    result["rawName"] = row.get("rawName") or row.get("name") or ""
    result["departments"] = [{key: department.get(key) for key in (
        "deptId", "name", "pinyin", "pinyinInitials", "departmentPathText",
    ) if key in department} for department in row.get("departments") or []]
    return result


def visible_department_tree(departments, employees, *, restricted):
    nodes = {}
    for row in departments:
        department_id = str(row.get("deptId") or row.get("id") or "").strip()
        if not department_id:
            continue
        nodes[department_id] = {
            "deptId": row.get("deptId", row.get("id")),
            "name": row.get("name", ""),
            "parentDeptId": row.get("parentDeptId"),
            "order": row.get("order", row.get("sortOrder", 0)),
            "pinyin": row.get("pinyin", ""),
            "pinyinInitials": row.get("pinyinInitials", ""),
            "children": [],
        }

    visible = set(nodes) if not restricted else set()
    if restricted:
        for employee in employees:
            for membership in employee.get("departments") or []:
                current = str(membership.get("deptId") or membership.get("id") or "").strip()
                seen = set()
                while current in nodes and current not in seen:
                    seen.add(current)
                    visible.add(current)
                    current = str(nodes[current]["parentDeptId"] or "").strip()

    # Build in Auth order. Ties retain snapshot order, not a client-side name sort.
    roots = []
    for department_id, node in nodes.items():
        if department_id not in visible:
            continue
        parent_id = str(node["parentDeptId"] or "").strip()
        seen = {department_id}
        ancestor = parent_id
        while ancestor in nodes and ancestor not in seen:
            seen.add(ancestor)
            ancestor = str(nodes[ancestor]["parentDeptId"] or "").strip()
        if ancestor in seen:
            # Invalid organization relationships must not invent a hierarchy.
            continue
        if parent_id in visible:
            nodes[parent_id]["children"].append(node)
        else:
            node["parentDeptId"] = None
            roots.append(node)

    def ordered(rows):
        rows.sort(key=lambda node: int(node["order"] or 0))
        for node in rows:
            ordered(node["children"])
        return rows

    return ordered(roots)
