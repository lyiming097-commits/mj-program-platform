"""Shared-tree compatibility and the entry point for independent daily rollover."""
from django.db import transaction

from .models import TaskUserView, TaskWorkspace
from . import todo_timeline, task_timeline_periods


def unfinished_at_boundary(task, source_day, target_day):
    """Legacy diagnostic helper; no longer used to copy nodes."""
    return task_timeline_periods.current_period(task)["workflowStage"] not in task_timeline_periods.TERMINAL_STAGES


def branch_refs(categories, assignments, tasks, visible, seed, *, keep_labels=False, day=None, active_ids=()):
    raw = todo_timeline.parents(categories, assignments)
    for pk in visible:
        raw.setdefault(("task", pk), ("day", None))
    content = {("category", row.pk): row.content_task_id for row in categories
               if getattr(row, "content_task_id", None) and getattr(row, "display_type", "label") == "task"}
    content.update({ref: ref[1] for ref in raw if ref[0] == "task"})
    restricted = {("category", row.pk): row.content_task_id for row in categories
                  if getattr(row, "content_task_id", None)}
    restricted.update(content)
    allowed = {ref for ref in raw if ref not in restricted or restricted[ref] in visible}
    allowed -= {("task", pk) for pk, row in assignments.placements.items() if row.get("hidden")}
    children = {}
    for ref, parent in raw.items():
        children.setdefault(parent, []).append(ref)
    seeds = {ref for ref, pk in content.items() if ref in allowed and seed(tasks[pk])}
    dated_labels = {("category", row.pk) for row in categories
                    if ("category", row.pk) in allowed and ("category", row.pk) not in content
                    and day is not None and getattr(row, "start_date", None) == day}
    if keep_labels:
        seeds.update(ref for ref in allowed if ref not in content)
    selected = set()
    pending = list(seeds)
    while pending:
        ref = pending.pop()
        if ref in selected or ref not in allowed:
            continue
        selected.add(ref)
        pending.extend(children.get(ref, []))
    # A label's own date retains its ancestor path, without making unrelated
    # tasks beneath that label active. Task seeds still carry their whole subtree.
    for ref in seeds | dated_labels:
        current, seen = ref, set()
        while current in raw and current not in seen:
            seen.add(current)
            if current in allowed:
                selected.add(current)
            current = raw[current]
    return selected, raw


def ensure_current(user_id, *, today=None, enable_daily=False):
    """Keep the collection compatible and advance opted-in daily arrangements."""
    if not user_id:
        return
    from .task_document_workspace import enabled
    if enabled():
        from .task_document_daily import ensure_current as advance_documents
        return advance_documents(user_id, today=today)
    if not todo_timeline.active_versions(user_id).filter(effective_date=todo_timeline.BASELINE_DATE).exists():
        with transaction.atomic():
            list(TaskWorkspace.objects.select_for_update().values_list("pk", flat=True))
            view, _ = TaskUserView.objects.get_or_create(owner_user_id=user_id, key="todo_timeline",
                defaults={"name": "个人工作", "sort_order": 1})
            TaskUserView.objects.select_for_update().get(pk=view.pk)
            todo_timeline.ensure_baseline(user_id)
    from .daily_arrangements import ensure_current as advance
    advance(user_id, today=today, enable=enable_daily, document_mode=False)
