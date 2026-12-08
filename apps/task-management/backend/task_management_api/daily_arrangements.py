"""Independent daily positions. Callers serialize writes with workspace/user locks.

Business tasks are never copied here. An unfinished position moves; terminal
context is referenced, and plain labels are copied independently. Rollover
appends source branches without merging them into existing target positions.
"""
from copy import deepcopy
from datetime import date, timedelta
from types import SimpleNamespace

from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.db.models.functions import Trim
from django.utils import timezone

from . import todo_timeline, task_timeline_periods
from .models import TaskAssignee, TaskItem, TaskTodoCategory, TaskTodoTimelineCursor, TaskUserView, TaskWorkspace
from .task_permissions import identity


def content_map(rows, state):
    result = {("category", row.pk): row.content_task_id for row in rows
              if getattr(row, "content_task_id", None) and getattr(row, "display_type", "label") == "task"}
    result.update({("task", pk): pk for pk, placement in state.placements.items() if not placement.get("hidden")})
    return result


def live_parents(rows, state):
    return {ref: parent for ref, parent in todo_timeline.parents(rows, state).items()
            if ref[0] != "task" or not state.placements[ref[1]].get("hidden")}


def closure(parents, seeds):
    children = {}
    for ref, parent in parents.items():
        children.setdefault(parent, []).append(ref)
    selected, pending = set(), list(seeds)
    while pending:
        ref = pending.pop()
        if ref in selected or ref not in parents:
            continue
        selected.add(ref)
        pending.extend(children.get(ref, ()))
    for seed in seeds:
        parent, seen = parents.get(seed), set()
        while parent in parents and parent not in seen:
            seen.add(parent)
            selected.add(parent)
            parent = parents[parent]
    return selected, children


def new_label(user_id, source, actor):
    identity = TaskTodoCategory.objects.create(owner_user_id=user_id, name=source.name,
        created_by=actor, updated_by=actor)
    row = deepcopy(source)
    row.pk = identity.pk
    row.default_role = ""
    row.legacy_memo_node_id = None
    return row


def detach_positions(rows, state, removed):
    """Keep yesterday's completed children, lifting them past moved positions."""
    parents = live_parents(rows, state)
    by_id = {row.pk: row for row in rows}
    for ref, parent in parents.items():
        if ref in removed:
            continue
        seen = set()
        while parent in removed and parent not in seen:
            seen.add(parent)
            parent = parents.get(parent, ("day", None))
        todo_timeline.set_parent(by_id, state, ref, parent)
    rows[:] = [row for row in rows if ("category", row.pk) not in removed]
    for kind, pk in removed:
        if kind == "task":
            state.placements.pop(pk, None)
            state.pop(pk, None)


def transfer(user_id, source_rows, source_state, target_rows, target_state, seeds, tasks,
             *, source_day, target_day, actor, rollover=False, target=("day", None),
             reference=False, include_descendants=True, deduplicate=True, copy_task=None, materialize=False,
             separate_positions=False, movement_day=None):
    """Transfer selected branches, retaining target positions and task IDs.

    Rollover computes parents + descendants. Manual transfers use the selected
    subtree at the explicit target. Returns real destination refs for selection.
    """
    parents = live_parents(source_rows, source_state)
    content = content_map(source_rows, source_state)
    by_id = {row.pk: row for row in source_rows}
    target_by_id = {row.pk: row for row in target_rows}
    existing = {}
    for ref, pk in content_map(target_rows, target_state).items():
        existing.setdefault(pk, ref)
    already_arranged = set(existing)
    _, children = closure(parents, seeds)
    mapping, removed, visiting = {}, set(), set()
    order = max([row.sort_order for row in target_rows]
                + [row.get("sortOrder", 0) for row in target_state.placements.values()] + [-1]) + 1

    def is_original(ref):
        pk = content.get(ref)
        if not pk:
            return False
        if ref[0] == "category":
            value = getattr(by_id[ref[1]], "is_original", None)
            if value is not None:
                return value
        else:
            value = source_state.placements[pk].get("isOriginal")
            if value is not None:
                return value
        task = tasks.get(pk)
        return bool(task and str(task.personal_work_owner_id) == str(user_id)
                    and str(task.created_by_user_id) == str(user_id)
                    and (not task.original_todo_category_id or
                         ref == ("category", task.original_todo_category_id)))

    def moving(ref):
        if reference:
            return False
        if not rollover:
            return True
        pk = content.get(ref)
        task = tasks.get(pk)
        return bool(task and unfinished_on(task, movement_day or source_day))

    def ensure(ref, parent_override=None):
        nonlocal order
        if ref in mapping:
            return mapping[ref]
        if ref in visiting:
            from .task_permissions import TaskDomainError
            raise TaskDomainError("日期安排的节点关系存在循环", code="TODO_CATEGORY_CYCLE")
        visiting.add(ref)
        pk = content.get(ref)
        if pk and pk not in tasks:
            visiting.remove(ref)
            return target
        if deduplicate and pk in existing:
            destination = existing[pk]
            if moving(ref):
                removed.add(ref)
                if is_original(ref):
                    if destination[0] == "category":
                        target_by_id[destination[1]].is_original = True
                    else:
                        target_state.placements[pk]["isOriginal"] = True
            mapping[ref] = destination
            visiting.remove(ref)
            return destination
        parent = parent_override
        if parent is None:
            old_parent = parents.get(ref, ("day", None))
            parent = ensure(old_parent) if old_parent in parents else target
        original = is_original(ref) and (moving(ref) or materialize)
        copied_id = copy_task(tasks[pk]) if pk and copy_task else None
        if ref[0] == "task" and moving(ref) and pk not in target_state.placements and not separate_positions:
            destination = ref
            target_state.placements[pk] = {"sortOrder": order, "isOriginal": original}
        else:
            source = by_id[ref[1]] if ref[0] == "category" else SimpleNamespace(
                name=tasks[pk].content, parent_id=None, parent_task_id=None, parent_other=False,
                content_task_id=pk, display_type="task", start_date=None, sort_order=order)
            # Direct placements are keyed by task ID, so a collision needs a
            # separate occurrence instead of overwriting tomorrow's position.
            # A category identity can also already exist in another date.
            reuse_identity = moving(ref) and ref[0] == "category" and ref[1] not in target_by_id
            row = deepcopy(source) if reuse_identity else new_label(user_id, source, actor)
            row.default_role = ""
            row.sort_order = order
            row.rolled_from_date = source_day.isoformat()
            if pk:
                row.is_original = bool(copied_id) or original
                if copied_id:
                    row.content_task_id = copied_id
                    from .task_identity import bind_todo_original
                    bind_todo_original(copied_id, user_id, row.pk)
            target_rows.append(row)
            target_by_id[row.pk] = row
            destination = ("category", row.pk)
        order += 1
        todo_timeline.set_parent(target_by_id, target_state, destination, parent)
        mapping[ref] = destination
        if pk and deduplicate:
            existing[pk] = destination
        if moving(ref):
            removed.add(ref)
        visiting.remove(ref)
        return destination

    visited = set()
    def visit(ref, parent_override=None):
        if ref in visited:
            return
        visited.add(ref)
        destination = ensure(ref, parent_override)
        if include_descendants:
            for child in children.get(ref, ()):
                visit(child, destination)

    # An already-arranged seed contributes no old branch of its own. Missing
    # unfinished descendants are seeds themselves and still attach below it.
    # When encountered inside a missing seed's carried subtree, visit normally.
    pending_seeds = [ref for ref in seeds if not (rollover and deduplicate)
                     or content.get(ref) not in already_arranged]
    for ref in pending_seeds:
        visit(ref, None if rollover else target)
    if rollover and deduplicate:
        for ref in seeds:
            if content.get(ref) in already_arranged:
                ensure(ref)
    detach_positions(source_rows, source_state, removed)
    todo_timeline.validate_structure(source_rows, source_state)
    todo_timeline.validate_structure(target_rows, target_state)
    return [mapping[ref] for ref in seeds if ref in mapping]


def unfinished_on(task, day):
    if task.workflow_stage not in task_timeline_periods.TERMINAL_STAGES:
        return True
    ended = task_timeline_periods.terminal_date(task)
    # A delayed worker still moves a task to the day it actually ended.
    return bool(ended and ended > day.isoformat())


def rollover_seed(task, day, user_id):
    """Only actively roll work not delegated by this daily arrangement's owner.

    Carried ancestors/descendants still use unfinished_on, without this filter.
    Assignees are prefetched by _tasks_for; canonical rows take precedence over
    the legacy single column, just as they do in task_assignee_matches_user.
    """
    if not unfinished_on(task, day):
        return False
    user_id = identity(user_id)
    if identity(task.created_by_user_id) != user_id:
        return True
    assignees = list(task.assignees.all())
    assignee_ids = {identity(row.user_id) for row in assignees} if assignees else {identity(task.assignee_user_id)}
    assignee_ids.discard("")
    return not assignee_ids or user_id in assignee_ids


def _tasks_for(rows, state):
    ids = set(content_map(rows, state).values())
    return {task.pk: task for task in TaskItem.objects.filter(pk__in=ids, is_task=True, is_deleted=False)
            .prefetch_related("assignees")}


def recover_historical_day(user_id, *, before, today):
    """Recover one older arrangement per transaction, only at a day boundary.

    The cursor stays behind today until all eligible old positions are moved.
    This lets the worker keep its bounded batches without a second sweep cursor;
    retries discover remaining source positions, not already committed moves.
    """
    from .timeline_queries import versions_with_live_tasks
    user_id = identity(user_id)
    assignees = TaskAssignee.objects.filter(task_id=OuterRef('pk')).alias(identity_id=Trim('user_id'))
    candidates = TaskItem.objects.filter(is_task=True, is_deleted=False).exclude(
        workflow_stage__in=task_timeline_periods.TERMINAL_STAGES,
    ).alias(creator_id=Trim('created_by_user_id'), legacy_assignee_id=Trim('assignee_user_id'),
        has_assignees=Exists(assignees), has_named_assignees=Exists(assignees.exclude(identity_id='')),
        assigned_to_owner=Exists(assignees.filter(identity_id=user_id))).filter(
        ~Q(creator_id=user_id) | Q(assigned_to_owner=True)
        | Q(has_assignees=True, has_named_assignees=False)
        | Q(has_assignees=False, legacy_assignee_id__in=['', user_id]))
    version = versions_with_live_tasks(candidates, queryset=todo_timeline.active_versions(user_id).filter(
        date_only=True, effective_date__lt=before,
    )).order_by('effective_date', 'pk').first()
    if version is None:
        return False
    rows, state = todo_timeline.state_from_version(version)
    tasks = _tasks_for(rows, state)
    seeds = [ref for ref, pk in content_map(rows, state).items()
             if pk in tasks and tasks[pk].workflow_stage not in task_timeline_periods.TERMINAL_STAGES
             and rollover_seed(tasks[pk], today, user_id)]
    if not seeds:
        # Query and domain predicates must agree; do not keep selecting a broken
        # date forever or advance the cursor past an arrangement that was skipped.
        raise ValueError('Historical rollover candidates did not match saved live positions')
    target_rows, target_state = todo_timeline.state_for_date(user_id, today, daily=True)
    transfer(user_id, rows, state, target_rows, target_state, seeds, tasks,
        source_day=version.effective_date, target_day=today, actor=user_id,
        rollover=True, deduplicate=False, movement_day=today)
    todo_timeline.save_state(user_id, version.effective_date, rows, state, user_id)
    todo_timeline.save_state(user_id, today, target_rows, target_state, user_id)
    return True


def on_restart(task, *, actor):
    """A restarted daily original (or latest daily reference) returns to today.

    An unarranged collection task stays unarranged. Explicit other references
    and future arrangements are not erased by a shared workflow operation.
    The workflow endpoint already owns the workspace lock.
    """
    from .task_document_workspace import enabled
    if enabled():
        from .task_document_daily import on_restart as restart_document
        return restart_document(task, actor=actor)
    today = timezone.localdate()
    owners = TaskTodoTimelineCursor.objects.filter(arrangements_enabled=True).values_list("owner_user_id", flat=True)
    candidates = {}
    from .models import TaskTodoTimelineVersion
    from .timeline_queries import versions_for_tasks
    versions = versions_for_tasks([task.pk], queryset=TaskTodoTimelineVersion.objects.filter(
        owner_user_id__in=owners, is_archived=False, date_only=True))
    for version in versions.iterator(chunk_size=100):
        positions = [("task", task.pk, value.get("isOriginal") is True)
                     for pk, value in version.task_placements.items()
                     if str(pk) == str(task.pk) and not value.get("hidden")]
        positions.extend(("category", int(row["id"]), row.get("isOriginal") is True)
                         for row in version.categories if str(row.get("contentTaskId")) == str(task.pk)
                         and row.get("displayType", "label") == "task")
        for kind, pk, original in positions:
            if original or version.effective_date <= today:
                candidates.setdefault(version.owner_user_id, []).append((original, version.effective_date, kind, pk))
    changed = False
    for owner, positions in candidates.items():
        _, source_day, kind, pk = max(positions)
        if source_day == today:
            continue
        source_rows, source_state = todo_timeline.state_for_date(owner, source_day, daily=True)
        target_rows, target_state = todo_timeline.state_for_date(owner, today, daily=True)
        tasks = _tasks_for(source_rows, source_state)
        transfer(owner, source_rows, source_state, target_rows, target_state, [(kind, pk)], tasks,
            source_day=source_day, target_day=today, actor=actor, rollover=True)
        todo_timeline.save_state(owner, source_day, source_rows, source_state, actor)
        todo_timeline.save_state(owner, today, target_rows, target_state, actor)
        changed = True
    return changed


def initialize(user_id, today):
    """One-time cutover: retain the collection; freeze today's existing display.

    The old shared tree remains intact. Historical endings and dated notes are
    retained using its current relationships, not invented historical layouts.
    Future work starts on its start date, never on every planned day.
    """
    rows, state = todo_timeline.state_for_date(user_id, today)
    tasks = _tasks_for(rows, state)
    parents = live_parents(rows, state)
    contents = content_map(rows, state)
    memo = {("category", row.pk) for row in rows if getattr(row, "default_role", "") == "memo"}
    excluded, _ = closure(parents, memo)
    # closure includes ancestor paths; memo is normally a fixed root.
    dates = {today}
    dates.update(task.start_date for task in tasks.values() if task.start_date and task.start_date > today)
    placed, snapshots = set(), {}
    for day in sorted(dates):
        seeds = [ref for ref, pk in contents.items() if ref not in excluded and pk in tasks
                 and pk not in placed
                 and task_timeline_periods.visible_on(tasks[pk], day, today=today, user_id=user_id)
                 and (day == today or tasks[pk].start_date == day)]
        seeds.extend(("category", row.pk) for row in rows if ("category", row.pk) not in excluded
                     and not getattr(row, "content_task_id", None) and getattr(row, "start_date", None) == day)
        if not seeds and day != today:
            continue
        target_rows, target_state = todo_timeline.state_for_date(user_id, day, daily=True)
        # Source is a projection of the collection, not a second daily position.
        copy_rows, copy_state = deepcopy(rows), deepcopy(state)
        transfer(user_id, copy_rows, copy_state, target_rows, target_state, seeds, tasks,
            source_day=today, target_day=day, actor=user_id, rollover=True, materialize=True)
        placed.update(content_map(target_rows, target_state).values())
        snapshots[day] = (target_rows, target_state)

    ended = {pk: date.fromisoformat(value) for pk, task in tasks.items()
             if task.workflow_stage in task_timeline_periods.TERMINAL_STAGES
             and (value := task_timeline_periods.terminal_date(task)) and value < today.isoformat()}
    history_days = set(ended.values()) | {row.start_date for row in rows
        if ("category", row.pk) not in excluded and not getattr(row, "content_task_id", None)
        and getattr(row, "start_date", None) and row.start_date < today}
    from .task_identity import is_original_todo_position
    original_ids = {pk for ref, pk in contents.items() if pk in tasks and is_original_todo_position(
        tasks[pk], user_id, *ref, categories=rows, assignments=state)}
    for day in sorted(history_days):
        seeds = [ref for ref, pk in contents.items() if ref not in excluded and ended.get(pk) == day]
        seeds.extend(("category", row.pk) for row in rows if ("category", row.pk) not in excluded
            and not getattr(row, "content_task_id", None) and getattr(row, "start_date", None) == day)
        if not seeds:
            continue
        target_rows, target_state = todo_timeline.state_for_date(user_id, day, daily=True)
        transfer(user_id, deepcopy(rows), deepcopy(state), target_rows, target_state, seeds, tasks,
            source_day=today, target_day=day, actor=user_id, rollover=True, reference=True)
        # An unfinished position belongs to its current arrangement; do not
        # recreate it in old dates while retaining an old completed child/note.
        detach_positions(target_rows, target_state, {ref for ref, pk in content_map(target_rows, target_state).items()
            if pk in tasks and tasks[pk].workflow_stage not in task_timeline_periods.TERMINAL_STAGES})
        snapshots[day] = (target_rows, target_state)
    claimed = set()
    for day, (target_rows, target_state) in sorted(snapshots.items()):
        by_id = {row.pk: row for row in target_rows}
        for ref, pk in content_map(target_rows, target_state).items():
            if pk not in ended:
                continue
            original = pk in original_ids and ended[pk] == day and pk not in claimed
            if ref[0] == "task":
                target_state.placements[pk]["isOriginal"] = original
            else:
                by_id[ref[1]].is_original = original
            if original:
                claimed.add(pk)
        todo_timeline.save_state(user_id, day, target_rows, target_state, user_id)


def ensure_current(user_id, *, today=None, enable=False, max_days=None, document_mode=None):
    """Commit each day's move atomically, releasing shared locks between days.

    The worker uses bounded batches; an interactive read catches up fully.
    Every step reloads the cursor under the existing lock order, so concurrent
    workers/readers cannot move a day twice or overwrite a newly edited day.
    """
    from .task_document_workspace import enabled
    if enabled() if document_mode is None else document_mode:
        from .task_document_daily import ensure_current as advance_documents
        return advance_documents(user_id, today=today, max_days=max_days)
    if not user_id:
        return
    today = today or timezone.localdate()
    cursor = TaskTodoTimelineCursor.objects.filter(owner_user_id=user_id).first()
    if not enable and not (cursor and cursor.arrangements_enabled):
        return
    if cursor and cursor.arrangements_enabled and cursor.rolled_through >= today:
        return
    advanced = 0
    while True:
        with transaction.atomic():
            list(TaskWorkspace.objects.select_for_update().values_list("pk", flat=True))
            view, _ = TaskUserView.objects.get_or_create(owner_user_id=user_id, key="todo_timeline",
                defaults={"name": "个人工作", "sort_order": 1})
            TaskUserView.objects.select_for_update().get(pk=view.pk)
            todo_timeline.ensure_baseline(user_id)
            cursor, _ = TaskTodoTimelineCursor.objects.select_for_update().get_or_create(owner_user_id=user_id,
                defaults={"started_on": today, "rolled_through": today})
            if not cursor.arrangements_enabled:
                initialize(user_id, today)
                cursor.started_on = cursor.rolled_through = today
                cursor.arrangements_enabled = True
            elif cursor.rolled_through < today and recover_historical_day(
                    user_id, before=cursor.rolled_through, today=today):
                # The recovered date and today committed together. Keep the
                # boundary pending so another batch can recover the next date.
                pass
            elif cursor.rolled_through < today:
                source_day = cursor.rolled_through
                target_day = source_day + timedelta(days=1)
                rows, state = todo_timeline.state_for_date(user_id, source_day, daily=True)
                tasks = _tasks_for(rows, state)
                seeds = [ref for ref, pk in content_map(rows, state).items()
                         if pk in tasks and rollover_seed(tasks[pk], source_day, user_id)]
                if seeds:
                    target_rows, target_state = todo_timeline.state_for_date(user_id, target_day, daily=True)
                    transfer(user_id, rows, state, target_rows, target_state, seeds, tasks,
                        source_day=source_day, target_day=target_day, actor=user_id, rollover=True,
                        deduplicate=False)
                    todo_timeline.save_state(user_id, source_day, rows, state, user_id)
                    todo_timeline.save_state(user_id, target_day, target_rows, target_state, user_id)
                    cursor.rolled_through = target_day
                else:
                    next_day = todo_timeline.active_versions(user_id).filter(date_only=True,
                        effective_date__gt=source_day, effective_date__lt=today).order_by("effective_date").values_list(
                            "effective_date", flat=True).first()
                    cursor.rolled_through = next_day or today
            cursor.save(update_fields=["started_on", "rolled_through", "arrangements_enabled"])
            caught_up = cursor.rolled_through >= today
        advanced += 1
        if caught_up or (max_days is not None and advanced >= max_days):
            return
