"""Keep acknowledged work reachable and retire references after reassignment."""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import copy, deepcopy

from django.db import connection
from django.db.models import Q

from . import task_document as graph
from .models import TaskItem, TaskMindMapDocument
from .task_permissions import TaskDomainError, can_view_task, request_actor_id, task_assignee_matches_user


REFERENCE_REQUIRED_REASON = "已接收任务须在接收方主树中保留至少一个位置，不能删除最后一条引用"
_planned_writes = ContextVar("task_receiver_planned_writes", default={})


def receiver_scope(document):
    if document.scope == "department" and document.department_id and document.kind == "tree":
        return "department", document.department_id
    if (document.scope == "person" and document.owner_user_id and not document.view_id
            and document.kind == "collection"):
        return "person", document.owner_user_id
    return None


def receiver_documents(kind, owner):
    """One definition for acceptance reuse and last-position protection.

    All date plans and private memo/custom maps are optional references;
    accepted personal work belongs in the permanent collection tree.
    Existing tasks outside this scope are not moved or repaired by reads.
    """
    documents = TaskMindMapDocument.objects.filter(deleted_at=None)
    if kind == "department":
        return documents.filter(scope="department", department_id=owner, kind="tree")
    return documents.filter(scope="person", owner_user_id=owner, view_id=None, kind="collection")


def _positions(data):
    return {row["taskId"] for row in data.get("nodes", []) if row.get("type") in {"task", "reference"}}


def receiver_position_protection(document, tasks, *, position_cache=None):
    """Read-only capabilities, without exposing other receiving-map positions.

    Single-node removal preserves children; branch deletion does not. A branch
    containing several copies must therefore be checked as a whole. Ordinary
    moves are deliberately unaffected; the write invariant checks their final
    receiving scope atomically.
    """
    scope = receiver_scope(document)
    if scope is None:
        return set(), set()
    kind, owner = scope
    protected = {str(task.pk) for task in tasks.values()
        if task.is_task and not task.is_deleted and task.record_origin == "local"
        and task.acceptance_state == "accepted" and (
            task.assignee_department_id == owner if kind == "department" else
            not task.assignee_department_id and task_assignee_matches_user(task, owner))}
    source = {row["id"]: row for row in document.document.get("nodes", [])}
    local = {}
    for row in source.values():
        if row.get("taskId") in protected and row.get("type") in {"task", "reference"}:
            local.setdefault(row["taskId"], []).append(row)
    if not local:
        return set(), set()
    position_cache = position_cache if position_cache is not None else {}
    if scope not in position_cache:
        documents = receiver_documents(kind, owner)
        positions = {}
        for map_id, data in documents.values_list("pk", "document").iterator(chunk_size=100):
            for task_id in _positions(data):
                positions.setdefault(task_id, set()).add(str(map_id))
        position_cache[scope] = positions
    elsewhere = {task_id for task_id in local
        if position_cache[scope].get(task_id, set()) - {str(document.pk)}}
    nodes, branches = set(), set()
    for task_id, positions in local.items():
        if task_id in elsewhere:
            continue
        # Deleting an original retires the business task, which intentionally
        # converts its references rather than retaining an acknowledgement.
        if any(row["type"] == "task" for row in positions):
            continue
        if len(positions) == 1:
            nodes.add(positions[0]["id"])
        common = None
        for row in positions:
            ancestors, key = set(), row["id"]
            while key and key not in ancestors and key in source:
                ancestors.add(key)
                key = source[key]["parentId"]
            common = ancestors if common is None else common & ancestors
        branches.update(common or ())
    return nodes, branches


def assert_retained_receiver_references(writes):
    """Judge the final receiving tree, including all writes in a transaction.

    Only removing an existing reference activates the invariant. A legitimate
    original deletion retires the task before documents are detached, so it is
    explicitly outside this rule. Pool/custom-view positions do not discharge
    a recipient's obligation to keep acknowledged work in their work plan.
    """
    proposed = dict(_planned_writes.get())
    proposed.update({str(document.pk): (document, data) for document, data in writes})
    affected = {}
    for document, data in writes:
        scope = receiver_scope(document)
        if scope is None:
            continue
        after = _positions(data)
        removed = {row["taskId"] for row in document.document.get("nodes", [])
            if row.get("type") == "reference" and row["taskId"] not in after}
        if removed:
            affected.setdefault(scope, set()).update(removed)
    for (kind, owner), removed in affected.items():
        assigned = Q(assignee_department_id=owner) if kind == "department" else (
            Q(assignee_department_id=None) & (Q(assignee_user_id=owner) | Q(assignees__user_id=owner)))
        tasks = TaskItem.objects.filter(assigned, pk__in=removed, is_task=True, is_deleted=False,
            record_origin="local", acceptance_state="accepted").prefetch_related("assignees").distinct()
        protected = {str(task.pk) for task in tasks if kind == "department" or task_assignee_matches_user(task, owner)}
        if not protected:
            continue
        documents = receiver_documents(kind, owner)
        remaining = set()
        for document in documents:
            candidate = proposed.get(str(document.pk), (document, document.document))[1]
            remaining.update(_positions(candidate))
        if protected - remaining:
            location = "全部任务" if kind == "person" else "接收方部门视图"
            raise TaskDomainError(f"已接收任务须在{location}中保留至少一个位置，不能删除最后一条引用",
                code="ACCEPTED_TASK_REFERENCE_REQUIRED", status=409)


@contextmanager
def planned_document_writes(writes):
    """Share final candidate documents with every guarded low-level write."""
    writes = list(writes)
    candidates = {**_planned_writes.get(), **{str(document.pk): (document, data) for document, data in writes}}
    token = _planned_writes.set(candidates)
    try:
        assert_retained_receiver_references(writes)
        yield
    finally:
        _planned_writes.reset(token)


def assignment_snapshot(task):
    # PATCH replaces both the model fields and its assignee rows. Freeze the
    # authority that existed before that replacement without copying rich
    # content or attachments, so a corrupt old reference cannot gain a title.
    before = copy(task)
    before._state = copy(task._state)
    before._state.fields_cache = dict(task._state.fields_cache)
    before._prefetched_objects_cache = dict(getattr(task, "_prefetched_objects_cache", {}))
    before._prefetched_objects_cache["assignees"] = list(task.assignees.all())
    # Include a stale legacy scalar in cleanup candidates; the old authority
    # check below will redact it if canonical rows never allowed that reader.
    users = {row.user_id for row in before._prefetched_objects_cache["assignees"]}
    if task.assignee_user_id:
        users.add(task.assignee_user_id)
    return {"user": task.assignee_user_id, "users": users, "department": task.assignee_department_id,
        "title": task.content, "task": before}


def detach_reassigned_references(request, task, previous, workspace, org_snapshot):
    """Retain only the previous title when the former recipient loses access.

    The actor's administrator privileges never decide another user's access.
    Department maps retain live references when an independently authorized
    member can still read the task; normal projection masks other members.
    """
    current_assignees = list(task.assignees.all())
    current_users = {row.user_id for row in current_assignees} or ({task.assignee_user_id} if task.assignee_user_id else set())
    if task.assignee_department_id:
        current_users = set()
    if (task.record_origin != "local" or not task.is_task
            or (previous["users"], previous["department"]) == (current_users, task.assignee_department_id)):
        return []
    from . import task_views as api
    from .task_document_conversion import AutomaticTextTitles
    from .task_document_service import _write
    scopes = Q(pk__in=[])
    former_users = previous["users"] - current_users
    if former_users:
        scopes |= Q(scope="person", owner_user_id__in=former_users)
    if previous["department"] and previous["department"] != task.assignee_department_id:
        scopes |= Q(scope="department", department_id=previous["department"], kind="tree")
    documents = TaskMindMapDocument.objects.select_for_update().filter(scopes, deleted_at=None)
    if connection.vendor == "postgresql":
        documents = documents.filter(task_ids__has_any_keys=[str(task.pk)])
    documents = list(documents.order_by("pk"))
    documents = [document for document in documents if any(row.get("type") == "reference"
        and row.get("taskId") == str(task.pk) for row in document.document["nodes"])]
    if not documents:
        return []
    audiences = AutomaticTextTitles(request, documents, [task, previous["task"]])
    subjects = {}
    administrators = audiences._administrator_readers()

    def reads(user, *, before=False, allow_admin=True):
        key = user, allow_admin
        if key not in subjects:
            subject = api._personal_work_subject_request(request, user, org_snapshot)
            # Resolve administrators once from the prepared authoritative
            # directory and app ACLs, never inherit the acting user's flag or
            # issue an Auth lookup per department member inside this lock.
            subject._task_company_admin = allow_admin and user in administrators
            subjects[key] = subject
        return can_view_task(subjects[key], previous["task"] if before else task, workspace)

    changed_ids = []
    for document in documents:
        readers = {document.owner_user_id} if document.scope == "person" else audiences.audience(document.namespace)
        # Global administration is a person's independent authority, not a
        # source grant held by every department to which that person belongs.
        allow_admin = document.scope == "person"
        if any(reads(user, allow_admin=allow_admin) for user in readers):
            continue
        title_readers = audiences.audience(document.namespace) or readers
        old_title = previous["title"] if title_readers and all(
            reads(user, before=True, allow_admin=allow_admin) for user in title_readers) else ""
        data = deepcopy(document.document)
        converted = set()
        for index, row in enumerate(data["nodes"]):
            if row.get("type") != "reference" or row.get("taskId") != str(task.pk):
                continue
            # Drop all task/projection metadata; retain the local branch and
            # its title only. No task ID remains for a later lookup or restore.
            data["nodes"][index] = {"id": row["id"], "parentId": row["parentId"], "type": "text",
                "text": old_title, "version": row.get("version", 1) + 1}
            if "side" in row:
                data["nodes"][index]["side"] = row["side"]
            converted.add(row["id"])
        graph.preserve_detached_text_capacity(data, converted)
        _write(document, data, request_actor_id(request))
        changed_ids.append(str(document.pk))
    return changed_ids
