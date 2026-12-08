"""Atomic, project-scoped task layout changes. Ungrouped is represented by null."""
import hashlib
import json

from django.utils import timezone

from .locking import project_mutation
from ..tasks.models import ProjectTask, ProjectTaskGroup
from ..tasks.completion import COMPLETED_STATUSES, COMPLETED_SORT_ORDER_KEY, completed_sort_order
from ..shared.audit import record_audit_change
from ..shared.audit_snapshots import task_snapshot
from ..shared.exceptions import DomainError
from ..shared.services import actor_id


def layout_version(groups, tasks):
    value = [
        [(group.pk, group.name, group.sort_order) for group in sorted(groups, key=lambda g: g.pk)],
        [(task.pk, task.task_group_id, task.sort_order, task.status in COMPLETED_STATUSES,
          str(task.completed_at or ""), completed_sort_order(task)) for task in sorted(tasks, key=lambda t: t.pk)],
    ]
    return hashlib.sha256(json.dumps(value, separators=(",", ":")).encode()).hexdigest()


def group_payload(group):
    return {"id": group.pk, "name": group.name, "sortOrder": group.sort_order}


def stage_task_layout(stage):
    groups = list(stage.task_groups.all())
    tasks = [task for task in stage.tasks.all() if task.deleted_at is None]
    return {"taskGroups": [group_payload(group) for group in groups], "taskLayoutVersion": layout_version(groups, tasks)}


def locked_layout(stage, version):
    groups = list(ProjectTaskGroup.objects.select_for_update().filter(project_stage=stage))
    tasks = list(ProjectTask.objects.select_for_update().filter(project_stage=stage, deleted_at__isnull=True)
                 .select_related("project", "project_stage").order_by("sort_order", "id"))
    if not version or version != layout_version(groups, tasks):
        raise DomainError("任务分组、顺序或完成状态已变化，请刷新节点后重试", code="TASK_LAYOUT_CONFLICT", status_code=409)
    return groups, tasks


def ensure_name(name, groups, group_id=None):
    name = name.strip()
    if not name or len(name) > 128 or name == "未分组":
        raise DomainError("分组名称不能为空、不能使用“未分组”，且最多 128 字", code="INVALID_TASK_GROUP_NAME")
    if any(group.pk != group_id and group.name == name for group in groups):
        raise DomainError("当前节点已有同名分组", code="TASK_GROUP_NAME_CONFLICT", status_code=409)
    return name


def group_audit(request, stage, before, after, action):
    record_audit_change(request, object_type="project", object_id=stage.project_id, action="update",
                        summary=f"节点任务分组{action}：{stage.name}", before={"taskGroups": before}, after={"taskGroups": after})


def ordered_group_tasks(tasks, group_id):
    pending, done = [], []
    for task in tasks:
        if task.task_group_id == group_id:
            (done if task.status in COMPLETED_STATUSES else pending).append(task)
    pending.sort(key=lambda t: (t.sort_order, t.pk))
    done.sort(key=lambda t: (completed_sort_order(t) is None, completed_sort_order(t) or 0,
                             str(t.completed_at or ""), t.sort_order, t.pk))
    return pending, done


class TaskGroupService:
    @staticmethod
    @project_mutation
    def create(*, project, stage, name, layout_version, request):
        groups, _tasks = locked_layout(stage, layout_version)
        before = [group_payload(group) for group in groups]
        group = ProjectTaskGroup.objects.create(project_stage=stage, name=ensure_name(name, groups),
            sort_order=max((g.sort_order for g in groups), default=-1) + 1,
            created_by_user_id=actor_id(request), updated_by_user_id=actor_id(request))
        group_audit(request, stage, before, before + [group_payload(group)], "新增")
        return stage

    @staticmethod
    @project_mutation
    def rename(*, project, stage, group_id, name, layout_version, request):
        groups, _tasks = locked_layout(stage, layout_version)
        group = next((g for g in groups if g.pk == group_id), None)
        if group is None:
            raise DomainError("分组不存在", code="TASK_GROUP_NOT_FOUND", status_code=404)
        before = [group_payload(g) for g in groups]
        group.name = ensure_name(name, groups, group_id)
        group.updated_by_user_id = actor_id(request)
        group.save(update_fields=["name", "updated_by_user_id", "updated_at"])
        group_audit(request, stage, before, [group_payload(g) for g in groups], "重命名")
        return stage

    @staticmethod
    @project_mutation
    def delete(*, project, stage, group_id, layout_version, request):
        groups, tasks = locked_layout(stage, layout_version)
        group = next((g for g in groups if g.pk == group_id), None)
        if group is None:
            raise DomainError("分组不存在", code="TASK_GROUP_NOT_FOUND", status_code=404)
        pending, done = ordered_group_tasks(tasks, None)
        moved_pending, moved_done = ordered_group_tasks(tasks, group_id)
        remaining = [g for g in groups if g.pk != group_id]
        layout = [{"id": None, "taskIds": [t.pk for t in pending + moved_pending + done + moved_done],
                   "completedTaskIds": [t.pk for t in done + moved_done]}]
        for other in remaining:
            p, d = ordered_group_tasks(tasks, other.pk)
            layout.append({"id": other.pk, "taskIds": [t.pk for t in p + d], "completedTaskIds": [t.pk for t in d]})
        before = [group_payload(g) for g in groups]
        save_layout(stage, remaining, tasks, layout, request)
        # Clear deleted/soft-deleted historical task links too; no task is deleted.
        ProjectTask.objects.filter(task_group=group).update(task_group=None)
        group.delete()
        group_audit(request, stage, before, [group_payload(g) for g in remaining], "删除")
        return stage

    @staticmethod
    @project_mutation
    def reorder(*, project, stage, task_groups, layout_version, request):
        groups, tasks = locked_layout(stage, layout_version)
        before = [group_payload(g) for g in groups]
        save_layout(stage, groups, tasks, task_groups, request)
        group_audit(request, stage, before, [group_payload(g) for g in sorted(groups, key=lambda g: g.sort_order)], "排序")
        return stage


def save_layout(stage, groups, tasks, layout, request):
    ids = [row["id"] for row in layout]
    task_ids = [task_id for row in layout for task_id in row["taskIds"]]
    if (not ids or ids[0] is not None or len(ids) != len(set(ids))
            or set(ids) != {None, *(g.pk for g in groups)}
            or len(task_ids) != len(set(task_ids)) or set(task_ids) != {t.pk for t in tasks}):
        raise DomainError("节点任务或分组列表不完整，请刷新后重试", code="TASK_LAYOUT_CONFLICT", status_code=409)
    by_id = {t.pk: t for t in tasks}
    group_map = {g.pk: g for g in groups}
    now, user = timezone.now(), actor_id(request)
    # Validate the entire layout before any write.
    for row in layout:
        done = [task_id for task_id in row["taskIds"] if by_id[task_id].status in COMPLETED_STATUSES]
        expected = row["taskIds"][-len(done):] if done else []
        if row["completedTaskIds"] != done or expected != done:
            raise DomainError("任务完成分区已变化，请刷新后重试", code="TASK_LAYOUT_CONFLICT", status_code=409)
    for group_index, row in enumerate(layout):
        if row["id"] is not None:
            group = group_map[row["id"]]
            group.sort_order = group_index - 1
            group.updated_by_user_id = user
            group.save(update_fields=["sort_order", "updated_by_user_id", "updated_at"])
        done_orders = {task_id: i for i, task_id in enumerate(row["completedTaskIds"])}
        for index, task_id in enumerate(row["taskIds"]):
            task = by_id[task_id]
            if (task.task_group_id == row["id"] and task.sort_order == index
                    and (task_id not in done_orders or completed_sort_order(task) == done_orders[task_id])):
                continue
            before = task_snapshot(task)
            task.task_group_id, task.sort_order = row["id"], index
            if task_id in done_orders:
                task.extension = {**(task.extension or {}), COMPLETED_SORT_ORDER_KEY: done_orders[task_id]}
            task.updated_by_user_id, task.updated_at = user, now
            task.save(update_fields=["task_group", "sort_order", "extension", "updated_by_user_id", "updated_at"])
            record_audit_change(request, object_type="task", object_id=task.pk, action="update", summary=task.name,
                                before=before, after=task_snapshot(task))
