"""The dated logical tree used by clipboard commands (not the viewport)."""

from . import todo_timeline, task_timeline_periods


def projected_parents(categories, assignments, tasks, visible, day, user_id, *, full_tree=False):
    if getattr(assignments, "daily", False):
        raw = todo_timeline.parents(categories, assignments)
        content = {("category", row.pk): getattr(row, "content_task_id", None) for row in categories}
        return {ref: parent for ref, parent in raw.items()
                if (ref[0] != "task" or (ref[1] in visible and not assignments.placements[ref[1]].get("hidden")))
                and (not content.get(ref) or content[ref] in visible)}
    from .todo_daily import branch_refs
    from .task_permissions import task_belongs_to_personal_work
    active_ids = {pk for pk in visible if task_belongs_to_personal_work(tasks[pk], user_id)
                  and task_timeline_periods.visible_on(tasks[pk], day, user_id=user_id)}
    available, raw = branch_refs(categories, assignments, tasks, visible,
        lambda task: full_tree or task.pk in active_ids, keep_labels=full_tree, day=day)
    result = {}
    for ref in available:
        parent = raw[ref]
        if parent[0] in {"category", "task"} and parent not in available:
            parent = ("day", None) if ref[0] == "category" else ("other", None)
        result[ref] = parent
    for pk in visible:
        if str(tasks[pk].personal_work_owner_id) == str(user_id) or (not full_tree and pk not in active_ids):
            continue
        primary = ("task", pk)
        if result.get(primary) == ("other", None) and primary not in result.values():
            result.pop(primary, None)
        result[("incoming", pk)] = ("other", None)
    return result
