"""Request-scoped position lookup for summaries and canonical navigation."""
from django.db import connection

from .models import TaskMindMapDocument
from .task_permissions import TaskDomainError, can_view_task


def prime(request, task_ids, workspace, *, task_items=None):
    from .task_document_service import require_access
    requested = {str(key) for key in task_ids}
    cache = getattr(request, "_task_document_positions", {})
    missing = requested - cache.keys()
    if not missing:
        return cache
    if task_items is None:
        from .task_views import _task_queryset
        task_items = {str(task.pk): task for task in _task_queryset(include_legacy_structure=False).filter(
            pk__in=missing, is_task=True)}
    readable = {key for key in missing if key in task_items and can_view_task(request, task_items[key], workspace)}
    for key in missing:
        cache[key] = {"all": [], "visible": [], "original": None}
    documents = TaskMindMapDocument.objects.filter(deleted_at=None).select_related("view", "department")
    if connection.vendor == "postgresql":
        documents = documents.filter(task_ids__has_any_keys=list(missing))
    for document in documents:
        try:
            require_access(request, document, workspace)
            visible = True
        except TaskDomainError:
            visible = False
        for row in document.document["nodes"]:
            key = row.get("taskId")
            if key not in missing:
                continue
            identity = f"map:{document.pk}:{row['id']}"
            cache[key]["all"].append(identity)
            if visible and key in readable:
                cache[key]["visible"].append(identity)
            if row["type"] == "task" and visible and key in readable:
                cache[key]["original"] = {"documentId": str(document.pk), "nodeId": identity,
                    "scope": document.scope, "kind": document.kind, "ownerUserId": document.owner_user_id,
                    "departmentId": str(document.department_id or ""), "viewId": str(document.view_id or ""),
                    "effectiveDate": document.effective_date.isoformat() if document.effective_date else "",
                    "name": document.view.name if document.view_id else document.department.name if document.department_id else
                        "公司任务" if document.scope == "company" else "备忘录" if document.kind == "memo" else "工作计划"}
    request._task_document_positions = cache
    return cache
