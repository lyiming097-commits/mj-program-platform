"""View teardown against document positions, preserving external task bodies."""
from collections import Counter
import hashlib
import json

from django.db import connection
from django.db.models import F, Q
from django.utils import timezone

from . import task_document as graph
from .models import TaskItem, TaskMindMapDocument, TaskUserView, TaskWorkspace
from .task_permissions import TaskDomainError
from .task_document_service import _write


def rename_root(request, view):
    from copy import deepcopy
    from . import task_views as api
    workspace = TaskWorkspace.objects.select_for_update().get(pk=api.get_or_create_workspace(request).pk)
    if not TaskUserView.objects.select_for_update().filter(pk=view.pk, is_deleted=False,
            owner_user_id=api.request_user_id(request)).exists():
        raise TaskDomainError("视图不存在", code="VIEW_NOT_FOUND", status=404)
    document = TaskMindMapDocument.objects.select_for_update().filter(view=view, deleted_at=None).first()
    if document is not None:
        data = deepcopy(document.document)
        root = graph.index(data)[data["rootId"]]
        root.update(text=view.root_name, version=root.get("version", 1) + 1)
        _write(document, data, api.request_actor_id(request))
        api.bump_workspace_revision(workspace, actor_id=api.request_actor_id(request))
        return {"revision": str(workspace.revision), "mapVersions": {str(document.pk): document.revision}}
    return {}


def has_remaining_positions(view, contents):
    """The final delete guard must inspect the active structural authority."""
    ids = {str(task.pk) for task in contents}
    documents = _affected_documents(view, ids)
    if connection.vendor == "postgresql":
        return documents.exists()
    return any(document.view_id == view.pk or ids.intersection(document.task_ids)
        for document in documents.only("view_id", "task_ids"))


def _affected_documents(view, task_ids):
    documents = TaskMindMapDocument.objects.filter(deleted_at=None)
    if connection.vendor == "postgresql":
        relevant = Q(view_id=view.pk)
        if task_ids:
            relevant |= Q(task_ids__has_any_keys=list(task_ids))
        documents = documents.filter(relevant)
    return documents


def _foreign_originals(documents, view, source_task_ids):
    """Historical bodies may live outside their immutable creation source."""
    return [row for document in documents if document.view_id == view.pk
        for row in document.document["nodes"]
        if row["type"] == "task" and row["taskId"] not in source_task_ids]


def _foreign_originals_reason(count):
    return f"本视图含 {count} 个来自其他视图的任务本体，删除会使任务失去本体位置。请先处理这些本体的位置，再删除视图。"


def deletion_plan(api, request, view, workspace):
    contents = list(TaskItem.objects.filter(source_view=view, is_deleted=False).order_by("pk"))
    keys = {str(task.pk) for task in contents}
    documents = list(_affected_documents(view, keys).order_by("pk"))
    affected = [doc for doc in documents if doc.view_id == view.pk or keys.intersection(doc.task_ids)]
    local = [row for doc in documents if doc.view_id == view.pk for row in doc.document["nodes"] if row["id"] != doc.document["rootId"]]
    all_counts = Counter(row["taskId"] for doc in affected for row in doc.document["nodes"] if row["type"] != "text")
    local_counts = Counter(row["taskId"] for row in local if row["type"] != "text")
    external = local_counts.keys() - keys
    external_reference_counts = Counter(row["taskId"] for row in local
        if row["type"] == "reference" and row["taskId"] in external)
    foreign_originals = _foreign_originals(documents, view, keys)
    foreign_original_counts = Counter(row["taskId"] for row in foreign_originals)
    external_tasks = {str(task.pk): task for task in api._task_queryset(include_legacy_structure=False).filter(pk__in=external)}

    def title(task, unavailable="无权查看的引用任务"):
        return task.content if task and api.can_view_task(request, task, workspace) else unavailable

    sources = [{"id": str(task.pk), "title": title(task), "kind": "task", "inViewCount": local_counts[str(task.pk)],
        "otherPositionCount": max(0, all_counts[str(task.pk)] - local_counts[str(task.pk)])} for task in contents]
    references = [{"id": key, "title": title(external_tasks.get(key)), "positionCount": external_reference_counts[key]}
        for key in sorted(external_reference_counts)]
    blocking_originals = [{"id": key, "title": title(external_tasks.get(key), "无权查看的任务本体"), "positionCount": foreign_original_counts[key]}
        for key in sorted(foreign_original_counts)]
    labels = [{"id": row["id"], "title": row["text"]} for row in local if row["type"] == "text"]
    signature = {"view": [view.pk, view.name, view.owner_user_id],
        "tasks": [[task.pk, task.version] for task in contents],
        "maps": [[str(doc.pk), doc.revision, doc.document] for doc in affected]}
    digest = hashlib.sha256(json.dumps(signature, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return {"viewId": str(view.pk), "viewName": view.name, "previewDigest": digest,
        "taskDeletionPreservesReferences": True,
        "canDelete": not foreign_originals,
        "blockingOriginals": blocking_originals, "blockingOriginalCount": len(foreign_originals),
        "blockedReason": _foreign_originals_reason(len(foreign_originals)) if foreign_originals else "",
        "sourceContents": sources, "externalReferences": references, "labels": labels,
        "counts": {"tasks": len(contents), "labels": len(labels), "externalTasks": len(external_reference_counts),
            "externalPositions": sum(row["positionCount"] for row in references),
            "otherPositions": sum(row["otherPositionCount"] for row in sources), "localNodes": len(local)}}, contents, [], local


def clear_view(api, request, view, contents):
    from .task_document_conversion import AutomaticTextTitles, detach_task_positions
    actor, now = api.request_actor_id(request), timezone.now()
    ids = {str(task.pk) for task in contents}
    documents = list(_affected_documents(view, ids).select_for_update().order_by("pk"))
    foreign_originals = _foreign_originals(documents, view, ids)
    if foreign_originals:
        raise TaskDomainError(_foreign_originals_reason(len(foreign_originals)),
            code="VIEW_DELETE_FOREIGN_ORIGINALS", status=409)
    tasks = {str(task.pk): task for task in api._task_queryset(include_legacy_structure=False).filter(pk__in=ids)}
    title_policy = AutomaticTextTitles(request, documents, tasks.values())
    # Retirement and all document changes share the enclosing transaction.
    # Mark legitimate source deletions before removing their receiver positions
    # so accepted-reference retention does not block the creator's deletion.
    TaskItem.objects.filter(pk__in=ids).update(is_deleted=True, version=F("version") + 1,
        original_document=None, original_document_node_id="", actor_user_id=actor, updated_at=now)
    for document in documents:
        if document.view_id == view.pk:
            _write(document, graph.new_document(document.document["nodes"][0].get("text", view.root_name)), actor)
            document.deleted_at = now
            document.save(update_fields=["deleted_at"])
        else:
            selected = [row["id"] for row in document.document["nodes"] if row.get("taskId") in ids]
            if selected:
                changed = detach_task_positions(document.document, tasks,
                    lambda row, task: title_policy.title(document, task), remove_originals=True)
                _write(document, changed, actor)
    for task in contents:
        api.record_history(request, target_type="task", target_id=task.pk, target_name=task.content,
            action="view_source_deleted", action_label="删除视图及源任务",
            summary=f"删除视图「{view.name}」及源任务本体；其他视图中的引用转为独立文本；归档快照保留")
