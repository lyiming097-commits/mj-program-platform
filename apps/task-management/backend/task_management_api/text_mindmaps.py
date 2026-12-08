"""Private text documents: one bounded read, document-local locking and retries."""
import hashlib
import json
import math
import uuid

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .models import TextMindMapDocument, TextMindMapWriteReceipt
from .request_json import read_object

MAX_DOCUMENT_BYTES = 8 * 1024 * 1024
MAX_NODES = 10000
MAX_DEPTH = 128
CAPABILITIES = {"branchSides": True}


def error(message, status=400, code="INVALID_TEXT_MAP"):
    return JsonResponse({"ok": False, "error": message, "code": code}, status=status)


def identity(request):
    # Only populated by the shared Auth middleware; request payload is untrusted.
    owner = str(getattr(request, "auth_user_id", "") or "").strip()
    actor = str(getattr(request, "auth_actor_user_id", "") or owner).strip()
    return owner, actor


def validate_document(value):
    if not isinstance(value, dict) or type(value.get("schemaVersion")) is not int or value["schemaVersion"] not in (1, 2):
        raise ValueError("脑图数据版本无效")
    nodes = value.get("nodes")
    if not isinstance(nodes, list) or not 1 <= len(nodes) <= MAX_NODES:
        raise ValueError(f"每张脑图需要 1～{MAX_NODES} 个节点")
    by_id, clean = {}, []
    for node in nodes:
        if not isinstance(node, dict):
            raise ValueError("节点格式无效")
        node_id, parent, text = node.get("id"), node.get("parentId"), node.get("text")
        if not isinstance(node_id, str) or not 1 <= len(node_id) <= 80 or node_id in by_id:
            raise ValueError("节点编号缺失或重复")
        if not isinstance(parent, str) or not isinstance(text, str) or "\x00" in text:
            raise ValueError("节点文字或父级格式无效")
        item = {"id": node_id, "parentId": parent, "text": text}
        if "side" in node:
            if value["schemaVersion"] != 2 or node["side"] not in ("left", "right"):
                raise ValueError("节点方向无效")
            item["side"] = node["side"]
        by_id[node_id] = item
        clean.append(item)
    root = value.get("rootId")
    if not isinstance(root, str) or root not in by_id or by_id[root]["parentId"]:
        raise ValueError("脑图根节点无效")
    children = {node_id: [] for node_id in by_id}
    for node in clean:
        if node["id"] == root:
            continue
        if node["parentId"] not in by_id:
            raise ValueError("节点父级不存在")
        children[node["parentId"]].append(node["id"])
    visited, stack = set(), [(root, 0)]
    while stack:
        node_id, depth = stack.pop()
        if node_id in visited or depth > MAX_DEPTH:
            raise ValueError("节点存在循环或层级过深")
        visited.add(node_id)
        stack.extend((child, depth + 1) for child in children[node_id])
    if len(visited) != len(nodes):
        raise ValueError("所有节点必须属于同一棵树，不能循环或脱离根节点")
    result = {"schemaVersion": value["schemaVersion"], "rootId": root, "nodes": clean}
    if len(json.dumps(result, ensure_ascii=False).encode()) > MAX_DOCUMENT_BYTES:
        raise ValueError("这张脑图内容过大，请拆分为多张脑图")
    return result


def metadata(row):
    return {"id": str(row.id), "title": row.title, "revision": row.revision,
        "sortOrder": row.sort_order, "deleted": row.deleted_at is not None,
        "updatedAt": row.updated_at.isoformat()}


@require_http_methods(["GET"])
def documents(request):
    owner, _ = identity(request)
    if not owner:
        return error("请先登录", 401, "USER_REQUIRED")
    rows = TextMindMapDocument.objects.filter(owner_user_id=owner,
        deleted_at__isnull=request.GET.get("deleted") != "1").defer("document").order_by("sort_order", "created_at", "id")
    response = JsonResponse({"ok": True, "items": [metadata(row) for row in rows], "capabilities": CAPABILITIES})
    response["Cache-Control"] = "private, no-store"
    return response


@csrf_exempt
@require_http_methods(["GET", "PUT"])
def document_item(request, document_id):
    owner, actor = identity(request)
    if not owner:
        return error("请先登录", 401, "USER_REQUIRED")
    if request.method == "GET":
        row = TextMindMapDocument.objects.filter(id=document_id, owner_user_id=owner, deleted_at__isnull=True).first()
        if row is None:
            return error("脑图不存在或已删除", 404, "TEXT_MAP_NOT_FOUND")
        response = JsonResponse({"ok": True, "item": {**metadata(row), "document": row.document}, "capabilities": CAPABILITIES})
        response["Cache-Control"] = "private, no-store"
        return response
    try:
        if len(request.body) > MAX_DOCUMENT_BYTES + 65536:
            return error("这张脑图内容过大，请拆分为多张脑图", 413)
        payload = read_object(request, allow_empty=False)
        operation_id = uuid.UUID(str(payload.get("operationId", "")))
        revision = payload.get("revision")
        if type(revision) is not int or revision < 0:
            raise ValueError("保存版本无效")
        action = payload.get("action", "save")
        if action not in {"save", "delete", "restore"}:
            raise ValueError("操作无效")
        content = validate_document(payload.get("document")) if action == "save" else None
        if content and content["schemaVersion"] == 2 and payload.get("documentSchemaVersion") != 2:
            return error("请重新打开文本脑图后再编辑，当前页面不支持左右布局", 409, "TEXT_MAP_CLIENT_UPDATE_REQUIRED")
        title = payload.get("title", "未命名脑图")
        if not isinstance(title, str) or not 1 <= len(title.strip()) <= 200:
            raise ValueError("脑图名称需要 1～200 个字")
        sort_order = payload.get("sortOrder", 0)
        if type(sort_order) not in (float, int) or not math.isfinite(sort_order) or abs(sort_order) > 1e15:
            raise ValueError("脑图排序无效")
        fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    except (ValueError, TypeError, UnicodeDecodeError, OverflowError):
        return error("脑图数据无效，请检查节点结构、名称和版本")
    with transaction.atomic():
        if revision == 0 and action == "save":
            row, _ = TextMindMapDocument.objects.get_or_create(id=document_id,
                defaults={"owner_user_id": owner, "updated_by": actor})
        row = TextMindMapDocument.objects.select_for_update().filter(id=document_id, owner_user_id=owner).first()
        if row is None:
            return error("脑图不存在或无权操作", 404, "TEXT_MAP_NOT_FOUND")
        receipt = TextMindMapWriteReceipt.objects.filter(document=row, operation_id=operation_id).first()
        if receipt:
            if receipt.fingerprint != fingerprint or receipt.actor_user_id != actor:
                return error("同一保存编号不能用于不同内容", 409, "TEXT_MAP_OPERATION_REUSED")
            return JsonResponse({"ok": True, "revision": receipt.revision, "replayed": True})
        if row.revision != revision:
            return error("这张脑图已在其他窗口更新，请保留草稿并重新核对", 409, "TEXT_MAP_REVISION_CONFLICT")
        if action == "save":
            if row.deleted_at is not None:
                return error("脑图已删除，请从已删除脑图中恢复", 409, "TEXT_MAP_DELETED")
            if row.document.get("schemaVersion", 1) > content["schemaVersion"]:
                return error("这张脑图已使用左右布局，请重新打开页面后再编辑", 409, "TEXT_MAP_CLIENT_UPDATE_REQUIRED")
            row.document, row.title, row.sort_order = content, title.strip(), sort_order
        elif action == "delete":
            row.deleted_at = timezone.now()
        else:
            row.deleted_at = None
        row.revision += 1
        row.updated_by = actor
        row.save()
        TextMindMapWriteReceipt.objects.create(document=row, operation_id=operation_id,
            actor_user_id=actor, owner_user_id=owner, fingerprint=fingerprint, action=action, revision=row.revision)
        return JsonResponse({"ok": True, **metadata(row)})
