"""Daily arrangement rollover using only mind-map documents for positions."""
from copy import deepcopy
from datetime import timedelta
import uuid

from django.db import connection, transaction
from django.utils import timezone

from . import task_document as graph
from .models import TaskItem, TaskMindMapDocument, TaskTodoTimelineCursor, TaskWorkspace
from .task_document_service import _bind, _write, document_key
from .task_document_workspace import NAMESPACE
from .daily_arrangements import rollover_seed, unfinished_on


def day_document(owner, day):
    key = document_key("person", owner=owner, kind="daily", day=day)
    return TaskMindMapDocument.objects.get_or_create(key=key, defaults={
        "id": uuid.uuid5(NAMESPACE, key), "scope": "person", "owner_user_id": owner,
        "kind": "daily", "effective_date": day, "document": graph.new_document("我的工作计划")})[0]


def carry(source, target, seeds, tasks, *, boundary, actor):
    """Move open positions and copy context, reusing a scheduled acceptance entry.

    The root is virtual. Text and finished context keep historical identities;
    their carried positions are fresh text/references. An unfinished original
    moves with its node ID and canonical pointer, never becomes two originals.
    """
    by_id = graph.index(source.document)
    selected = graph.descendants(source.document, seeds)
    for seed in seeds:
        parent = by_id[seed]["parentId"]
        while parent and parent not in selected:
            selected.add(parent)
            parent = by_id[parent]["parentId"]
    selected.discard(source.document["rootId"])
    existing = graph.index(target.document)
    source_day, target_day = source.effective_date.isoformat(), target.effective_date.isoformat()
    source_parents = {row["parentId"] for row in by_id.values()}
    target_parents = {row["parentId"] for row in existing.values()}
    target_tasks = {row["taskId"] for row in existing.values() if row.get("taskId")}
    # Only a bare automatically added start entry can yield to a carried
    # arrangement. Keep any grouping that the user has built around it.
    scheduled = {row["taskId"]: row["id"] for row in existing.values()
        if row["type"] == "reference" and row["id"] not in target_parents
        and row["parentId"] == target.document["rootId"]
        and row.get("meta", {}).get("acceptanceStartEntry") == target_day}
    mapping, moving, reused, replaced, rows = {}, set(), set(), set(), []
    for row in source.document["nodes"]:
        if row["id"] not in selected:
            continue
        task = tasks.get(row.get("taskId"))
        if row["type"] != "text" and not task:
            # The caller must not silently discard a missing task's children.
            raise graph.DocumentError("计划分支包含不存在的任务，请先修复该位置")
        meta = row.get("meta", {})
        move = bool(task and unfinished_on(task, boundary) and meta.get("acceptanceHistoricalStart") != source_day)
        if move:
            moving.add(row["id"])
            if (row["type"] == "reference" and row["parentId"] == source.document["rootId"]
                    and row["id"] not in source_parents
                    and meta.get("acceptanceScheduledStart") == target_day
                    and row["taskId"] in target_tasks):
                reused.add(row["id"])
                continue
            if row.get("taskId") in scheduled:
                replaced.add(scheduled[row["taskId"]])
        mapping[row["id"]] = row["id"] if move and row["id"] not in existing else graph.node_id()
    for original in source.document["nodes"]:
        if original["id"] not in selected or original["id"] in reused:
            continue
        row = deepcopy(original)
        row.update(id=mapping[original["id"]], parentId=mapping.get(original["parentId"], target.document["rootId"]),
            version=original.get("version", 1) + 1)
        graph.clear_position_meta(row, preserve_detached_text=True)
        scheduled_start = original.get("meta", {}).get("acceptanceScheduledStart")
        if original["id"] in moving and scheduled_start and scheduled_start > target_day:
            row.setdefault("meta", {})["acceptanceScheduledStart"] = scheduled_start
        if row["type"] == "task":
            if original["id"] in moving:
                task = tasks[row["taskId"]]
                if task.original_document_id != source.pk or task.original_document_node_id != original["id"]:
                    raise graph.DocumentError("顺延任务的本体位置不一致")
                _bind(task, target, row["id"])
            else:
                row["type"] = "reference"
        rows.append(row)
    if not rows and not reused:
        return False
    destination = graph.remove(target.document, replaced) if replaced else target.document
    if rows:
        destination = graph.insert(destination, rows, target_id=destination["rootId"])
    remaining = graph.remove(source.document, moving)
    from .task_acceptance_references import planned_document_writes
    with planned_document_writes([(source, remaining), (target, destination)]):
        _write(source, remaining, actor)
        if rows:
            _write(target, destination, actor)
    return True


def _tasks(documents):
    from .task_views import _task_queryset
    ids = {task_id for row in documents for task_id in graph.task_ids(row.document)}
    return {str(task.pk): task for task in _task_queryset(include_legacy_structure=False).filter(pk__in=ids, is_task=True)}


def ensure_current(owner, *, today=None, max_days=None):
    if not owner:
        return
    today = today or timezone.localdate()
    cursor = TaskTodoTimelineCursor.objects.filter(owner_user_id=owner).first()
    if cursor and cursor.rolled_through >= today:
        return
    steps = 0
    while True:
        with transaction.atomic():
            workspaces = list(TaskWorkspace.objects.select_for_update().order_by("pk"))
            first_day = TaskMindMapDocument.objects.filter(owner_user_id=owner, kind="daily", deleted_at=None,
                effective_date__lt=today).order_by("effective_date").values_list("effective_date", flat=True).first() or today
            cursor, _ = TaskTodoTimelineCursor.objects.select_for_update().get_or_create(owner_user_id=owner,
                defaults={"started_on": first_day, "rolled_through": first_day, "arrangements_enabled": True})
            if cursor.rolled_through >= today:
                return
            # Recover earlier missed open work once per new-day boundary. A
            # manual move to the past today waits until the next day as before.
            documents = list(TaskMindMapDocument.objects.select_for_update().filter(owner_user_id=owner,
                kind="daily", deleted_at=None, effective_date__lte=cursor.rolled_through).order_by("effective_date", "pk"))
            tasks = _tasks(documents)
            recovered, changed = False, False
            for source in documents:
                historical = source.effective_date < cursor.rolled_through
                boundary = today if historical else source.effective_date
                seeds = [row["id"] for row in source.document["nodes"]
                    if row.get("meta", {}).get("acceptanceHistoricalStart") != source.effective_date.isoformat()
                    and row.get("taskId") in tasks and rollover_seed(tasks[row["taskId"]], boundary, owner)]
                if not seeds:
                    continue
                target_day = today if historical else cursor.rolled_through + timedelta(days=1)
                target = day_document(owner, target_day)
                changed = carry(source, target, seeds, tasks, boundary=boundary, actor=owner)
                recovered = historical
                break
            if not recovered:
                if changed:
                    cursor.rolled_through += timedelta(days=1)
                else:
                    next_day = TaskMindMapDocument.objects.filter(owner_user_id=owner, kind="daily",
                        deleted_at=None, effective_date__gt=cursor.rolled_through,
                        effective_date__lte=today).order_by("effective_date").values_list("effective_date", flat=True).first()
                    cursor.rolled_through = next_day or today
                cursor.arrangements_enabled = True
                cursor.save(update_fields=["rolled_through", "arrangements_enabled"])
            if changed:
                from .task_permissions import bump_workspace_revision
                for workspace in workspaces:
                    bump_workspace_revision(workspace, actor_id=owner)
            steps += 1
            if cursor.rolled_through >= today or (max_days is not None and steps >= max_days):
                return


def on_restart(task, *, actor):
    today = timezone.localdate()
    candidates = {}
    # Source selection matches the old rule: original first, otherwise the
    # latest reference per owner. Future references are left untouched.
    documents = TaskMindMapDocument.objects.select_for_update().filter(kind="daily", deleted_at=None)
    if connection.vendor == "postgresql":
        documents = documents.filter(task_ids__has_key=str(task.pk))
    for document in documents:
        for row in document.document["nodes"]:
            if row.get("taskId") == str(task.pk) and (row["type"] == "task" or document.effective_date <= today):
                value = (row["type"] == "task", document.effective_date, row["id"], document)
                previous = candidates.get(document.owner_user_id)
                if previous is None or value[:3] > previous[:3]:
                    candidates[document.owner_user_id] = value
    changed = False
    for owner, (_, day, node_id, source) in candidates.items():
        if day == today:
            continue
        tasks = _tasks([source])
        tasks[str(task.pk)] = task
        changed = carry(source, day_document(owner, today), [node_id], tasks,
            boundary=today, actor=actor) or changed
    return changed
