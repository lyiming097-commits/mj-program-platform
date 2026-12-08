"""Stable original/reference identity, independent from dates and parents."""

from .models import TaskItem


def is_original_todo_position(task, user_id, kind, node_id, *, incoming=False, day=None,
                              categories=None, assignments=None, daily=False):
    from .personal_memo import own_memo_task
    if (task.record_origin == "external" or task.is_deleted or not task.is_task or incoming
            or str(task.created_by_user_id) != str(user_id)
            or (str(task.personal_work_owner_id) != str(user_id) and not own_memo_task(task, user_id))):
        return False
    if categories is None and day is not None:
        from . import todo_timeline
        categories, assignments = todo_timeline.state_for_date(user_id, day, daily=daily)
    if categories is not None:
        if getattr(assignments, "daily", False):
            if kind == "task":
                position = assignments.placements.get(task.pk, {})
                return not position.get("hidden") and position.get("isOriginal") is True
            row = next((row for row in categories if str(row.pk) == str(node_id)), None)
            return bool(row and getattr(row, "content_task_id", None) == task.pk
                        and getattr(row, "is_original", False) is True)
        if kind == "category":
            row = next((row for row in categories if str(row.pk) == str(node_id)), None)
            if row is None or str(getattr(row, "content_task_id", "")) != str(task.pk):
                return False
            if getattr(row, "is_original", None) is not None:
                return row.is_original
        elif any(getattr(row, "content_task_id", None) == task.pk
                 and (getattr(row, "is_original", None) is True
                      or (row.pk == task.original_todo_category_id and getattr(row, "is_original", None) is not False))
                 for row in categories):
            return False
        elif kind == "task":
            return str(node_id) == str(task.pk) and not (
                assignments is not None and assignments.placements.get(task.pk, {}).get("hidden"))
    if task.original_todo_category_id:
        return kind == "category" and str(node_id) == str(task.original_todo_category_id)
    return kind == "task" and str(node_id) == str(task.pk)


def bind_todo_original(task_id, user_id, category_id):
    # Called only for new hard copies/first task creation. Daily materialization
    # and rollover never change creation authority or the original source ID.
    TaskItem.objects.filter(pk=task_id, record_origin="local").update(source_scope="person",
        source_user_id=user_id, source_department=None, source_view=None,
        original_todo_category_id=category_id)


def delete_todo_positions(task_id):
    """Remove dated occurrences and promote surviving children atomically."""
    return delete_todo_positions_many({task_id})


def prune_content_positions(categories, placements, task_ids):
    """Remove only these contents, lifting survivors past every removed ancestor.

    Shared by view deletion's timeline and parked-pool cleanup. Archived
    snapshots are not live positions and are intentionally left untouched.
    """
    from copy import deepcopy
    task_keys = {str(pk) for pk in task_ids}
    categories, placements = deepcopy(categories), deepcopy(placements)
    removed_categories = {str(row["id"]) for row in categories if str(row.get("contentTaskId")) in task_keys}
    if not removed_categories and not task_keys.intersection(placements) and not any(
        str(row.get("parentTaskId")) in task_keys for row in [*categories, *placements.values()]):
        return None

    def parent(row, category=False):
        category_id = row.get("parentId" if category else "categoryId")
        if category_id:
            return "category", str(category_id)
        if row.get("parentTaskId"):
            return "task", str(row["parentTaskId"])
        return ("other", "") if row.get("parentOther") or (not category and not row.get("inDay")) else ("day", "")

    parents = {("category", str(row["id"])): parent(row, True) for row in categories}
    parents.update({("task", str(pk)): parent(row) for pk, row in placements.items()})
    removed = {("category", pk) for pk in removed_categories} | {("task", pk) for pk in task_keys}

    def lift(row, category=False):
        destination = parent(row, category)
        if destination not in removed:
            return row
        seen = set()
        while destination in removed and destination not in seen:
            seen.add(destination)
            destination = parents.get(destination, ("day", ""))
        if destination in removed:
            destination = ("day", "")
        kind, pk = destination
        row["parentId" if category else "categoryId"] = pk if kind == "category" else ""
        row["parentTaskId"] = pk if kind == "task" else ""
        if category:
            row["parentOther"] = kind == "other"
        else:
            row["inDay"] = kind == "day"
        return row

    return (
        [lift(row, True) for row in categories if str(row["id"]) not in removed_categories],
        {pk: lift(row) for pk, row in placements.items() if str(pk) not in task_keys},
    )


def delete_todo_positions_many(task_ids):
    from .models import TaskTodoTimelineVersion
    changed = []
    if not task_ids:
        return changed
    for version in TaskTodoTimelineVersion.objects.select_for_update().filter(is_archived=False):
        pruned = prune_content_positions(version.categories, version.task_placements, task_ids)
        if pruned is None:
            continue
        before = {"categories": version.categories, "task_placements": version.task_placements,
                  "assignments": version.assignments}
        version.categories, version.task_placements = pruned
        version.assignments = {pk: str(row["categoryId"]) for pk, row in version.task_placements.items() if row.get("categoryId")}
        version.version += 1
        version.save(update_fields=["categories", "task_placements", "assignments", "version", "updated_at"])
        changed.append({"id": version.pk, "versionAfter": version.version, "before": before})
    return changed


def restore_todo_positions(changes):
    from .models import TaskTodoTimelineVersion
    from .task_permissions import TaskDomainError
    for change in changes:
        version = TaskTodoTimelineVersion.objects.select_for_update().filter(pk=change["id"], is_archived=False).first()
        if version is None or version.version != change["versionAfter"]:
            raise TaskDomainError("日期结构已变化，无法撤销删除", code="UNDO_CONFLICT", status=409)
        for key, value in change["before"].items():
            setattr(version, key, value)
        version.version += 1
        version.save(update_fields=["categories", "task_placements", "assignments", "version", "updated_at"])


def prime_deletion_positions(request, task_ids):
    from collections import defaultdict
    from django.db import connection
    from django.db.models import Q
    from .models import TaskTodoTimelineVersion
    cache = getattr(request, "_task_dated_position_ids", defaultdict(set))
    loaded = getattr(request, "_task_dated_position_loaded", set())
    missing = {str(pk) for pk in task_ids} - loaded
    if not missing:
        return
    query = TaskTodoTimelineVersion.objects.filter(is_archived=False)
    if connection.features.supports_json_field_contains:
        condition = Q(task_placements__has_any_keys=sorted(missing))
        for pk in missing:
            condition |= Q(categories__contains=[{"contentTaskId": pk}])
            if pk.isdigit():
                condition |= Q(categories__contains=[{"contentTaskId": int(pk)}])
        query = query.filter(condition)
    for owner, day, daily, categories, placements in query.values_list(
            "owner_user_id", "effective_date", "date_only", "categories", "task_placements"):
        for row in categories:
            pk = str(row.get("contentTaskId", ""))
            if pk in missing:
                scope = (day.isoformat(),) if daily and not row.get("isOriginal") else ()
                cache[pk].add((owner, *scope, "category", str(row["id"])))
        for pk, row in placements.items():
            if str(pk) in missing and not row.get("hidden"):
                scope = (day.isoformat(),) if daily and not row.get("isOriginal") else ()
                cache[str(pk)].add((owner, *scope, "task", str(pk)))
    request._task_dated_position_ids = cache
    request._task_dated_position_loaded = loaded | missing


def deletion_position_count(request, task, active_nodes):
    """Count independent daily references; a rolling original still counts once."""
    prime_deletion_positions(request, [task.pk])
    cache = request._task_dated_position_ids
    positions = set(cache.get(str(task.pk), ()))
    # The canonical personal-work node and its rolling primary presentation
    # describe the same original position, rather than two references.
    primary = (task.personal_work_owner_id, "task", str(task.pk))
    if task.personal_work_owner_id and not task.original_todo_category_id:
        positions.add(primary)
        if any(node.pk == task.original_node_id for node in active_nodes):
            positions.discard(primary)
    return len(active_nodes) + len(positions)
