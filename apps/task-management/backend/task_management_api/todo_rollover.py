"""Merge a day's missing branches into the next day's existing arrangement."""

from collections import defaultdict
from copy import deepcopy

from . import task_timeline_periods
from .task_identity import is_original_todo_position


def required_task_ids(categories, assignments):
    return (set(assignments.placements)
            | {row.content_task_id for row in categories if getattr(row, "content_task_id", None)}
            | {row.parent_task_id for row in categories if row.parent_task_id}
            | {row["parentTaskId"] for row in assignments.placements.values() if row.get("parentTaskId")})


def content_refs(categories, parents):
    result = {("category", row.pk): row.content_task_id for row in categories
              if getattr(row, "content_task_id", None) and getattr(row, "display_type", "label") == "task"}
    result.update({ref: ref[1] for ref in parents if ref[0] == "task"})
    return result


def destination_anchors(categories, assignments, tasks, target_day, user_id):
    from .todo_daily import branch_refs

    projected = deepcopy(assignments)
    explicit_tasks = {row.content_task_id for row in categories
                      if getattr(row, "content_task_id", None) and getattr(row, "display_type", "label") == "task"}
    for pk, task in tasks.items():
        # Dates planned before midnight already provide a target occurrence.
        # Newly rolling "today" occurrences must not suppress their own branches.
        plan_start = task.start_date or task.estimated_completion_date
        plan_end = max(plan_start, task.estimated_completion_date or plan_start) if plan_start else None
        if pk not in explicit_tasks and plan_start and plan_start <= target_day <= plan_end:
            projected.placements.setdefault(pk, {"inDay": str(task.personal_work_owner_id) == str(user_id), "sortOrder": 0})
    active = {pk for pk, task in tasks.items() if task_timeline_periods.visible_on(task, target_day, today=target_day)}
    available, parents = branch_refs(categories, projected, tasks, set(tasks),
        lambda task: True, keep_labels=True, day=target_day, active_ids=active)
    content = content_refs(categories, parents)
    by_id = {row.pk: row for row in categories}

    def order(ref):
        primary = is_original_todo_position(tasks[content[ref]], user_id, *ref,
            categories=categories, assignments=projected)
        sort_order = by_id[ref[1]].sort_order if ref[0] == "category" else projected.placements.get(ref[1], {}).get("sortOrder", 0)
        return not primary, sort_order, ref

    task_anchors = {}
    for ref in sorted((ref for ref in available if ref in content), key=order):
        task_anchors.setdefault(content[ref], ref)
    label_anchors = {ref for ref in available if ref[0] == "category" and ref not in content}
    return task_anchors, label_anchors


def missing_branches(categories, assignments, tasks, existing_tasks, existing_labels, source_day, target_day, user_id):
    from .todo_daily import branch_refs, unfinished_at_boundary

    unfinished = {pk for pk, task in tasks.items() if unfinished_at_boundary(task, source_day, target_day)}
    missing = unfinished - existing_tasks.keys()
    selected, parents = branch_refs(categories, assignments, tasks, set(tasks),
        lambda task: task.pk in missing, day=source_day, active_ids=unfinished)
    content = content_refs(categories, parents)
    anchors = {ref: existing_tasks[pk] for ref, pk in content.items() if pk in existing_tasks}
    anchors.update({ref: ref for ref in existing_labels if ref in parents and ref not in content})
    seeds = {ref for ref in selected if content.get(ref) in missing}
    children = defaultdict(list)
    for ref in selected:
        children[parents[ref]].append(ref)
    descendants = set()
    pending = list(seeds)
    while pending:
        ref = pending.pop()
        if ref in descendants:
            continue
        descendants.add(ref)
        pending.extend(children[ref])

    needed = set()
    for ref in descendants:
        seen = set()
        while ref in parents and ref not in anchors and ref not in seen:
            seen.add(ref)
            if ref in selected:
                needed.add(ref)
            ref = parents[ref]

    by_id = {row.pk: row for row in categories}

    def order(ref):
        parent, seen = ref, set()
        while parent in parents and parent not in anchors and parent not in seen:
            seen.add(parent)
            parent = parents[parent]
        pk = content.get(ref)
        primary = pk and is_original_todo_position(tasks[pk], user_id, *ref, categories=categories, assignments=assignments)
        sort_order = by_id[ref[1]].sort_order if ref[0] == "category" else assignments.placements.get(ref[1], {}).get("sortOrder", 0)
        return len(seen), not primary, sort_order, ref

    # Repeated source references contribute their children to one new task.
    # Choosing the shallowest source occurrence also avoids reversed branches
    # becoming cycles when identities are merged.
    canonical_tasks = {}
    aliases = {}
    for ref in sorted(needed, key=order):
        pk = content.get(ref)
        aliases[ref] = canonical_tasks.setdefault(pk, ref) if pk else ref

    def parent_of(ref):
        parent = parents.get(ref, ("day", None))
        seen = set()
        while parent in parents and parent not in needed and parent not in anchors and parent not in seen:
            seen.add(parent)
            parent = parents[parent]
        return anchors.get(parent, aliases.get(parent, ("day", None)))

    # Remove ancestor-only paths made unnecessary by task deduplication.
    keep = {aliases[ref] for ref in needed if ref in content or ref in descendants}
    pending = list(keep)
    while pending:
        parent = parent_of(pending.pop())
        if parent in needed and parent not in keep:
            keep.add(parent)
            pending.append(parent)
    return {ref: parent_of(ref) for ref in sorted(keep, key=order)}
