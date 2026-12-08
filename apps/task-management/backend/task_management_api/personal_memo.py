"""Adopt the legacy private memo into the owner's one editable personal tree."""
from types import SimpleNamespace

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from . import todo_timeline
from .models import TaskItem, TaskTodoCategory, TaskTreeNode, TaskWorkspace


def own_memo_task(task, user_id):
    return bool(task.source_view_id and task.source_view.key == 'memo'
                and getattr(task, 'original_todo_category_id', None)
                and str(getattr(task, 'source_user_id', '')) == str(user_id))


def ensure_shared_memo(request):
    """Called by the new personal workspace before loading its authorized rows.

    Archive old occurrences, not content. Task IDs, provenance, dates, files and
    explicit references survive; only an original's location pointer changes.
    A single transaction and the existing workspace/user locks make adoption
    idempotent, including late writes from an older browser.
    """
    from . import task_views as api
    user_id = api.request_user_id(request)
    legacy_nodes = TaskTreeNode.objects.filter(
        tree_scope='person', tree_user_id=user_id, tree_view__key='memo',
        tree_view__owner_user_id=user_id, tree_view__is_deleted=False,
        is_deleted=False, task__is_deleted=False,
    )
    # Most reads need no adoption. Avoid the global workspace write lock on
    # that path; a late legacy write is picked up on the next workspace read.
    # When work exists, re-read everything under the original locks below.
    categories = todo_timeline.active_versions(user_id).values_list('categories', flat=True).first()
    if categories is not None and any(row.get('defaultRole') == 'memo' for row in categories) \
            and not legacy_nodes.exists():
        return
    with transaction.atomic():
        workspace = api.get_or_create_workspace(request)
        workspace = TaskWorkspace.objects.select_for_update().get(pk=workspace.pk)
        api._lock_todo_category_template(user_id)
        rows, assignments = todo_timeline.state_for_date(user_id, timezone.localdate())
        memo = next((row for row in rows if getattr(row, 'default_role', '') == 'memo'), None)
        created = memo is None
        if created:
            identity = TaskTodoCategory.objects.create(owner_user_id=user_id, name='备忘录',
                created_by=api.request_actor_id(request), updated_by=api.request_actor_id(request))
            memo = SimpleNamespace(pk=identity.pk, name='备忘录', parent_id=None, parent_task_id=None,
                parent_other=False, sort_order=0, default_role='memo')
            rows.append(memo)
            for row in rows:
                if getattr(row, 'default_role', '') in {'incoming', 'external-created'} \
                        and not row.parent_id and not row.parent_task_id:
                    row.parent_id, row.parent_other = memo.pk, False
        nodes = list(legacy_nodes.select_for_update(of=('self',))
            .select_related('task', 'tree_view').order_by('sort_order', 'id'))
        if not created and not nodes:
            return
        imported = {}
        prior = {str(row.legacy_memo_node_id): row for row in rows
                 if getattr(row, 'legacy_memo_node_id', None)}
        for node in nodes:
            task = node.task
            identity = TaskTodoCategory.objects.create(owner_user_id=user_id, name=task.content,
                created_by=api.request_actor_id(request), updated_by=api.request_actor_id(request))
            is_task = node.display_type == 'task' and task.is_task
            original = is_task and task.original_node_id == node.pk and task.created_by_user_id == user_id
            row = SimpleNamespace(pk=identity.pk, name=task.content, parent_id=memo.pk,
                parent_task_id=None, parent_other=False, sort_order=node.sort_order,
                display_type='task' if is_task else 'label', content_task_id=task.pk if is_task else None,
                is_original=original if is_task else None, legacy_memo_node_id=node.pk)
            imported[node.pk] = row
            rows.append(row)
            if is_task:
                assignments.placements.setdefault(task.pk, {'hidden': True, 'sortOrder': 0})
            if original:
                # Unlike new-task binding, migration must not rewrite source ACL.
                TaskItem.objects.filter(pk=task.pk).update(original_todo_category_id=row.pk)
        for node in nodes:
            if node.parent_node_id in imported:
                imported[node.pk].parent_id = imported[node.parent_node_id].pk
            elif str(node.parent_node_id) in prior:
                imported[node.pk].parent_id = prior[str(node.parent_node_id)].pk
        todo_timeline.validate_structure(rows, assignments)
        TaskTreeNode.objects.filter(pk__in=imported).update(is_deleted=True, version=F('version') + 1,
            updated_by=api.request_actor_id(request), updated_at=timezone.now())
        todo_timeline.save_state(user_id, timezone.localdate(), rows, assignments, api.request_actor_id(request))
        if nodes:
            api.record_history(request, target_type=api.TaskHistoryLog.TARGET_CATEGORY, target_id=memo.pk,
                target_name='个人工作', action='updated', action_label='合并备忘录结构',
                summary='将旧备忘录位置接入个人工作共享树，任务内容与来源不变',
                details={'memoNodeIds': [str(node.pk) for node in nodes],
                         'personalNodeIds': [str(row.pk) for row in imported.values()]})
        # Adding the fixed root is also a structural change, even in an empty
        # memo. Other clients must not receive new structure at an old revision.
        api.bump_workspace_revision(workspace, actor_id=api.request_actor_id(request))
