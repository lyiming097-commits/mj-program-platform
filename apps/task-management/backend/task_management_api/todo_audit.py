"""Private dated-structure audit, separate from shared task content history."""

from . import todo_timeline
from .models import TaskHistoryLog
from .task_history import record_histories, history_changes
from .task_permissions import request_user_id


def snapshot(categories, assignments):
    return {"categories": [todo_timeline.category_payload(row) for row in categories],
            "taskPlacements": [todo_timeline.placement_payload(pk, row) for pk, row in assignments.placements.items()]}


def record(request, day, action, before, categories, assignments):
    from django.utils import timezone
    after = snapshot(categories, assignments)
    if before == after:
        return
    def rows(state):
        return {**{("category", row["id"]): row for row in state["categories"]},
                **{("task", row["taskId"]): row for row in state["taskPlacements"]}}
    previous, current = rows(before), rows(after)
    from . import task_views as api
    task_ids = {row.get("contentTaskId") or row.get("taskId")
                for row in [*previous.values(), *current.values()]}
    workspace = api.get_or_create_workspace(request)
    tasks = list(api._task_queryset().filter(pk__in=task_ids - {None}))
    external_ids = {str(task.pk) for task in tasks if task.record_origin == "external"}
    names = {str(task.pk): "外来任务" if task.record_origin == "external" else task.content for task in tasks
             if api.can_view_task(request, task, workspace)
             and api.task_belongs_to_personal_work(task, request_user_id(request), request=request)}

    def audit_row(row):
        if row is not None and str(row.get("contentTaskId") or row.get("taskId")) in external_ids:
            # A local child's history can outlive access to its source parent.
            # Persist position identity, never the external title snapshot.
            return {**row, **({"name": "外来任务"} if "name" in row else {})}
        return row

    def location(ref, state):
        path, seen = [], set()
        while ref in state and ref not in seen:
            seen.add(ref)
            row = state[ref]
            if row.get("hidden"):
                path.append("已移除的位置")
                break
            pk = row.get("contentTaskId") or row.get("taskId")
            path.append(names.get(str(pk), "任务") if pk else row.get("name", "标签"))
            category_id = row.get("parentId") if ref[0] == "category" else row.get("categoryId")
            if category_id:
                ref = ("category", str(category_id))
            elif row.get("parentTaskId"):
                ref = ("task", str(row["parentTaskId"]))
            else:
                if row.get("parentOther"):
                    path.append("他人交办")
                break
        return " > ".join(["我的任务", *reversed(path)]) if path else "无"

    entries = []
    for ref in previous.keys() | current.keys():
        old, new = previous.get(ref), current.get(ref)
        if old == new:
            continue
        row = new or old
        task_id = row.get("contentTaskId") if ref[0] == "category" else ref[1]
        entries.append({"target_type": TaskHistoryLog.TARGET_TASK if task_id else TaskHistoryLog.TARGET_CATEGORY,
            "target_id": task_id or ref[1], "target_name": audit_row(row).get("name", ""),
            "node_id": f"timeline:{ref[0]}:{ref[1]}", "action": f"timeline_{action}",
            "action_label": {"move": "整理日期节点", "copy": "复制日期节点", "reference": "引用日期节点",
                "remove": "移除日期任务位置", "delete": "删除日期标签", "convert": "切换节点形态",
                "create": "新增日期标签", "rename": "重命名日期标签", "group": "新建父标签",
                "group-task": "新建父任务"}.get(action, "整理日期节点"),
            "summary": (f"个人工作 · 每日安排（日期：{day.isoformat()}）" if assignments.daily
                else f"个人工作 · 全部任务（操作日期：{day.isoformat()}）")
                + f"\n【来源位置】{location(ref, previous)}\n【目标位置】{location(ref, current)}",
            "details": {"ownerUserId": request_user_id(request), "effectiveDate": day.isoformat(),
                "before": audit_row(old), "after": audit_row(new),
                "changes": history_changes(old or {}, new or {}, [("sortOrder", "同级顺序"), ("displayType", "节点形态")])}})
    record_histories(request, entries)
