"""Separate effective customer assignments from retained personnel history."""
import hashlib
from copy import deepcopy
from itertools import zip_longest
from django.utils import timezone
from ..models import CrmCustomer, CrmSalesDepartureHandoverPlan, Employee


def personnel_snapshot(item):
    return {key: deepcopy(getattr(item, key)) for key in ("owner", "owner_user_id", "participants", "participant_user_ids")}


def ensure_customer_owner_participant(item, *, employees=None):
    """Keep the active owner first; clearing an owner never removes participants.

    Match stable employee IDs, not names. Unresolved legacy entries are retained
    in place after the owner; this is not a personnel cleanup operation.
    """
    uid = str(item.owner_user_id or "").strip()
    if not uid:
        return False
    employee = employees.get(uid) if employees is not None else Employee.objects.filter(user_id=uid).only("user_id", "name", "status", "account_status").first()
    if employee is None or employee.status != Employee.STATUS_ACTIVE or employee.account_status != Employee.ACCOUNT_ENABLED:
        return False
    pairs = [(uid, employee.name)]
    seen = {uid}
    for pid, name in zip_longest(item.participant_user_ids or [], item.participants or [], fillvalue=""):
        if pid and pid in seen:
            continue
        if pid:
            seen.add(pid)
        pairs.append((pid, name))
    ids, names = [p[0] for p in pairs], [p[1] for p in pairs]
    changed = ids != item.participant_user_ids or names != item.participants
    item.participant_user_ids, item.participants = ids, names
    if hasattr(item, "_current_personnel"):
        del item._current_personnel
    return changed


def _people(data):
    if data.get("owner") or data.get("owner_user_id"):
        yield {"role": "业务员", "userId": str(data.get("owner_user_id") or ""), "name": str(data.get("owner") or "")}
    ids = data.get("participant_user_ids") or []
    names = data.get("participants") or []
    for index in range(max(len(ids), len(names))):
        uid = str(ids[index] or "") if index < len(ids) else ""
        name = str(names[index] or "") if index < len(names) else ""
        if uid or name:
            yield {"role": "参与人员", "userId": uid, "name": name}


def _employee_map(rows):
    ids = {p["userId"] for row in rows for p in _people(row) if p["userId"]}
    return {e.user_id: e for e in Employee.objects.filter(user_id__in=ids).only("user_id", "name", "status", "account_status")}


def _status(person, employees):
    employee = employees.get(person["userId"])
    if employee is None:
        return "身份待核实"
    if employee.status == Employee.STATUS_INACTIVE:
        return "已离职"
    if employee.account_status != Employee.ACCOUNT_ENABLED:
        return "账号已停用"
    return "在职"


def _current(data, employees):
    owner = next((p for p in _people(data) if p["role"] == "业务员"), None)
    owner_active = owner is not None and _status(owner, employees) == "在职"
    participants = []
    seen = set()
    if owner_active:
        seen.add(owner["userId"])
        participants.append({"userId": owner["userId"], "name": employees[owner["userId"]].name})
    for p in _people(data):
        if p["role"] == "参与人员" and _status(p, employees) == "在职" and p["userId"] not in seen:
            seen.add(p["userId"])
            participants.append({"userId": p["userId"], "name": employees[p["userId"]].name})
    return {
        "owner": employees[owner["userId"]].name if owner_active else "",
        "ownerUserId": owner["userId"] if owner_active else "",
        "ownerStatus": "assigned" if owner_active else ("pending_handover" if data.get("owner_user_id") else "unassigned"),
        "participants": [p["name"] for p in participants],
        "participantUserIds": [p["userId"] for p in participants],
    }


def attach_customer_personnel(items):
    rows = [item for item in items if isinstance(item, CrmCustomer)]
    if not rows:
        return
    employees = _employee_map([personnel_snapshot(item) for item in rows])
    for item in rows:
        item._current_personnel = _current(personnel_snapshot(item), employees)


def current_customer_personnel(item):
    cached = getattr(item, "_current_personnel", None)
    if cached is None:
        attach_customer_personnel([item])
    return deepcopy(item._current_personnel)


def retain_customer_personnel(item, *, previous=None, reason="当前人员整理", employees=None, plans=None):
    """Append immutable snapshots before any assignment disappears; no DB writes."""
    before = previous if previous is not None else personnel_snapshot(item)
    after = personnel_snapshot(item)
    employees = employees if employees is not None else _employee_map([before, after])
    plans = plans if plans is not None else {p.employee_user_id: p for p in CrmSalesDepartureHandoverPlan.objects.filter(employee_user_id__in=employees)}
    archive = deepcopy(item.historical_personnel or [])
    known = {p.get("key") for p in archive}
    current = {(p["role"], p["userId"] or p["name"]) for p in _people(after)}
    for person in _people(before):
        status = _status(person, employees)
        removed = (person["role"], person["userId"] or person["name"]) not in current
        if status == "在职" and not removed:
            continue
        status = "已交接或移出" if status == "在职" else status
        # No guessed user ID or tenure dates for legacy name-only imports.
        name = person["name"] or (employees[person["userId"]].name if person["userId"] in employees else "未记录姓名")
        key = hashlib.sha256(f'{person["role"]}|{person["userId"]}|{name}|{status}'.encode()).hexdigest()
        if key in known:
            continue
        known.add(key)
        plan = plans.get(person["userId"])
        archive.append({"key": key, **person, "name": name, "status": status,
                        "departmentNames": list(plan.department_names) if plan and status == "已离职" else [],
                        "departureDetectedAt": plan.departure_detected_at.isoformat() if plan and plan.departure_detected_at and status == "已离职" else "",
                        "recordedAt": timezone.now().isoformat(), "reason": reason})
    item.historical_personnel = archive
    if hasattr(item, "_current_personnel"):
        del item._current_personnel
    return archive


def customer_personnel_history_rows(item):
    # Reading old records is side-effect free; unsaved legacy identities remain
    # available here even before the one-time archival command has run.
    original = deepcopy(item.historical_personnel or [])
    archive = retain_customer_personnel(item, reason="原记录人员信息")
    persisted = {p.get("key") for p in original}
    item.historical_personnel = original
    result = []
    for p in reversed(archive):
        details = [f'历史{p["role"]}：{p["name"]}', f'【人员状态】{p["status"]}', f'【员工ID】{p.get("userId") or "原记录未提供"}', f'【原CRM部门】{"、".join(p.get("departmentNames") or []) or "未记录"}', f'【保留原因】{p.get("reason") or "人员变更"}']
        if p.get("key") in persisted:
            details.append("【时间说明】下方时间为信息保留时间，不代表离职或任职起止时间")
        result.append({"id": "personnel-" + p["key"], "module": "customer", "targetId": item.pk,
                       "targetName": item.name, "action": "人员历史", "summary": "\n".join(details),
                       "actorName": "历史信息", "actorUserId": "", "createdAt": p.get("recordedAt", "") if p.get("key") in persisted else ""})
    return result


def effective_customer_scope_ids(request, ids):
    cached = getattr(request, "_customer_effective_scope_ids", None)
    if cached is None:
        cached = set(Employee.objects.filter(user_id__in=ids, status=Employee.STATUS_ACTIVE, account_status=Employee.ACCOUNT_ENABLED).values_list("user_id", flat=True))
        request._customer_effective_scope_ids = cached
    return cached
