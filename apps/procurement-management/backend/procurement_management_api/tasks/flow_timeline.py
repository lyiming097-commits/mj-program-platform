"""Only persisted events provide dates and named workflow activity."""
from django.utils import timezone

from ..settings.models import ProcurementNodePlan
from ..settings.timing import timeliness
from ..shared.reading import read_rows
from .flow_timing import NODE_KEYS


def timeline(task, node_id, percent, *, skipped=False):
    if skipped:
        return {'plannedStart': None, 'actualStart': None, 'deadline': None,
                'completedDate': None, 'deltaDays': None, 'axisScheduleText': '无需备料' if node_id == 'purchase' else '无需装配',
                'axisScheduleDelta': '—', 'axisTimingClass': 'ok',
                'axisTimingLabel': '已跳过', 'axisTimingNote': '该明细不需要此操作，不产生工时或完成日期。'}
    plan = max((row for row in read_rows(task, "node_plans", ProcurementNodePlan.objects.filter(
        object_type="procurementtask", object_id=task.pk, node_key=NODE_KEYS[node_id]
    ).order_by("-created_at", "-id")) if row.node_key == NODE_KEYS[node_id]),
        key=lambda row: (row.created_at, row.pk), default=None)
    if not plan:
        return {"plannedStart":None, "deadline":None, "axisScheduleText":"未定",
                "axisScheduleDelta":"完成日期缺失" if percent >= 100 else "—"}
    timing = timeliness(plan.due_date, task.ledger_id, completed=percent >= 100)
    completed = timezone.localdate(plan.completed_at) if plan.completed_at and percent >= 100 else None
    delta = (completed-plan.due_date).days if completed else None if percent >= 100 else -timing["remainingDays"]
    return {"plannedStart":plan.planned_start_date or (timezone.localdate(plan.started_at) if plan.started_at else None),
            "actualStart":timezone.localdate(plan.started_at) if plan.started_at else None, "deadline":plan.due_date,
            "deltaDays":delta, "timing":timing, "completedDate":completed,
            "axisScheduleDelta": "完成日期缺失" if percent >= 100 and completed is None else "—" if delta is None else f"+{delta}" if delta > 0 else str(delta),
            "axisTimingClass":"urgent" if timing["status"]=="overdue" else "ok",
            "axisTimingNote":"已完成节点按实际完成日期计算；未完成节点按今天计算。正数为超期天数，负数为剩余或提前天数。",
            "axisTimingLabel": "已完成" if percent>=100 else {"dueSoon":"临期", "grace":"宽限期", "overdue":"已逾期", "normal":"正常"}.get(timing["status"],"")}
