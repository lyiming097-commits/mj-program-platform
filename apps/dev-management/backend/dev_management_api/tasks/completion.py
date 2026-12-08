"""Completion is a server decision, compared by Beijing calendar day."""

from datetime import date
from zoneinfo import ZoneInfo

from django.utils import timezone


COMPLETED_STATUSES = ("完成", "提前完成", "延期完成")
COMPLETED_SORT_ORDER_KEY = "projectDetailCompletedSortOrder"
BEIJING = ZoneInfo("Asia/Shanghai")


def completed_sort_order(task):
    extension = task.extension if isinstance(task.extension, dict) else {}
    value = extension.get(COMPLETED_SORT_ORDER_KEY)
    return value if task.status in COMPLETED_STATUSES and type(value) is int and value >= 0 else None


def clear_completed_sort_order(task):
    if isinstance(task.extension, dict) and COMPLETED_SORT_ORDER_KEY in task.extension:
        task.extension = {key: value for key, value in task.extension.items() if key != COMPLETED_SORT_ORDER_KEY}


def completion_status(completed_at, due_date):
    if completed_at is None or due_date is None:
        return "完成"
    if isinstance(due_date, str):
        due_date = date.fromisoformat(due_date)
    if timezone.is_naive(completed_at):
        completed_at = timezone.make_aware(completed_at, BEIJING)
    completed_date = completed_at.astimezone(BEIJING).date()
    if completed_date < due_date:
        return "提前完成"
    if completed_date > due_date:
        return "延期完成"
    return "完成"


def synchronize_completion(task, *, previous_status=None, operator_id):
    # Derived status values in full-record updates are completion intents too;
    # the caller can never override the server's classification.
    if previous_status not in COMPLETED_STATUSES or task.status not in COMPLETED_STATUSES:
        clear_completed_sort_order(task)
    if task.status in COMPLETED_STATUSES:
        if previous_status not in COMPLETED_STATUSES:
            task.completed_at = timezone.now()
            task.completed_by_user_id = operator_id
        task.status = completion_status(task.completed_at, task.due_date)
    else:
        task.completed_at = None
        task.completed_by_user_id = ""
