"""Retire automatic intake positions without deleting task content or manual work."""
from copy import deepcopy

from . import daily_arrangements, todo_timeline
from .models import TaskHistoryLog, TaskTodoTimelineVersion
from .personal_memo import own_memo_task
from .personal_tree_fallback import FALLBACK_NAMES


def intake_roots(rows):
    if not any(getattr(row, 'default_role', '') == 'memo' for row in rows):
        return set()
    return {('category', row.pk) for row in rows
            if getattr(row, 'default_role', '') in FALLBACK_NAMES
            and not getattr(row, 'content_task_id', None)}


def _manually_arranged_ids(user_id, task_ids):
    if not task_ids:
        return set()
    # Auto-intake does not write per-position move records. A positive manual
    # record wins even if later automatic intake moved that position again.
    node_ids = [f'timeline:task:{pk}' for pk in task_ids]
    logs = TaskHistoryLog.objects.filter(node_id__in=node_ids, details__ownerUserId=user_id,
        action__in=['timeline_move', 'timeline_reference', 'timeline_copy', 'timeline_group', 'timeline_group-task'],
    ).exclude(summary__contains='每日安排').values_list('node_id', flat=True)
    return {int(node_id.rsplit(':', 1)[1]) for node_id in logs}


def retire_intake(user_id, tasks, rows, assignments):
    """Caller holds workspace + user locks and persists this collection atomically.

    Only plain auto-intake leaf placements are discarded. Real category nodes,
    explicit references, local originals, branches and manual-history matches
    survive, lifted past the generated containers. Ambiguous content survives.
    """
    roots = intake_roots(rows)
    if not roots or getattr(assignments, 'daily', False):
        return False
    memo = next(row for row in rows if getattr(row, 'default_role', '') == 'memo')
    parents = daily_arrangements.live_parents(rows, assignments)
    has_children = set(parents.values())
    by_task = {task.pk: task for task in tasks}
    candidates = set()
    for pk, placement in assignments.placements.items():
        ref = ('task', pk)
        task = by_task.get(pk)
        if (task is not None and parents.get(ref) in roots and ref not in has_children
                and not placement.get('hidden') and 'isOriginal' not in placement
                and not placement.get('retainInOther')
                and str(task.personal_work_owner_id or '') != str(user_id)
                and not own_memo_task(task, user_id)):
            candidates.add(pk)
    removed = roots | {('task', pk) for pk in candidates - _manually_arranged_ids(user_id, candidates)}

    # Keep a recoverable exact snapshot before changing any old private layout.
    # It is not returned as an active collection and cannot be re-intaken.
    original = todo_timeline.active_versions(user_id).filter(
        effective_date=todo_timeline.BASELINE_DATE, date_only=False,
    ).first()
    if original:
        TaskTodoTimelineVersion.objects.create(owner_user_id=user_id,
            effective_date=original.effective_date, date_only=False, is_archived=True,
            categories=deepcopy(original.categories), assignments=deepcopy(original.assignments),
            task_placements=deepcopy(original.task_placements), version=original.version,
            updated_by=user_id)
    # Old clients kept intake at the root. Its retained manual contents belong
    # in memo as well, rather than suddenly appearing in the all-plan entry.
    for row in rows:
        ref = ('category', row.pk)
        if ref in roots and parents.get(ref, ('day', None))[0] in {'day', 'other'}:
            row.parent_id, row.parent_task_id, row.parent_other = memo.pk, None, False
    daily_arrangements.detach_positions(rows, assignments, removed)
    # Hidden tombstones do not occur in live_parents, but must not retain an
    # invalid parent ID after the generated category has been removed.
    root_ids = {pk for _, pk in roots}
    for pk, placement in assignments.placements.items():
        if placement.get('hidden') and placement.get('categoryId') in root_ids:
            placement['categoryId'] = None
            assignments.pop(pk, None)
    return True
