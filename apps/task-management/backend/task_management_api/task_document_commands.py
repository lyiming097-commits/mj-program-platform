"""Translate existing UI intents to document commands, never legacy writes.

The adapter is a transport boundary only: revisions, ACLs, canonical identities,
and the final tree are still validated by task_document_service in one commit.
"""
import re
import uuid

from .models import TaskMindMapDocument
from .task_permissions import TaskDomainError, request_user_id
from .task_document_workspace import context_document


POSITION = re.compile(r"^(?:map|text):([0-9a-f-]{36}):(.+)$")
TASK_FIELDS = {"content", "detailHtml", "assigneeUserIds", "assigneeUserId", "assigneeDepartmentId",
    "participantUserIds", "startDate", "estimatedCompletionDate", "planningHorizon", "taskLabels",
    "completionConfirmationRequired", "recipients"}


def position(value):
    found = POSITION.fullmatch(str(value or ""))
    if not found:
        return None
    try:
        uuid.UUID(found[1])
    except ValueError:
        return None
    return found.groups()


def _object(value):
    if not isinstance(value, dict):
        raise TaskDomainError("脑图操作参数无效", code="INVALID_MAP_COMMAND")
    return value


def _presentation_type(value):
    if value not in ("label", "task"):
        raise TaskDomainError("节点显示类型无效", code="INVALID_MAP_COMMAND")
    return "text" if value == "label" else "task"


def translate(request, envelope, workspace):
    method, args = envelope.get("method"), envelope.get("args")
    if not isinstance(method, str) or not isinstance(args, list) or len(args) > 4:
        raise TaskDomainError("脑图操作参数无效", code="INVALID_MAP_COMMAND")
    args = [*args, {}, {}, {}, {}]
    first, second, third, fourth = args[:4]
    context = envelope.get("context", {})
    if not isinstance(context, dict):
        raise TaskDomainError("脑图操作上下文无效", code="INVALID_MAP_COMMAND")
    versions = context.get("mapVersions", {})
    if not isinstance(versions, dict):
        raise TaskDomainError("缺少脑图版本", code="MAP_REVISION_REQUIRED", status=409)
    task_versions = context.get("taskVersions", {})
    if not isinstance(task_versions, dict):
        raise TaskDomainError("任务版本格式无效", code="INVALID_MAP_COMMAND")
    command = {"mapVersions": dict(versions), "taskVersions": dict(task_versions),
        "orgRevision": envelope.get("orgRevision", context.get("orgRevision"))}
    owner = request_user_id(request)

    def find(value):
        parsed = position(value)
        if not parsed:
            raise TaskDomainError("节点位置已变化，请刷新脑图", code="MAP_POSITION_REQUIRED", status=409)
        try:
            document = TaskMindMapDocument.objects.get(pk=parsed[0], deleted_at=None)
        except TaskMindMapDocument.DoesNotExist:
            raise TaskDomainError("脑图不存在", code="MAP_NOT_FOUND", status=404) from None
        return document, parsed[1]

    def map_for(spec, *, timeline=False):
        spec = _object(spec)
        if timeline:
            ctx = {"scope": "person", "ownerUserId": owner,
                "kind": "daily" if spec.get("dailyArrangement", True) else "collection",
                "effectiveDate": spec.get("effectiveDate") or spec.get("sourceDate")}
        else:
            ctx = {"scope": spec.get("treeScope", "person"),
                "ownerUserId": spec.get("treeUserId") or (None if spec.get("treeViewId") else owner),
                "departmentId": spec.get("treeDepartmentId"), "viewId": spec.get("treeViewId"),
                "kind": "tree"}
        document = context_document(request, ctx, workspace)
        if document._state.adding:
            command["mapVersions"].setdefault(str(document.pk), 0)
        elif timeline and spec.get("baseVersion") is not None:
            command["mapVersions"].setdefault(str(document.pk), spec["baseVersion"])
        return document, ctx

    def bind(document, ctx=None, *, destination=False):
        command["destinationMapId" if destination else "mapId"] = str(document.pk)
        if ctx:
            command["destinationContext" if destination else "mapContext"] = ctx

    def select(values):
        if not isinstance(values, list) or not values:
            raise TaskDomainError("请选择节点", code="INVALID_MAP_SELECTION")
        pairs = [find(value.get("id", value.get("nodeId")) if isinstance(value, dict) else value) for value in values]
        if len({str(doc.pk) for doc, _ in pairs}) != 1:
            raise TaskDomainError("一次操作只能选择同一张脑图的节点", code="INVALID_MAP_SELECTION")
        bind(pairs[0][0])
        command["nodeIds"] = list(dict.fromkeys(node for _, node in pairs))
        command["nodeVersions"] = {node: value["nodeVersion"] for value, (_, node) in zip(values, pairs)
            if isinstance(value, dict) and type(value.get("nodeVersion")) is int}
        for value, (doc, node) in zip(values, pairs):
            if isinstance(value, dict) and type(value.get("taskVersion")) is int:
                task_id = next((row.get("taskId") for row in doc.document["nodes"] if row["id"] == node), None)
                if task_id:
                    command["taskVersions"][task_id] = value["taskVersion"]
        return pairs[0][0]

    def target(spec, *, timeline=False, destination=False):
        spec = _object(spec)
        placement = spec.get("placement", "inside")
        ref = spec.get("target", {}) if timeline else {}
        value = ref.get("id") if isinstance(ref, dict) else None
        value = value or spec.get("targetNodeId") or spec.get("targetCategoryId") or spec.get("targetId")
        if isinstance(value, str) and value.startswith(("map:", "text:")) and not position(value):
            raise TaskDomainError("目标节点位置无效，请刷新脑图", code="MAP_POSITION_REQUIRED", status=409)
        if not position(value):
            value = spec.get("parentNodeId") or spec.get("categoryId") or spec.get("parentId")
        if isinstance(value, str) and value.startswith(("map:", "text:")) and not position(value):
            raise TaskDomainError("目标节点位置无效，请刷新脑图", code="MAP_POSITION_REQUIRED", status=409)
        if position(value):
            document, node = find(value)
            bind(document, destination=destination)
        else:
            document, ctx = map_for(spec, timeline=timeline)
            bind(document, ctx, destination=destination)
            node = document.document["rootId"]
        command.update(targetId=node, placement=placement)
        return document

    if method == "changeTaskPool":
        if not isinstance(first, dict) or first.get("action") not in ("reference", "accept", "arrange", "return"):
            raise TaskDomainError("任务池操作无效", code="INVALID_POOL_ACTION")
        if first["action"] != "reference":
            raise TaskDomainError("拖动仅添加引用，接收请使用任务卡片的接收按钮", code="POOL_ACCEPTANCE_COMMAND_REQUIRED", status=409)
        timeline = first.get("targetTimeline")
        target({**(_object(timeline) if timeline is not None else first),
            "placement": first.get("placement", "inside")}, timeline=timeline is not None)
        command.update(action="pool-reference", pool=first)
    elif method in {"createTask", "createCategory", "createTodoCategory"}:
        fields = dict(_object(second if method == "createTodoCategory" else first))
        text = first if method == "createTodoCategory" else fields.get("content", fields.get("name", ""))
        is_text = method != "createTask" or _presentation_type(fields.get("displayType", "task")) == "text"
        timeline = method == "createTodoCategory" or bool(fields.get("todoTimelineDate"))
        if timeline:
            spec = {**fields, **_object(fields.get("todoTimelineRevision", {})),
                "effectiveDate": fields.get("todoTimelineDate", fields.get("effectiveDate"))}
            anchor = fields.get("todoTimelineAfterNode") or fields.get("afterNode")
            parent = fields.get("todoTimelineCategoryId") or fields.get("parentId")
            if isinstance(anchor, dict) and position(anchor.get("id")):
                spec.update(target=anchor, placement="after")
            elif position(fields.get("afterCategoryId")):
                spec.update(target={"id": fields["afterCategoryId"]}, placement="after")
            elif position(parent):
                spec.update(target={"id": parent})
            target(spec, timeline=True)
        else:
            target(fields)
        command.update(action="create", type="text" if is_text else "task")
        if is_text:
            command["text"] = text
        else:
            command["task"] = {key: value for key, value in fields.items() if key in TASK_FIELDS}
    elif method in {"updateTask", "updateCategory", "updateTodoCategory"}:
        select([first])
        _object(second)
        command.update(action="rename", text=second.get("content", second.get("name", "")))
        if context.get("version") is not None:
            command["nodeVersions"] = {command["nodeIds"][0]: context["version"]}
    elif method in {"moveTaskNode", "moveTask", "batchTransferTreeNodes", "referenceAcrossViews",
                    "moveTodoTimelineNodes", "actOnTodoTimelineNodes", "createTaskNode", "createTaskReference"}:
        spec = dict(first) if isinstance(first, dict) else dict(_object(second))
        values = spec.get("sources") or ([spec["sourceNodeId"]] if spec.get("sourceNodeId") else [first])
        if not isinstance(values, list) or not values:
            raise TaskDomainError("请选择节点", code="INVALID_MAP_SELECTION")
        if "taskVersions" in spec:
            _object(spec["taskVersions"])
        for key in ("targetTimeline", "sourceTimeline", "sourceRevision"):
            if key in spec and spec[key] is not None:
                _object(spec[key])
        for key in ("action", "mode", "displayType"):
            if key in spec and not isinstance(spec[key], str):
                raise TaskDomainError("脑图操作参数无效", code="INVALID_MAP_COMMAND")
        direct = all(isinstance(value, dict) and not position(value.get("id")) for value in values)
        if direct and method in {"referenceAcrossViews", "createTaskNode", "createTaskReference"}:
            if spec.get("sourceDepartmentInbox"):
                from . import task_views as api
                from .department_work import inbox_members
                members = inbox_members(api, request, workspace, spec)
                task_ids = [str(member[3]) for member in members]
            else:
                task_ids = [str(value.get("id", value.get("taskId", ""))) for value in values]
            for value, key in zip(values, task_ids):
                if value.get("taskVersion") is not None:
                    command["taskVersions"][key] = value["taskVersion"]
            timeline = spec.get("targetTimeline")
            target({**(timeline or spec), "placement": spec.get("placement", "inside")}, timeline=timeline is not None)
            command.update(action="create-references", taskIds=task_ids)
            return command
        source = select(values)
        source_revision = spec.get("sourceRevision") or spec.get("sourceTimeline") or {}
        if isinstance(source_revision, dict) and source_revision.get("baseVersion") is not None:
            command["mapVersions"].setdefault(str(source.pk), source_revision["baseVersion"])
        if method in {"createTaskNode", "createTaskReference", "referenceAcrossViews"}:
            action = "reference"
        elif spec.get("action") in {"copy", "reference", "delete", "delete-selection", "remove", "convert", "group"}:
            action = "delete" if spec["action"] == "delete-selection" else spec["action"]
        elif spec.get("mode") == "copy":
            action = "reference" if spec.get("copyBehavior") == "reference" else "copy"
        else:
            action = "transfer"
        command.update(action=action, recursive=spec.get("includeDescendants", True))
        command["taskVersions"].update(spec.get("taskVersions", {}))
        if action in {"reference", "copy", "transfer"}:
            timeline = spec.get("targetTimeline")
            if timeline is None and method in {"moveTodoTimelineNodes", "actOnTodoTimelineNodes"}:
                timeline = {**spec, "effectiveDate": spec.get("effectiveDate", spec.get("targetDate"))}
            destination = target({**(timeline or spec), "placement": spec.get("placement", "inside")},
                timeline=timeline is not None, destination=True)
            # The collection remains the master position when arranged into a
            # date. Moving between days transfers only that day's occurrence.
            if action == "transfer" and source.pk != destination.pk and (
                    source.kind == "collection" and destination.kind == "daily"
                    or source.scope != destination.scope or source.owner_user_id != destination.owner_user_id
                    or source.view_id != destination.view_id or source.department_id != destination.department_id):
                command["action"] = "reference"
            bind(source)
        else:
            command.update(type=_presentation_type(spec.get("displayType", "task")),
                text=spec.get("name", ""), task={"content": spec.get("name", "")})
    elif method in {"groupSelectedNodes", "convertSelectedNodes", "removeTaskNodes", "deleteSelectedNodes",
                    "removeTaskNode", "deleteTaskNode", "deleteTodoCategory", "deleteCategory", "setNodePresentation"}:
        select(first if isinstance(first, list) else [first])
        command["action"] = {"groupSelectedNodes": "group", "convertSelectedNodes": "convert",
            "setNodePresentation": "convert", "removeTaskNodes": "remove", "removeTaskNode": "remove",
            "deleteTaskNode": "remove"}.get(method, "delete")
        if method == "groupSelectedNodes":
            command.update(type="task" if fourth == "task" else "text", text=second, task={"content": second})
        elif method in {"convertSelectedNodes", "setNodePresentation"}:
            command["type"] = _presentation_type(second)
            command["taskVersions"].update(_object(_object(third).get("taskVersions", {})))
    elif method == "deleteTask":
        from .models import TaskItem
        _object(second)
        if (not isinstance(first, (str, int)) or isinstance(first, bool)
                or not str(first).isascii() or not str(first).isdigit()
                or len(str(first)) > 19 or not 0 < int(first) < 2**63):
            raise TaskDomainError("任务编号无效", code="INVALID_MAP_COMMAND")
        task = TaskItem.objects.filter(pk=first, is_deleted=False, is_task=True).first()
        if not task or not task.original_document_id:
            raise TaskDomainError("任务本体不存在", code="TASK_NOT_FOUND", status=404)
        source = second.get("sourceNodeId")
        if not source:
            source = f"map:{task.original_document_id}:{task.original_document_node_id}"
        document = select([source])
        row = next((row for row in document.document["nodes"] if row["id"] == command["nodeIds"][0]), None)
        if not row or row["type"] not in {"task", "reference"} or row.get("taskId") != str(task.pk):
            raise TaskDomainError("删除位置与任务不一致，请刷新脑图", code="MAP_POSITION_REQUIRED", status=409)
        command.update(action="delete-task", taskId=str(task.pk))
        if second.get("version") is not None:
            command["taskVersions"][str(task.pk)] = second["version"]
    else:
        raise TaskDomainError("此操作尚未接入文档存储", code="INVALID_MAP_COMMAND")
    return command
