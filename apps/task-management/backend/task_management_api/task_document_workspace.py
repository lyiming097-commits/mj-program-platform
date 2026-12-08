"""Document-backed workspace loading; legacy tables are not structural inputs."""
from datetime import date, timedelta
import uuid

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from . import task_document as graph
from .models import TaskMindMapDocument, TaskWorkspace, TaskUserView
from .task_document_service import document_key, require_access
from .task_permissions import TaskDomainError, request_user_id, request_actor_id, can_view_task


NAMESPACE = uuid.UUID("b313a9b3-18ca-4622-a29e-25ed38fec9db")
PLAN_CALENDAR_DAYS = 42


def personal_plan_scope(params):
    """Opt-in plan data for the interactive calendar, with a bounded read by default."""
    mode = params.get("personalPlan")
    if mode is None:
        return None
    if mode not in {"calendar", "collection", "history", "location"}:
        raise TaskDomainError("工作计划读取范围无效", code="INVALID_PLAN_SCOPE")
    try:
        start_value = params["calendarStart"]
        selected_value = params["planDay"]
        start = date.fromisoformat(start_value)
        selected = date.fromisoformat(selected_value)
        if start.isoformat() != start_value or start.weekday() != 0 or selected.isoformat() != selected_value:
            raise ValueError
        week_start = selected - timedelta(days=selected.weekday())
        ranges = [(start, start + timedelta(days=PLAN_CALENDAR_DAYS - 1)),
                  (week_start, week_start + timedelta(days=6))]
    except (KeyError, ValueError, OverflowError):
        raise TaskDomainError("工作计划日期范围无效", code="INVALID_DATE") from None
    return {
        "mode": mode,
        "ranges": [[low.isoformat(), high.isoformat()] for low, high in ranges],
        "selectedDate": selected.isoformat(),
        "history": mode in {"history", "location"},
        "collection": mode in {"collection", "location"},
    }


def enabled(workspace=None):
    if workspace is not None:
        return workspace.document_storage_version >= 1
    return TaskWorkspace.objects.filter(key="default", document_storage_version__gte=1).exists()


def view_content_counts(views):
    """Tab metadata counts document positions, never retired node tables."""
    custom = {view.pk for view in views if not view.key}
    owners = {view.owner_user_id for view in views if view.key == "personal"}
    counts = {view.pk: 0 for view in views}
    personal_ids = {view.owner_user_id: view.pk for view in views if view.key == "personal"}
    for document in TaskMindMapDocument.objects.filter(deleted_at=None).filter(
            Q(view_id__in=custom) | Q(owner_user_id__in=owners, scope="person", kind="collection")
        ).only("view_id", "owner_user_id", "document"):
        key = document.view_id or personal_ids.get(document.owner_user_id)
        if key in counts:
            counts[key] += max(0, len(document.document.get("nodes", [])) - 1)
    return counts


def context_document(request, context, workspace, *, write=False):
    """Resolve a stored or virtual empty map. Reads never create database rows."""
    from . import task_views as api
    if not isinstance(context, dict):
        raise TaskDomainError("脑图上下文无效", code="INVALID_MAP_SCOPE")
    scope = context.get("scope", context.get("treeScope", "person"))
    kind = context.get("kind", "tree")
    if not isinstance(scope, str) or scope not in {"company", "department", "person", "personal"} or (
            not isinstance(kind, str) or kind not in {"tree", "daily", "collection", "memo", "pool"}):
        raise TaskDomainError("脑图归属无效", code="INVALID_MAP_SCOPE")
    if scope == "personal":
        scope = "person"
    explicit_owner = context.get("ownerUserId", context.get("treeUserId"))
    owner = str(explicit_owner or request_user_id(request)) if scope == "person" else ""
    department_id = api._parse_optional_id(context.get("departmentId", context.get("treeDepartmentId")), field="部门ID")
    view_id = api._parse_optional_id(context.get("viewId", context.get("treeViewId")), field="视图ID")
    day = None
    if kind == "daily":
        try:
            day = date.fromisoformat(str(context.get("effectiveDate", "")))
        except (TypeError, ValueError):
            raise TaskDomainError("计划日期无效", code="INVALID_DATE") from None
    if (scope != "department" and department_id) or (scope != "person" and (view_id or kind != "tree")):
        raise TaskDomainError("脑图归属无效", code="INVALID_MAP_SCOPE")
    title = {"daily": "我的工作计划", "collection": "全部计划", "memo": "备忘录"}.get(kind, "公司" if scope == "company" else "总目录")
    if view_id:
        view = TaskUserView.objects.filter(pk=view_id, is_deleted=False).first()
        if not view or (explicit_owner and view.owner_user_id != owner):
            raise TaskDomainError("视图不存在", code="VIEW_NOT_FOUND", status=404)
        owner = view.owner_user_id
        title = view.root_name
        if view.key == "personal":
            kind, view_id = "collection", None
        elif view.key == "memo":
            kind, view_id = "memo", None
        elif view.key:
            raise TaskDomainError("不能在此系统视图创建节点", code="INVALID_MAP_SCOPE")
    elif scope == "person" and kind == "tree":
        kind = "collection"
    key = document_key(scope, department_id, owner, view_id, kind=kind, day=day)
    document = TaskMindMapDocument.objects.select_related("view", "department").filter(key=key).first()
    if document is None:
        document = TaskMindMapDocument(id=uuid.uuid5(NAMESPACE, key), key=key, scope=scope,
            owner_user_id=owner, department_id=department_id, view_id=view_id, kind=kind,
            effective_date=day, document=graph.new_document(title))
    require_access(request, document, workspace, write=write)
    return document


def locked_document(request, map_id, context, workspace, *, write=False):
    try:
        identity = uuid.UUID(str(map_id))
    except (ValueError, TypeError, AttributeError):
        raise TaskDomainError("脑图编号无效", code="MAP_NOT_FOUND", status=404) from None
    document = TaskMindMapDocument.objects.select_for_update(of=("self",)).select_related("view", "department").filter(pk=identity).first()
    if document is None:
        document = context_document(request, context, workspace, write=write)
        if document.pk != identity:
            raise TaskDomainError("脑图编号与归属不一致", code="INVALID_MAP_SCOPE")
        # Called under the shared workspace lock; creation and command commit
        # together, including a rejected insertion or failed task write.
        document.save(force_insert=True)
    require_access(request, document, workspace, write=write)
    return document


def payload(request, *, view, department_id=None, tree_user_id="", tree_view_id=None, plan=None, _attempt=0):
    from . import task_views as api
    from .task_document_views import projection
    snapshot = api._org_snapshot(request, required=True)
    workspace = api.get_or_create_workspace(request)
    user = request_user_id(request)
    personal = view == "personal_work"
    if personal and (department_id is not None or tree_view_id is not None):
        raise TaskDomainError("工作计划不接受部门或自建视图参数", code="INVALID_VIEW_SCOPE")
    owner = tree_user_id or user
    people, read_only = [], False
    if personal:
        people = api._personal_work_people(request, snapshot[0], snapshot[1])
        if owner not in {row["userId"] for row in people}:
            raise TaskDomainError("无权查看该人员的工作计划", code="PERSONAL_WORK_FORBIDDEN", status=403)
        if owner != user:
            subject = api._personal_work_subject_request(request, owner, snapshot)
            result = payload(subject, view=view, tree_user_id=owner, plan=plan)
            result = api._personal_work_read_only(result)
            result.update(personalWorkReadOnly=True, personalWorkPeople=people,
                user={"id": user, "userId": user, "name": api.request_user_name(request),
                      "actorUserId": request_actor_id(request), "actorName": api.request_actor_name(request)})
            for item in result["tasks"]:
                item["personalWorkReadOnly"] = True
            for item in result["taskMapDocuments"]:
                item["canManage"] = False
            return result
        from .task_document_daily import ensure_current
        ensure_current(owner)
        workspace.refresh_from_db()
    base_view = "person" if personal else view
    source = {"org_snapshot": snapshot, "workspace": workspace, "tasks": [], "nodes": [], "document_metadata": True}
    result = api._workspace_payload(request, view=base_view, department_id=department_id,
        tree_user_id=tree_user_id,
        tree_view_id=tree_view_id, source_data=source, include_nodes=False, include_timeline=False)
    if base_view in {"person", "personal", "employee"}:
        owner = result.get("treeUserId") or owner
    query = TaskMindMapDocument.objects.filter(deleted_at=None).select_related("view", "department")
    virtual = []
    plan_years = []
    if personal:
        query = query.filter(scope="person", owner_user_id=owner, kind__in=["daily", "collection", "memo"])
        kinds = ("daily", "collection", "memo") if plan is None or plan["collection"] else ("daily",)
        if plan is not None:
            daily = query.filter(kind="daily")
            plan_years = list(daily.order_by().values_list("effective_date__year", flat=True).distinct())
            scope = Q(kind="daily")
            if not plan["history"]:
                calendar, selected_week = plan["ranges"]
                scope &= (Q(effective_date__range=calendar) | Q(effective_date__range=selected_week))
            if plan["collection"]:
                scope |= Q(kind__in=["collection", "memo"])
            query = query.filter(scope)
        virtual_date = plan["selectedDate"] if plan is not None else timezone.localdate().isoformat()
        for kind in kinds:
            virtual.append(context_document(request, {"scope": "person", "kind": kind, "ownerUserId": owner,
                "effectiveDate": virtual_date}, workspace))
    elif base_view in {"person", "personal", "employee"}:
        document = context_document(request, {"scope": "person", "ownerUserId": owner, "viewId": tree_view_id}, workspace)
        query = query.filter(pk=document.pk)
        virtual.append(document)
    elif base_view == "company":
        query = query.filter(scope="company")
        virtual.append(context_document(request, {"scope": "company"}, workspace))
    elif base_view == "department":
        ids = [row["id"] for row in result["departmentRoots"]]
        scope_filter = Q(scope="department", department_id__in=ids)
        if department_id is not None:
            scope_filter |= Q(scope="company")
        query = query.filter(scope_filter)
        for department in ids:
            virtual.append(context_document(request, {"scope": "department", "departmentId": department}, workspace))
    elif base_view == "others":
        query = query.filter(scope="person", kind__in=["tree", "collection", "memo"]).exclude(owner_user_id=user)
    elif base_view == "all":
        query = query.exclude(kind="pool")
    else:
        raise TaskDomainError("任务视图类型不支持", code="INVALID_VIEW")
    maps = {str(row.pk): row for row in virtual}
    for row in query:
        try:
            require_access(request, row, workspace)
        except TaskDomainError:
            continue
        maps[str(row.pk)] = row
    ids = {task_id for row in maps.values() for task_id in graph.task_ids(row.document)}
    task_query = api._task_queryset(include_legacy_structure=False).filter(is_task=True)
    include_created_tasks = personal and (plan is None or plan["collection"] or plan["history"])
    if include_created_tasks:
        # Full task, search, and source reads need the outgoing task summary.
        task_query = task_query.filter(Q(pk__in=ids) | Q(created_by_user_id=owner))
    elif base_view != "all":
        task_query = task_query.filter(pk__in=ids)
    tasks = {str(task.pk): task for task in task_query if can_view_task(request, task, workspace)}
    from .task_document_positions import prime
    prime(request, tasks, workspace, task_items=tasks)
    api.prime_read_summaries(request, list(tasks.values()))
    serialized = [api._serialize_task(task, request, workspace, include_legacy_structure=False,
        direct_view_scopes={"personal" if personal or base_view == "person" else base_view}) for task in tasks.values()]
    def relevant_task(task):
        if base_view == "others":
            return (task.assignee_user_id == user or any(person.user_id == user for person in task.assignees.all())
                or task.origin_scope == "person" and task.origin_user_id == user
                or any(recipient.recipient_type == "employee" and recipient.target_id == user for recipient in task.recipients.all()))
        return (task.origin_scope == "department" and task.origin_department_id == department_id
            or task.origin_scope == "company" and any(recipient.recipient_type == "department" and (
                recipient.department_id == department_id or recipient.department_id is None and recipient.target_id == str(department_id))
                for recipient in task.recipients.all()))

    documents = []
    for row in maps.values():
        projected = base_view == "others" or base_view == "department" and row.scope == "company"
        active = {node["id"] for node in row.document["nodes"] if node.get("taskId") in tasks
            and relevant_task(tasks[node["taskId"]])} if projected else None
        if projected and not active:
            continue
        rendered = projection(request, row, workspace, summaries=False, task_items=tasks,
            active_node_ids=active, structural_read_only=projected)
        if projected:
            rendered["projectionScope"] = base_view
        documents.append(rendered)
    if base_view != "all" and not personal:
        displayed_ids = {node["taskId"] for document in documents for node in document["document"]["nodes"] if node["type"] != "text"}
        serialized = [task for task in serialized if task["id"] in displayed_ids]
    result.update(documentStorageVersion=1, taskMapLocalEdits=True, taskDeletionPreservesReferences=True,
        independentAcceptanceSupported=True, taskMapDocuments=documents, tasks=serialized,
        taskCount=len(serialized), scopedNodeRemoval=False, nodeContentVersion=3,
        nodes=[], nodeCount=0, categories=[], categoryItems=[], todoTimelineVersions=[], personalCollectionVersions=[])
    if personal:
        result.update(personalWork=True, personalMasterTree=True, personalDailyArrangements=True,
            personalUnifiedTree=True, personalWorkReadOnly=read_only, personalWorkPeople=people,
            todoTaskIds=sorted(ids & tasks.keys()),
            outgoingTaskIds=[key for key, task in tasks.items() if task.created_by_user_id == owner
                and any(row["userId"] != owner for row in api._task_assignee_items(task))] if include_created_tasks else [])
        if plan is not None:
            result.update(personalPlan=plan, personalPlanYears=plan_years)
    current_revision = TaskWorkspace.objects.values_list("revision", flat=True).get(pk=workspace.pk)
    if current_revision != workspace.revision:
        if _attempt < 1:
            # Never return pre-transfer structure with post-transfer positions.
            request._task_document_positions = {}
            return payload(request, view=view, department_id=department_id, tree_user_id=tree_user_id,
                tree_view_id=tree_view_id, plan=plan, _attempt=_attempt + 1)
        raise TaskDomainError("任务正在更新，请刷新重试", code="WORKSPACE_READ_CONFLICT", status=409)
    return result
