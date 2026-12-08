"""Retire label content only after its last live position is removed.

Callers authorize the position operation and hold the workspace lock in an
atomic transaction. Deleted positions and archived snapshots remain for audit.
"""
from collections import Counter

from django.db.models import Q

from .models import TaskItem, TaskTreeNode, TaskTodoTimelineVersion, TaskPoolState


def position_counts(categories, placements, keys):
    counts = Counter(str(row.get("contentTaskId")) for row in categories
                     if str(row.get("contentTaskId")) in keys)
    counts.update(str(pk) for pk, row in placements.items()
                  if str(pk) in keys and not row.get("hidden"))
    # Legacy structures can encode a parent only through its child. Such a
    # parent is still in use, but suppression markers are not positions.
    parents = {str(row.get("parentTaskId")) for row in categories}
    parents.update(str(row.get("parentTaskId")) for row in placements.values() if not row.get("hidden"))
    for pk in (parents & keys) - counts.keys():
        if not placements.get(pk, {}).get("hidden"):
            counts[pk] = 1
    return counts


def active_label_ids(ids):
    keys = {str(pk) for pk in ids}
    if not keys:
        return set()
    live = {str(pk) for pk in TaskTreeNode.objects.filter(task_id__in=keys, is_deleted=False)
            .filter(Q(tree_view__isnull=True) | Q(tree_view__is_deleted=False))
            .values_list("task_id", flat=True)}
    if keys <= live:
        return live
    for categories, placements in TaskTodoTimelineVersion.objects.filter(is_archived=False).values_list(
            "categories", "task_placements").iterator():
        live.update(position_counts(categories, placements, keys))
    for categories in TaskPoolState.objects.values_list("categories", flat=True).iterator():
        live.update(position_counts(categories, {}, keys))
    return live


def retire_unplaced_labels(request, ids):
    from . import task_views as api
    labels = list(TaskItem.objects.select_for_update().filter(
        pk__in=set(ids), is_task=False, is_deleted=False).order_by("pk"))
    live = active_label_ids(row.pk for row in labels)
    retired = []
    for label in labels:
        if str(label.pk) in live:
            continue
        label.is_deleted = True
        label.version += 1
        label.actor_user_id = api.request_actor_id(request)
        label.save(update_fields=["is_deleted", "version", "actor_user_id", "updated_at"])
        retired.append({"id": str(label.pk), "versionAfter": label.version})
        api.record_history(request, target_type=api.TaskHistoryLog.TARGET_TASK,
            target_id=label.pk, target_name=label.content, action="label_content_deleted",
            action_label="删除标签", summary="最后一个有效标签位置已删除，同步删除标签内容")
    return retired


def restore_retired_labels(request, records):
    from . import task_views as api
    for entry in records:
        label = TaskItem.objects.select_for_update().filter(pk=entry["id"]).first()
        if label is None or label.is_task or not label.is_deleted or label.version != entry["versionAfter"]:
            api._undo_error("被删除标签的内容已变化，无法撤销")
        label.is_deleted = False
        label.version += 1
        label.actor_user_id = api.request_actor_id(request)
        label.save(update_fields=["is_deleted", "version", "actor_user_id", "updated_at"])
    # The caller still checks the original position's current permissions and
    # versions; a failure rolls this restoration back along with the nodes.
