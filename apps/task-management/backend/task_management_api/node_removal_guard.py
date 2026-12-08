"""Local optimistic guard for removing positions (never global task deletion).

Preview and commit both hold the workspace lock, as do tree writers. The signed
receipt binds the original selection and the *actual* promotion/cleanup scope,
including children hidden by filters or permissions. No hidden data is returned.
Legacy callers retain the strict workspace revision contract.
"""
import hashlib
import json

from django.core import signing
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .label_lifecycle import position_counts
from .models import TaskCategory, TaskPoolState, TaskTodoTimelineVersion, TaskTreeNode, TaskWorkspace
from .task_permissions import TaskDomainError

SALT = "task-node-removal-v1"


def conflict(message="删除影响的节点已变化，请核对后重新操作"):
    raise TaskDomainError(message, code="NODE_REMOVAL_CONFLICT", status=409)


def check_revision(payload, workspace, guard=None):
    from . import task_views as api
    if guard is None:
        return api._lock_revision(payload, workspace)
    value = payload.get("revision")
    if (isinstance(value, bool) or not isinstance(value, (str, int))
            or len(str(value)) > 20 or not str(value).isascii() or not str(value).isdigit()
            or not 0 < int(value) <= workspace.revision):
        conflict("任务数据版本无效，请刷新后重试")


def identity(request, workspace):
    from . import task_views as api
    return [workspace.pk, api.request_user_id(request), api.request_actor_id(request)]


def selection_specs(payload):
    from . import task_views as api
    _, specs = api._batch_transfer_source_specs({**payload, "mode": "copy"})
    if any(spec["kind"] != "task" for spec in specs):
        raise TaskDomainError("请选择升级后的任务或标签节点", code="INVALID_BATCH_SOURCES")
    # Canonical ordering allows the same selection order to change, not its IDs.
    return sorted(specs, key=lambda spec: spec["id"])


def read_guard(request, payload, workspace, *, specs=None, node_id=None):
    if "removalToken" not in payload:
        return None
    token = payload["removalToken"]
    try:
        if not isinstance(token, str) or len(token) > 50000:
            conflict("删除确认已失效，请重新选择节点")
        guard = signing.loads(token, salt=SALT, max_age=900)
    except signing.BadSignature:
        conflict("删除确认已失效，请重新选择节点")
    if not isinstance(guard, dict) or guard.get("identity") != identity(request, workspace):
        conflict("删除确认不属于当前身份，请重新选择节点")
    expected = guard.get("sources", [])
    if node_id is not None:
        version = payload.get("nodeVersion", payload.get("version"))
        if (len(expected) != 1 or expected[0]["id"] != node_id
                or str(expected[0]["nodeVersion"]) != str(version)):
            conflict()
    elif expected != specs:
        conflict()
    return guard


def selected_nodes(request, workspace, specs):
    from . import task_views as api
    selected = []
    for spec in specs:
        node = api._task_node_by_id(spec["id"])
        if not api.can_view_task_node(request, node, workspace) and not api.can_remove_task_node(request, node, workspace):
            raise TaskDomainError("来源节点不存在或无权查看", code="TASK_NODE_NOT_FOUND", status=404)
        if not api.can_remove_task_node(request, node, workspace):
            raise TaskDomainError("没有移除全部选中节点的权限", code="TASK_NODE_REMOVE_FORBIDDEN", status=403)
        api._lock_task_node_version(spec, node)
        if spec["sourceTreeKey"] != api._task_node_tree_key(api.task_node_tree_namespace(node)):
            conflict()
        selected.append(node)
    api._validate_task_node_removal(selected)
    return selected


def position(row, kind):
    common = [kind, row.pk, row.parent_node_id, row.sort_order,
              row.tree_scope, row.tree_department_id, row.tree_user_id, row.tree_view_id]
    if kind == "node":
        return common + [row.category_id, row.task_id, row.display_type, row.version, row.is_deleted]
    return common + [row.parent_id, row.name, row.is_active]


def scope_digest(nodes):
    from . import task_views as api
    containers = {container for node in nodes
                  for container in (api._task_node_container(node), ("node", node.pk))}
    scope = []
    for container in sorted(containers, key=str):
        kind = container[0]
        parent = None
        if kind == "node":
            parent = position(TaskTreeNode.objects.get(pk=container[1]), "node")
        elif kind == "category":
            parent = position(TaskCategory.objects.get(pk=container[1]), "category")
        scope.append([container, parent, [position(row, row_kind)
                     for row_kind, row in api._task_node_container_members(container)]])
    # Only selected content participates. Editing a sibling's title is unrelated
    # to promotion and must not reproduce the former global-version conflict.
    contents = sorted((node.task_id, node.task.version, node.task.is_task,
                       node.task.original_node_id) for node in nodes)
    keys = {str(node.task_id) for node in nodes if not node.task.is_task}
    label_positions = []
    if keys:
        label_positions.extend(["node", pk, task_id] for pk, task_id in TaskTreeNode.objects.filter(
            task_id__in=keys, is_deleted=False).filter(Q(tree_view__isnull=True) | Q(tree_view__is_deleted=False))
            .order_by("pk").values_list("pk", "task_id"))
        # Include only matching label membership, not another person's entire
        # date revision. This matches retire_unplaced_labels, including legacy
        # implicit parent positions and pool-held labels.
        for pk, categories, placements in TaskTodoTimelineVersion.objects.filter(is_archived=False).order_by("pk").values_list(
                "pk", "categories", "task_placements").iterator():
            counts = position_counts(categories, placements, keys)
            if counts:
                label_positions.append(["timeline", pk, sorted(counts.items())])
        for pk, categories in TaskPoolState.objects.order_by("pk").values_list("pk", "categories").iterator():
            counts = position_counts(categories, {}, keys)
            if counts:
                label_positions.append(["pool", pk, sorted(counts.items())])
    raw = json.dumps([scope, contents, label_positions], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def validate_guard(guard, nodes):
    if guard is not None and guard.get("digest") != scope_digest(nodes):
        conflict()


@csrf_exempt
@require_http_methods(["POST"])
def removal_preview(request):
    from . import task_views as api
    payload = api._body(request)
    if payload is None:
        return api._error("请求 JSON 格式错误", code="INVALID_JSON", status=400)
    try:
        specs = selection_specs(payload)
        originals = {int(row.get("nodeId") or row.get("node_id") or row.get("id")): row
                     for row in payload["sources"]}
        workspace = api.get_or_create_workspace(request)
        check_revision(payload, workspace, True)
        _, _, org_revision = api._preflight_directory_mutation(request, payload)
        with transaction.atomic():
            workspace = TaskWorkspace.objects.select_for_update().get(pk=workspace.pk)
            check_revision(payload, workspace, True)
            _, _, org_revision = api._refresh_directory_mutation(request, payload, org_revision)
            nodes = selected_nodes(request, workspace, specs)
            for node in nodes:
                original = originals[node.pk]
                if str(original.get("taskId")) != str(node.task_id):
                    conflict()
                # Hidden external content exposes version 0. The receipt still
                # binds its real server version through scope_digest, while
                # node identity/version and local management remain mandatory.
                if node.task.record_origin != "external" or api.can_view_task(request, node.task, workspace):
                    api._lock_task_version({"version": original.get("taskVersion")}, node.task)
            token = signing.dumps({"identity": identity(request, workspace), "sources": specs,
                                   "digest": scope_digest(nodes)}, salt=SALT, compress=True)
            return JsonResponse({"removalToken": token, "revision": str(workspace.revision),
                                 "orgRevision": org_revision})
    except TaskDomainError as exc:
        return api._domain_error(exc)
    except api.AuthOrgClientError as exc:
        return api._org_error(exc)
