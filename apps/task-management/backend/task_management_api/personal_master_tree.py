"""Private placement, external-task fallback, and one-time incoming initialization."""
from django.db import transaction
from django.utils import timezone

from . import todo_timeline
from .models import TaskTodoCategory, TaskUserView, TaskWorkspace
from .personal_tree_fallback import FALLBACK_NAMES
from .task_permissions import TaskDomainError, task_belongs_to_personal_work


def incoming_task(task, user_id):
    return task_belongs_to_personal_work(task, user_id) and str(task.created_by_user_id) != str(user_id)


def fallback_role(task, user_id):
    if not task_belongs_to_personal_work(task, user_id):
        return ''
    if incoming_task(task, user_id):
        return 'incoming'
    from .personal_memo import own_memo_task
    if own_memo_task(task, user_id):
        return ''
    if str(task.personal_work_owner_id or '') != str(user_id):
        return 'external-created'
    return ''


def empty_inbox_ids(rows, assignments):
    occupied = {row.parent_id for row in rows if row.parent_id}
    occupied.update(row.get('categoryId') for row in assignments.placements.values() if not row.get('hidden'))
    return {row.pk for row in rows if getattr(row, 'default_role', '') in FALLBACK_NAMES
            and not getattr(row, 'content_task_id', None) and row.pk not in occupied}


def prune_empty_inboxes(rows, assignments):
    """Remove empty generated labels only; ordinary user labels may be empty."""
    changed = False
    while empty := empty_inbox_ids(rows, assignments):
        rows[:] = [row for row in rows if row.pk not in empty]
        for pk, placement in assignments.placements.items():
            if placement.get('hidden') and placement.get('categoryId') in empty:
                placement['categoryId'] = None
                assignments.pop(pk, None)
        changed = True
    return changed


def missing_tasks(user_id, tasks, rows, assignments):
    live = {pk for pk, placement in assignments.placements.items() if not placement.get('hidden')}
    live.update(row.content_task_id for row in rows if getattr(row, 'content_task_id', None)
                and getattr(row, 'display_type', 'task') == 'task')
    admitted = set(assignments.placements) | set(assignments) | live
    manual_collection = any(getattr(row, 'default_role', '') == 'memo' for row in rows)
    return [task for task in tasks if task_belongs_to_personal_work(task, user_id)
            and (not manual_collection or not fallback_role(task, user_id))
            and task.pk not in (live if fallback_role(task, user_id) else admitted)]


def reconcile_state(user_id, tasks, rows, assignments, *, initialize_incoming=False):
    """Caller owns workspace/user locks and supplies content-authorized tasks.

    The unified work plan is arranged manually. External work is offered by the
    task pool, not inserted into memo or restored after its final local removal.
    The older, non-unified collection retains its fallback compatibility.
    """
    tasks = list(tasks)
    additions = missing_tasks(user_id, tasks, rows, assignments)
    manual_collection = any(getattr(row, 'default_role', '') == 'memo' for row in rows)
    incoming_ids = {task.pk for task in tasks if incoming_task(task, user_id)} \
        if initialize_incoming and not manual_collection else set()
    needed_roles = {fallback_role(task, user_id) for task in additions} - {''}
    if incoming_ids:
        needed_roles.add('incoming')
    inboxes = {}
    changed = False
    for role, name in FALLBACK_NAMES.items():
        if role not in needed_roles:
            continue
        inbox = next((row for row in rows if getattr(row, 'default_role', '') == role
                      and not getattr(row, 'content_task_id', None)), None)
        if inbox is None:
            inbox = TaskTodoCategory.objects.create(owner_user_id=user_id, name=name,
                sort_order=max([row.sort_order for row in rows] + [0]) + 1,
                created_by=user_id, updated_by=user_id)
            inbox.default_role = role
            memo = next((row for row in rows if getattr(row, 'default_role', '') == 'memo'), None)
            if memo:
                inbox.parent_id = memo.pk
            rows.append(inbox)
            changed = True
        inboxes[role] = inbox
    if incoming_ids:
        inbox = inboxes['incoming']
        # The old editable default label may itself be nested under an incoming
        # task. Put it at the root first so initialization cannot form a cycle.
        if inbox.name != '他人交办我的' or inbox.parent_id or inbox.parent_task_id or getattr(inbox, 'parent_other', False):
            inbox.name = '他人交办我的'
            inbox.parent_id = inbox.parent_task_id = None
            inbox.parent_other = False
            changed = True
        parent_map = todo_timeline.parents(rows, assignments)
        selected = {('category', row.pk) for row in rows
                    if getattr(row, 'content_task_id', None) in incoming_ids
                    and getattr(row, 'display_type', 'task') == 'task'}
        selected.update(('task', pk) for pk in incoming_ids
                        if pk in assignments.placements and not assignments.placements[pk].get('hidden'))
        def nested_in_incoming(ref):
            parent, seen = parent_map.get(ref), set()
            while parent in parent_map and parent not in seen:
                if parent in selected:
                    return True
                seen.add(parent)
                parent = parent_map.get(parent)
            return False
        for row in rows:
            if getattr(row, 'content_task_id', None) in incoming_ids and getattr(row, 'display_type', 'task') == 'task':
                if getattr(row, 'is_original', None) is not False:
                    row.is_original = False
                    changed = True
                if not nested_in_incoming(('category', row.pk)) and (row.parent_id != inbox.pk or row.parent_task_id):
                    row.parent_id, row.parent_task_id, row.parent_other = inbox.pk, None, False
                    changed = True
        for pk in incoming_ids:
            placement = assignments.placements.get(pk)
            if (placement and not placement.get('hidden') and not nested_in_incoming(('task', pk))
                    and (placement.get('categoryId') != inbox.pk or placement.get('parentTaskId'))):
                todo_timeline.set_parent({row.pk: row for row in rows}, assignments, ('task', pk), ('category', inbox.pk))
                changed = True
    order = max([row.sort_order for row in rows]
                + [int(row.get('sortOrder', 0)) for row in assignments.placements.values()] + [0])
    for task in sorted(additions, key=lambda item: (item.created_at, item.pk)):
        order += 1
        role = fallback_role(task, user_id)
        parent = inboxes[role].pk if role else None
        assignments.placements[task.pk] = {'parentTaskId': None, 'categoryId': parent,
                                           'sortOrder': order, 'inDay': True}
        if parent:
            assignments[task.pk] = parent
        else:
            assignments.pop(task.pk, None)
        changed = True
    return prune_empty_inboxes(rows, assignments) or changed


def visible_master_task_ids(user_id, tasks, categories, assignments):
    """Seed by identity, then carry saved branches through readable content only."""
    from .todo_daily import branch_refs
    by_id = {task.pk: task for task in tasks if task.is_task and not task.is_deleted}
    if getattr(assignments, 'daily', False):
        # Daily arrangements are explicit positions, not creator/assignee filters.
        return set(by_id)
    related = {pk for pk, task in by_id.items() if task_belongs_to_personal_work(task, user_id)}
    if any(getattr(row, 'default_role', '') == 'memo' for row in categories):
        # Do not let an unplaced external task become a synthetic root in the
        # frontend. Explicit, content-authorized positions remain usable even
        # when their assignee changes or they were never assigned to this owner.
        related = {pk for pk in related if not fallback_role(by_id[pk], user_id)}
        related.update(pk for pk, placement in assignments.placements.items()
                       if not placement.get('hidden') and pk in by_id)
        related.update(row.content_task_id for row in categories
                       if getattr(row, 'display_type', '') == 'task'
                       and getattr(row, 'content_task_id', None) in by_id)
    # Explicit, previously readable memo references remain editable private
    # positions after adoption, even if their creator/assignee is someone else.
    # Callers supply content-authorized tasks; this does not grant source ACL.
    related.update(row.content_task_id for row in categories
                   if (getattr(row, 'legacy_memo_node_id', None) or getattr(row, 'is_original', None) is False)
                   and getattr(row, 'content_task_id', None) in by_id)
    refs, _ = branch_refs(categories, assignments, by_id, set(by_id), lambda task: task.pk in related)
    category_tasks = {row.pk: getattr(row, 'content_task_id', None) for row in categories}
    carried = {pk if kind == 'task' else category_tasks.get(pk) for kind, pk in refs}
    return related | (carried & set(by_id))


def reconcile_master_tree(user_id, tasks, *, workspace_id, revision):
    """Tasks must already be filtered by the owner's content permissions.

    Unified plans retire their generated intake, preserving manual content.
    Legacy collections retain fallback behavior until unified memo adoption.
    """
    from .personal_intake_cleanup import intake_roots, retire_intake
    tasks = list(tasks)
    related = [task for task in tasks if task_belongs_to_personal_work(task, user_id)]
    day = timezone.localdate()
    rows, assignments = todo_timeline.state_for_date(user_id, day)
    if (not missing_tasks(user_id, related, rows, assignments)
            and not empty_inbox_ids(rows, assignments) and not intake_roots(rows)):
        return False
    with transaction.atomic():
        workspace = TaskWorkspace.objects.select_for_update().get(pk=workspace_id)
        if str(workspace.revision) != str(revision):
            raise TaskDomainError('任务数据已更新，请刷新后重试', code='REVISION_CONFLICT', status=409)
        # Same lock order as all personal-tree writers. Re-read after locking.
        view, _ = TaskUserView.objects.get_or_create(owner_user_id=user_id, key='todo_timeline',
            defaults={'name': '个人工作', 'sort_order': 1})
        TaskUserView.objects.select_for_update().get(pk=view.pk)
        todo_timeline.ensure_baseline(user_id)
        rows, assignments = todo_timeline.state_for_date(user_id, day)
        changed = retire_intake(user_id, tasks, rows, assignments)
        changed = reconcile_state(user_id, related, rows, assignments) or changed
        if not changed:
            return False
        todo_timeline.validate_structure(rows, assignments)
        todo_timeline.save_state(user_id, day, rows, assignments, user_id)
        return True
