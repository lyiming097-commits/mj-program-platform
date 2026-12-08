"""Resolve line accounting departments against the authorized Auth directory."""
from decimal import Decimal, InvalidOperation

from .access import employee_departments, organization


ACCOUNTING_DEPARTMENT_VERSION = 4
OWNERSHIP_EDIT_VERSION = 5


def department_ids(raw):
    from .services import ExpenseValidationError
    if not isinstance(raw, list) or len(raw) > 100:
        raise ExpenseValidationError("费用归属部门格式无效")
    ids = []
    for department in raw:
        value = department.get("id") if isinstance(department, dict) else None
        if not isinstance(value, str) or not value.strip() or len(value) > 64:
            raise ExpenseValidationError("费用归属部门格式无效")
        ids.append(value.strip())
    if len(set(ids)) != len(ids):
        raise ExpenseValidationError("同一条费用不能重复选择归属部门")
    return ids


def normalize_accounting_department(raw, attribution):
    from .services import ExpenseValidationError, optional_decimal_value
    if attribution not in {"department", "after_sales"} or raw is None:
        return None
    department_id = raw.get("id", "") if isinstance(raw, dict) else None
    if not isinstance(department_id, str) or len(department_id) > 64:
        raise ExpenseValidationError("费用归属部门格式无效")
    department_id = department_id.strip()
    explicit = attribution == "department" and "departments" in raw
    if not department_id and not explicit and (attribution != "department" or "bearers" not in raw):
        raise ExpenseValidationError("请选择有效的费用归属部门")
    selection = {"id": department_id}
    if explicit:
        selection["departmentIds"] = department_ids(raw["departments"])
    if "bearers" in raw:
        bearers = raw["bearers"]
        if not isinstance(bearers, list):
            raise ExpenseValidationError("费用承担人格式无效")
        people = {}
        for person in bearers:
            uid = person.get("id") if isinstance(person, dict) else None
            if not isinstance(uid, str) or not uid.strip() or len(uid) > 64:
                raise ExpenseValidationError("费用承担人格式无效")
            uid = uid.strip()
            if uid in people:
                raise ExpenseValidationError("同一条费用不能重复选择承担人")
            if isinstance(person.get("amount"), bool):
                raise ExpenseValidationError("承担金额格式无效")
            amount = optional_decimal_value(person.get("amount"), "承担金额")
            if amount is not None and Decimal(str(person["amount"])) != amount:
                raise ExpenseValidationError("承担金额最多保留两位小数")
            people[uid] = str(amount) if amount is not None else None
        selection["bearers"] = people
    return selection


def validate_bearer_allocation(department, amount):
    from .services import ExpenseValidationError
    people = department.get("bearers") or []
    for selected in department.get("departments", []):
        if not any(person.get("departmentId") == selected["id"] for person in people):
            raise ExpenseValidationError(f"请为{selected.get('name') or selected['id']}选择费用承担人")
    amounts = []
    for person in people:
        try:
            if isinstance(person.get("amount"), bool):
                raise ValueError
            value = Decimal(str(person.get("amount")))
            if not value.is_finite() or value < 0 or value > Decimal("9999999999.99") or value != value.quantize(Decimal("0.01")):
                raise ValueError
        except (InvalidOperation, ValueError):
            raise ExpenseValidationError(f"请填写{person.get('name') or '费用承担人'}的有效承担金额（不小于 0，最多两位小数）") from None
        amounts.append(value)
    total, expected = sum(amounts, Decimal(0)), Decimal(str(amount))
    if total != expected:
        difference = "还差" if total < expected else "超出"
        raise ExpenseValidationError(f"承担金额合计 {total:.2f} 元，必须等于报销金额 {expected:.2f} 元（{difference} {abs(expected - total):.2f} 元）")


def validate_expense_ownership(items, *, validate_allocation=True):
    from .services import ExpenseValidationError
    for index, item in enumerate(items, start=1):
        attribution = item["expense_attribution"]
        metadata = item["recognition_data"]
        department = metadata.get("accountingDepartment") or {}
        if not attribution or (attribution == "after_sales" and not department.get("id")):
            raise ExpenseValidationError(f"请选择第 {index} 条费用的费用归属")
        bearers = metadata.get("projectBearers") if attribution == "project" else department.get("bearers")
        if attribution == "department" and "departments" in department:
            chosen = {entry["id"] for entry in department["departments"]}
            if not chosen:
                raise ExpenseValidationError(f"请为第 {index} 条费用选择归属部门")
            if any(person.get("departmentId") not in chosen for person in bearers or []):
                raise ExpenseValidationError(f"第 {index} 条费用的承担人必须属于所选归属部门")
        if not any(person.get("id") for person in bearers or []):
            if attribution == "project":
                raise ExpenseValidationError(f"第 {index} 条费用的工程项目未配置费用承担人，请联系报销管理员")
            raise ExpenseValidationError(f"请为第 {index} 条费用选择至少一位费用承担人")
        if validate_allocation and attribution in {"department", "after_sales"}:
            validate_bearer_allocation(department, item["amount"])


def validate_pending_expense_ownership(items):
    """A staged ownership change must be completed before review/approval.

    Historical rows retain their existing review contract; only the new scoped
    edit can create this server-owned marker. Full saves already validate and
    rebuild the metadata, clearing the marker when the selection is complete.
    """
    from .services import ExpenseValidationError
    for item in items:
        if not (item.recognition_data or {}).get("ownershipSelectionPending"):
            continue
        if item.expense_attribution == "project" and not item.crm_project_id:
            raise ExpenseValidationError(f"请为第 {item.sort_order + 1} 条费用选择工程项目后再核对或审批")
        try:
            validate_expense_ownership([{"expense_attribution": item.expense_attribution,
                                         "recognition_data": item.recognition_data, "amount": item.amount}])
        except ExpenseValidationError:
            raise ExpenseValidationError(f"请为第 {item.sort_order + 1} 条费用补齐费用承担人后再核对或审批") from None


def default_department_bearer(request, claim, amount):
    from .assignment_rules import ordered_department_managers
    from .department_settings import disabled_department_ids
    departments, employees, _ = organization(request)
    department_id = claim.department_id
    if not department_id:
        primary = next(iter(employee_departments(employees.get(claim.applicant_id))), {})
        department_id = str(primary.get("deptId") or primary.get("id") or "")
    disabled = disabled_department_ids()
    for manager_id in ordered_department_managers(departments, employees, department_id):
        primary = next(iter(employee_departments(employees[manager_id])), {})
        manager_department = str(primary.get("deptId") or primary.get("id") or "")
        if manager_department in departments and manager_department not in disabled:
            return resolve_bearers({manager_id: str(amount)}, employees, departments=departments, disabled_departments=disabled)[0]
    return None


def resolve_bearers(amounts, employees, *, departments=None, disabled_departments=()):
    from .services import ExpenseValidationError
    people = []
    for uid, amount in amounts.items():
        employee = employees.get(uid)
        if not employee:
            raise ExpenseValidationError("费用承担人不在当前有效组织目录中，请重新选择")
        person = {"id": uid, "name": str(employee.get("name") or uid), "amount": amount}
        if departments is not None:
            primary = next(iter(employee_departments(employee)), {})
            department_id = str(primary.get("deptId") or primary.get("id") or "")
            department = departments.get(department_id)
            if not department or department_id in disabled_departments:
                raise ExpenseValidationError(f"费用承担人「{person['name']}」没有可用的所属部门，请重新选择")
            person.update(departmentId=department_id, departmentName=str(department.get("name") or ""))
        people.append(person)
    return people


def resolve_selected_departments(ids, amounts, departments, employees, disabled):
    from .services import ExpenseValidationError
    if any(id not in departments or id in disabled for id in ids):
        raise ExpenseValidationError("请选择有效且已启用的费用归属部门")
    bearers = resolve_bearers(amounts, employees, departments=departments, disabled_departments=disabled)
    if any(person["departmentId"] not in ids for person in bearers):
        raise ExpenseValidationError("费用承担人必须属于所选归属部门")
    return {"departments": [{"id": id, "name": str(departments[id].get("name") or "")} for id in ids],
            "bearers": bearers}


def update_ownership_departments(request, claim, item, chosen, stored, *, bearer_ids=None):
    from .services import ExpenseValidationError
    from .department_settings import disabled_department_ids
    departments, employees, _ = organization(request)
    if bearer_ids is not None:
        if (not isinstance(bearer_ids, list) or len(bearer_ids) > 100
                or any(not isinstance(uid, str) or not uid.strip() or len(uid) > 64 for uid in bearer_ids)):
            raise ExpenseValidationError("费用承担人格式无效")
        ids = [uid.strip() for uid in bearer_ids]
        if len(set(ids)) != len(ids):
            raise ExpenseValidationError("同一条费用不能重复选择承担人")
        prior_amounts = {person["id"]: person.get("amount") for person in (stored or {}).get("bearers", [])}
        # A newly selected sole bearer takes the whole reimbursement. Expanding
        # that roster removes the full default, leaving amounts for manual entry.
        amounts = {uid: prior_amounts.get(uid) for uid in ids}
        if len(ids) > 1 and len(prior_amounts) == 1:
            previous_id = next(iter(prior_amounts))
            if previous_id in amounts:
                try:
                    if Decimal(str(amounts[previous_id])) == item.amount:
                        amounts[previous_id] = None
                except InvalidOperation:
                    pass
        if len(ids) == 1 and (set(ids) != set(prior_amounts) or amounts[ids[0]] is None):
            amounts[ids[0]] = str(item.amount)
        return resolve_selected_departments(chosen, amounts, departments, employees, disabled_department_ids())
    amounts = {}
    for person in (stored or {}).get("bearers", []):
        primary = next(iter(employee_departments(employees.get(person["id"]))), {})
        if str(primary.get("deptId") or primary.get("id") or "") in chosen:
            amounts[person["id"]] = person.get("amount")
    if chosen and not amounts:
        bearer = default_department_bearer(request, claim, item.amount)
        if bearer and bearer["departmentId"] in chosen:
            amounts[bearer["id"]] = bearer["amount"]
    previous_ids = {person["id"] for person in (stored or {}).get("bearers", [])}
    if len(amounts) == 1 and (set(amounts) != previous_ids or next(iter(amounts.values())) is None):
        amounts[next(iter(amounts))] = str(item.amount)
    return resolve_selected_departments(chosen, amounts, departments, employees, disabled_department_ids())


def resolve_accounting_departments(request, items, previous, *, submit=False, fallback_department_id=""):
    from .services import ExpenseValidationError
    from .department_settings import disabled_department_ids
    disabled = disabled_department_ids()
    directory = None
    for item in items:
        metadata = item["recognition_data"]
        selection = metadata.get("accountingDepartment")
        old = previous.get(str(item["stable_id"]))
        stored = (old.recognition_data or {}).get("accountingDepartment") if old else None
        if not selection:
            if stored and "departments" in stored and item.get("expense_attribution") == "department":
                metadata["accountingDepartment"] = stored
                continue
            # Older/mobile editors can express an implicit department selection.
            # Preserve historical associations in a draft/review, but new rows and
            # new submissions must also respect local department availability.
            attribution = item.get("expense_attribution")
            if disabled and attribution in {"department", "after_sales"} and (submit or not old or stored or old.expense_attribution != attribution):
                implicit_id = fallback_department_id
                if attribution == "after_sales":
                    directory = directory or organization(request)
                    matches = [key for key, row in directory[0].items() if row.get("name") == "售后部"]
                    if len(matches) > 1 and disabled.intersection(matches):
                        raise ExpenseValidationError("存在同名且已停用的售后部门，请明确选择已启用的财务核算部门")
                    implicit_id = matches[0] if len(matches) == 1 else ""
                if implicit_id in disabled:
                    raise ExpenseValidationError("默认财务核算部门已停用，请选择已启用的部门")
            continue
        if "departmentIds" in selection or stored and "departments" in stored and item.get("expense_attribution") == "department":
            prior_ids = [entry["id"] for entry in (stored or {}).get("departments", [])]
            chosen = selection.get("departmentIds", prior_ids)
            previous_amounts = {person["id"]: person.get("amount") for person in (stored or {}).get("bearers", [])}
            bearer_amounts = selection.get("bearers", previous_amounts)
            if not submit and stored and "departments" in stored and chosen == prior_ids and bearer_amounts == previous_amounts:
                metadata["accountingDepartment"] = stored
            else:
                directory = directory or organization(request)
                metadata["accountingDepartment"] = resolve_selected_departments(chosen, bearer_amounts, *directory[:2], disabled)
            continue
        department_id = selection["id"]
        same_department = stored and (stored.get("id") or "") == department_id
        previous_amounts = {person["id"]: person.get("amount") for person in stored.get("bearers", [])} if same_department else {}
        bearer_amounts = selection.get("bearers", previous_amounts)
        if not submit and same_department and bearer_amounts == previous_amounts:
            metadata["accountingDepartment"] = stored
            continue
        if not department_id and not bearer_amounts:
            metadata["accountingDepartment"] = None
            continue
        if department_id in disabled:
            raise ExpenseValidationError("所选财务核算部门已停用，请选择已启用的部门")
        if directory is None:
            directory = organization(request)
        departments, employees, _ = directory
        if not department_id:
            metadata["accountingDepartment"] = {"bearers": resolve_bearers(
                bearer_amounts, employees, departments=departments, disabled_departments=disabled)}
            continue
        department = departments.get(department_id)
        if not department:
            raise ExpenseValidationError("所选财务核算部门不在当前有效组织目录中，请重新选择")
        current, visited, path, manager = selection["id"], set(), [], None
        manager_resolved = False
        while current and current not in visited and current in departments:
            visited.add(current)
            row = departments[current]
            path.insert(0, str(row.get("name") or ""))
            ids = row.get("managerUserIds") or ([row["managerUserId"]] if row.get("managerUserId") else [])
            if ids and not manager_resolved:
                manager_resolved = True
                manager = next((employees[str(uid)] for uid in ids if str(uid) in employees), None)
            current = str(row.get("parentDeptId") or "")
        metadata["accountingDepartment"] = {
            "id": selection["id"], "name": str(department.get("name") or ""), "path": " / ".join(filter(None, path)),
            "managerId": str(manager.get("userId") or manager.get("id") or "") if manager else "",
            "managerName": str(manager.get("name") or "") if manager else "",
        }
        if "bearers" in selection or same_department and "bearers" in stored:
            metadata["accountingDepartment"]["bearers"] = resolve_bearers(bearer_amounts, employees)
