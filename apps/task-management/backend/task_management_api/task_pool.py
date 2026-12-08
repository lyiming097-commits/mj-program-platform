"""Receiver-owned pending inbox; task-map commands commit acknowledgement."""
from collections import Counter, defaultdict
from types import SimpleNamespace

from django.db import connection, transaction
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from . import daily_arrangements as daily, todo_timeline
from .models import TaskItem, TaskPoolState, TaskTreeNode, TaskWorkspace
from .task_permissions import TaskDomainError, task_assignee_matches_user


def eligible(task, owner):
    from .pool_acceptance import pending
    external = (task.record_origin == "external" and task.is_task and not task.is_deleted
        and task.workflow_stage in {TaskItem.WORKFLOW_STAGE_PROCESSING, TaskItem.WORKFLOW_STAGE_PENDING_CONFIRMATION})
    return (pending(task) or external) and not task.assignee_department_id and task_assignee_matches_user(task, owner)


def assignment_stamp(task, owner):
    return next((row.created_at for row in task.assignees.all() if row.user_id == owner), task.created_at).isoformat()


def scheduled_counts(owner, *, workspace=None):
    # Any live work-plan position counts, regardless of the selected date/month.
    # Archived snapshots and parked pool branches are not current plan positions.
    from .task_document_workspace import enabled
    if enabled(workspace):
        from .task_document_pool import counts as document_counts
        return document_counts(owner, ["daily", "collection", "memo"])
    counts = _legacy_collection_task_counts(owner)
    for version in todo_timeline.active_versions(owner).filter(date_only=True).only(
            "categories", "task_placements", "assignments").iterator(chunk_size=200):
        counts.update(int(row["contentTaskId"]) for row in version.categories
                      if row.get("contentTaskId") and row.get("displayType") == "task")
        # Legacy assignments and placements can describe the same position.
        counts.update(int(pk) for pk in version.task_placements.keys() | version.assignments.keys()
                      if not version.task_placements.get(pk, {}).get("hidden"))
    return counts


def pool_rows(pool):
    version = SimpleNamespace(categories=pool.categories, assignments={}, task_placements={}, version=pool.version)
    rows, state = todo_timeline._state(pool.owner_user_id, todo_timeline.BASELINE_DATE, version, daily=True)
    content = daily.content_map(rows, state)
    live = set(TaskItem.objects.filter(pk__in=set(content.values()), is_deleted=False, is_task=True).values_list("pk", flat=True))
    daily.detach_positions(rows, state, {ref for ref, pk in content.items() if pk not in live})
    return rows, state


def save_pool(pool, rows):
    pool.categories = [todo_timeline.category_payload(row) for row in rows]
    pool.version += 1
    pool.save(update_fields=["categories", "version", "updated_at"])


def source_for(task, owner):
    if task.record_origin == "external":
        from .external_task_provider import providers
        binding = task.external_binding
        return {"key": f"external:{binding.app_id}",
                "name": providers().get(binding.app_id, {}).get("name", binding.app_id)}
    scope = task.source_scope or task.origin_scope
    department = task.source_department or task.origin_department
    if scope == "department" and department:
        return {"key": f"department:{department.pk}", "name": department.name}
    if scope == "company":
        return {"key": "company", "name": "公司任务"}
    if task.source_view_id and task.source_view.key not in {"personal", "todo_timeline", "memo"}:
        return {"key": f"view:{task.source_view_id}", "name": task.source_view.name}
    creator = str(task.created_by_user_id)
    return {"key": f"person:{creator}", "name": "自己创建" if creator == owner else task.created_by_name or creator}


def collection_task_counts(owner, *, memo_only=False, workspace=None):
    """Count live manually organized positions, regardless of task source.

    Automatic intake containers are not manual planning. Stop at their roles,
    not their names, so incoming work stays available until actually organized.
    Read only the owner's live collection; archived dates and other users' memo
    positions must not suppress this pool.
    """
    from .task_document_workspace import enabled
    if enabled(workspace):
        from .task_document_pool import counts as document_counts
        return document_counts(owner, ["memo"] if memo_only else ["collection", "memo"])
    return _legacy_collection_task_counts(owner, memo_only=memo_only)


def _legacy_collection_task_counts(owner, *, memo_only=False):
    rows, state = todo_timeline.state_for_date(owner, timezone.localdate())
    parents = daily.live_parents(rows, state)
    content = daily.content_map(rows, state)
    automatic = {("category", row.pk) for row in rows
                 if getattr(row, "default_role", "") in {"incoming", "external-created"}}
    children = defaultdict(list)
    for ref, parent in parents.items():
        children[parent].append(ref)
    pending = ([("category", row.pk) for row in rows if getattr(row, "default_role", "") == "memo"]
               if memo_only else [ref for ref, parent in parents.items() if parent[0] in {"day", "other"}])
    visited, counts = set(), Counter()
    while pending:
        ref = pending.pop()
        if ref in visited or ref in automatic:
            continue
        visited.add(ref)
        if ref in content:
            counts[content[ref]] += 1
        pending.extend(children.get(ref, ()))
    # Legacy clients can still write to their independent memo view. Once
    # adopted, these occurrences are soft-deleted and only the live tree above
    # decides membership, allowing migrated tasks to move out again.
    counts.update(TaskTreeNode.objects.filter(
        tree_scope="person", tree_user_id=owner, tree_view__key="memo",
        tree_view__owner_user_id=owner, tree_view__is_deleted=False,
        is_deleted=False, display_type="task", task__is_deleted=False, task__is_task=True,
    ).values_list("task_id", flat=True))
    return counts


def manual_memo_task_ids(owner, *, workspace=None):
    return set(collection_task_counts(owner, memo_only=True, workspace=workspace))


def available_tasks(api, request, workspace, owner):
    candidates = api._task_queryset(include_legacy_structure=not workspace.document_storage_version).select_related("source_department").filter(Q(assignees__user_id=owner) | Q(assignee_user_id=owner),
        Q(record_origin="local", acceptance_state="pending_acceptance", workflow_stage=TaskItem.WORKFLOW_STAGE_PROCESSING)
        | Q(record_origin="external", workflow_stage__in=[TaskItem.WORKFLOW_STAGE_PROCESSING,
            TaskItem.WORKFLOW_STAGE_PENDING_CONFIRMATION]),
        is_task=True, is_deleted=False, assignee_department=None).distinct()
    tasks = [task for task in candidates if eligible(task, owner) and api.can_view_task(request, task, workspace)]
    # External providers own their workflow. Preserve their existing unarranged
    # pool behavior without applying the local acknowledgement protocol.
    arranged = scheduled_counts(owner, workspace=workspace) if any(task.record_origin == "external" for task in tasks) else {}
    return [task for task in tasks if task.record_origin != "external" or not arranged.get(task.pk)]


def payload_for(api, request, workspace, pool):
    pool_version = 0 if workspace.document_storage_version else pool.version
    tasks = available_tasks(api, request, workspace, pool.owner_user_id)
    if workspace.document_storage_version:
        from .task_document_positions import prime
        prime(request, [task.pk for task in tasks], workspace, task_items={str(task.pk): task for task in tasks})
    api.prime_read_summaries(request, tasks)
    items = []
    for task in tasks:
        stamp = assignment_stamp(task, pool.owner_user_id)
        items.append({"task": api._serialize_task(task, request, workspace, include_search_detail=True),
            "placementAction": "reference",
            "source": source_for(task, pool.owner_user_id), "assignedAt": stamp,
            "isNew": pool.seen_assignments.get(str(task.pk)) != stamp,
            "hasSavedBranch": False, "scheduledCount": 0})
    items.sort(key=lambda row: (row["isNew"], row["assignedAt"], int(row["task"]["id"])), reverse=True)
    return {"items": items, "version": pool_version, "newCount": sum(row["isNew"] for row in items),
            "total": len(items),
            "supportsTerms": False, "acceptanceSupported": bool(workspace.document_storage_version),
            "independentAcceptanceSupported": bool(workspace.document_storage_version)}


@csrf_exempt
@require_http_methods(["GET", "POST"])
def task_pool(request):
    from . import task_views as api
    try:
        viewer = api.request_user_id(request)
        if not viewer:
            raise TaskDomainError("请先登录", code="USER_REQUIRED", status=401)
        payload = api._body(request) if request.method == "POST" else {}
        if not isinstance(payload, dict):
            raise TaskDomainError("请求 JSON 格式错误", code="INVALID_JSON")
        owner = api.identity(request.GET.get("userId") or viewer) if request.method == "GET" else viewer
        if request.method == "POST" and (payload.get("userId", viewer) != viewer or request.GET.get("userId", viewer) != viewer):
            raise TaskDomainError("任务池只能由本人操作", code="PERSONAL_WORK_FORBIDDEN", status=403)
        if request.method == "POST" and payload.get("action") == "classify":
            raise TaskDomainError("任务池已取消长短期分类，请刷新页面", code="POOL_TERMS_UNSUPPORTED")
        if request.method == "POST" and payload.get("action") in ("arrange", "return", "accept"):
            raise TaskDomainError("拖动仅添加引用，接收请使用任务卡片的接收按钮", code="POOL_ACCEPTANCE_COMMAND_REQUIRED", status=409)
        workspace = api.get_or_create_workspace(request)
        org_snapshot = api._org_snapshot(request, required=True)
        org_revision = org_snapshot[2]
        if owner != viewer:
            people = api._personal_work_people(request, org_snapshot[0], org_snapshot[1])
            if owner not in {row["userId"] for row in people}:
                raise TaskDomainError("无权查看该人员的个人工作", code="PERSONAL_WORK_FORBIDDEN", status=403)
            request = api._personal_work_subject_request(request, owner, org_snapshot)
        if request.method == "GET":
            # Pool reads are off the workspace's critical path. Do not hold the
            # shared write lock while serializing an owner's task list.
            pool = TaskPoolState.objects.filter(owner_user_id=owner).first() or TaskPoolState(owner_user_id=owner)
            data = payload_for(api, request, workspace, pool)
            if owner != viewer:
                data = api._personal_work_read_only(data)
                for item in data["items"]:
                    item["task"]["personalWorkReadOnly"] = True
            return JsonResponse({"ok": True, "pool": data, "readOnly": owner != viewer,
                "revision": str(workspace.revision), "orgRevision": org_revision})
        with transaction.atomic():
            workspace = TaskWorkspace.objects.select_for_update().get(pk=workspace.pk)
            pool, _ = TaskPoolState.objects.get_or_create(owner_user_id=owner)
            pool = TaskPoolState.objects.select_for_update().get(pk=pool.pk)
            result = {}
            if request.method == "POST":
                action = payload.get("action")
                if not isinstance(action, str):
                    raise TaskDomainError("任务池操作无效", code="INVALID_POOL_ACTION")
                if action == "seen":
                    values = payload.get("assignments")
                    if not isinstance(values, dict) or len(values) > 5000:
                        raise TaskDomainError("提醒记录格式无效", code="INVALID_POOL_RECEIPTS")
                    available = {str(task.pk): assignment_stamp(task, owner)
                                 for task in available_tasks(api, request, workspace, owner)}
                    pool.seen_assignments.update({pk: stamp for pk, stamp in values.items() if available.get(pk) == stamp})
                    pool.save(update_fields=["seen_assignments", "updated_at"])
                else:
                    raise TaskDomainError("任务池操作无效", code="INVALID_POOL_ACTION")
            return JsonResponse({"ok": True, **result, "pool": payload_for(api, request, workspace, pool),
                "revision": str(workspace.revision), "orgRevision": org_revision})
    except TaskDomainError as exc:
        return api._domain_error(exc)
    except api.AuthOrgClientError as exc:
        return api._org_error(exc)


def detach_converted_tasks(tasks):
    """Retired task references also become independent labels in parked branches."""
    from .task_label_conversion import detach_category
    candidates = TaskPoolState.objects.all()
    if connection.vendor == "postgresql":
        matching = Q(pk__in=[])
        for pk in tasks:
            matching |= Q(categories__contains=[{"contentTaskId": str(pk)}]) | Q(categories__contains=[{"contentTaskId": pk}])
        candidates = candidates.filter(matching)
    for pool in candidates.select_for_update():
        if not any(int(row.get("contentTaskId") or 0) in tasks for row in pool.categories):
            continue
        rows, _ = pool_rows(pool)
        for row in rows:
            if row.content_task_id in tasks:
                detach_category(row, tasks[row.content_task_id].content)
        save_pool(pool, rows)
