"""Mainland statutory workdays (including adjusted working weekends)."""
from datetime import datetime, time, timedelta

from chinese_calendar import is_workday


def workdays_after(start, end):
    """Today/tomorrow wait; the third working morning is two workdays later."""
    count = 0
    while not is_workday(start):
        start += timedelta(days=1)
    while start < end:
        start += timedelta(days=1)
        count += int(is_workday(start))
    return count


def confirmation_due(created_at, today):
    return due_morning(created_at).date() <= today


def due_morning(created_at):
    from .daily_summary import BEIJING
    day = created_at.astimezone(BEIJING).date()
    while not is_workday(day):
        day += timedelta(days=1)
    remaining = 2
    while remaining:
        day += timedelta(days=1)
        remaining -= int(is_workday(day))
    return datetime.combine(day, time(9), tzinfo=BEIJING)


def supervisor_ids(user_id, departments, employees):
    """Choose the deepest DingTalk membership, breaking ties by numeric dept ID."""
    department_map = {str(row.get("deptId") or row.get("id")): row for row in departments}
    employee_map = {str(row.get("userId")): row for row in employees}
    employee = employee_map.get(user_id, {})
    memberships = {str(value) for value in employee.get("departmentIds", [])}
    memberships.update(str(row.get("deptId") or row.get("id")) for row in employee.get("departments", []))

    def ancestors(dept_id):
        seen, chain = set(), []
        while dept_id in department_map and dept_id not in seen:
            seen.add(dept_id)
            chain.append(department_map[dept_id])
            dept_id = str(department_map[dept_id].get("parentDeptId") or "")
        return chain

    chains = [(dept_id, ancestors(dept_id)) for dept_id in memberships if dept_id in department_map]
    chains.sort(key=lambda pair: (-len(pair[1]), int(pair[0]) if pair[0].isdigit() else float("inf"), pair[0]))
    if not chains:
        return set()
    for department in chains[0][1]:
        managers = department.get("managerUserIds") or [department.get("managerUserId")]
        managers = {str(value) for value in managers if value and str(value) in employee_map} - {user_id}
        if managers:
            return managers
    return set()
