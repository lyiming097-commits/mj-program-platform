"""Bounded, deterministic document operations without database or permissions.

The ordered nodes array is authoritative for sibling order. Text never owns a
TaskItem; both task and reference carry a direct taskId, never another node ID.
Callers authorize and lock documents/tasks before applying these operations.
"""
from copy import deepcopy
import json
import uuid


SCHEMA_VERSION = 1
MAX_NODES = 10000
MAX_DEPTH = 128
MAX_BYTES = 8 * 1024 * 1024
DETACHED_TEXT_BYTES = "detachedTextBytes"
NODE_TYPES = frozenset({"text", "task", "reference"})
POSITION_META = frozenset({"legacyNodeId", "legacyCategoryId", "legacyTaskPlacement",
    "startDate", "defaultRole", "rolledFromDate", "keepVisible", "keepSubtree", "parentOther",
    "legacyMemoNodeId", "labelBeforeStart", "inDay", "retainInOther", "otherSortOrder",
    "acceptanceHistoricalStart", "acceptanceStartEntry", "acceptanceScheduledStart", DETACHED_TEXT_BYTES})


class DocumentError(ValueError):
    pass


def node_id():
    return "n-" + uuid.uuid4().hex


def new_document(title="总目录"):
    return {"schemaVersion": SCHEMA_VERSION, "rootId": "root", "nodes": [
        {"id": "root", "parentId": "", "type": "text", "text": title, "version": 1},
    ]}


def _identity(value):
    return isinstance(value, str) and 0 < len(value) <= 191 and not any(ord(char) < 32 for char in value)


def encoded_bytes(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())


def capacity_bytes(document):
    """Charge normal content; retain server-materialized titles without truncation.

    The allowance is bounded by the title saved at detachment, stays attached
    to that text node, and cannot subsidize new nodes or longer text. Clients
    cannot submit positional metadata through any document command.
    """
    size = encoded_bytes(document)
    for row in document["nodes"]:
        # IDs/parent links and revisions are bounded server bookkeeping.
        # Promoting children to a longer parent ID, moving, or undoing must
        # never exhaust capacity without adding any user content.
        for field in ("id", "parentId"):
            size -= encoded_bytes(row[field]) - 2
        if "version" in row:
            size -= len(',"version":') + len(str(row["version"]))
        allowance = row.get("meta", {}).get(DETACHED_TEXT_BYTES)
        if allowance is None:
            continue
        metadata = row["meta"]
        plain = {key: value for key, value in metadata.items() if key != DETACHED_TEXT_BYTES}
        size -= (encoded_bytes(metadata) - encoded_bytes(plain)) if plain else (len(',"meta":') + encoded_bytes(metadata))
        size -= min(allowance, encoded_bytes(row["text"]) - 2)
    return size


def preserve_detached_text_capacity(document, node_ids):
    """Only trusted task-to-text lifecycle code may grant this allowance."""
    if not node_ids or capacity_bytes(document) <= MAX_BYTES:
        return
    for row in document["nodes"]:
        if row["id"] in node_ids and row["type"] == "text":
            row.setdefault("meta", {})[DETACHED_TEXT_BYTES] = encoded_bytes(row["text"]) - 2


def clear_position_meta(row, *, preserve_detached_text=False):
    metadata = row.pop("meta", {})
    if preserve_detached_text and row["type"] == "text" and DETACHED_TEXT_BYTES in metadata:
        row["meta"] = {DETACHED_TEXT_BYTES: metadata[DETACHED_TEXT_BYTES]}


def validate(document):
    """Reject malformed trees and task content smuggled into positional JSON."""
    if not isinstance(document, dict) or document.get("schemaVersion") != SCHEMA_VERSION:
        raise DocumentError("脑图文档版本无效")
    if set(document) - {"schemaVersion", "rootId", "nodes"}:
        raise DocumentError("脑图文档包含不支持的字段")
    rows = document.get("nodes")
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_NODES:
        raise DocumentError(f"脑图必须包含根节点，且不能超过 {MAX_NODES} 个节点")
    by_id, originals = {}, set()
    for row in rows:
        if not isinstance(row, dict) or not _identity(row.get("id")) or row["id"] in by_id:
            raise DocumentError("脑图节点编号无效或重复")
        if row.get("type") not in NODE_TYPES or not isinstance(row.get("parentId"), str):
            raise DocumentError("脑图节点类型或父级无效")
        if set(row) - {"id", "parentId", "type", "text", "taskId", "version", "side", "meta"}:
            raise DocumentError("任务业务字段不能保存在脑图节点中")
        if type(row.get("version", 1)) is not int or row.get("version", 1) < 1:
            raise DocumentError("脑图节点版本无效")
        if "side" in row and row["side"] not in {"left", "right"}:
            raise DocumentError("脑图分支方向无效")
        if "meta" in row and (not isinstance(row["meta"], dict) or set(row["meta"]) - POSITION_META
                or any(not isinstance(value, (str, int, bool, type(None))) for value in row["meta"].values())):
            raise DocumentError("脑图位置元信息无效")
        allowance = row.get("meta", {}).get(DETACHED_TEXT_BYTES)
        if DETACHED_TEXT_BYTES in row.get("meta", {}) and (
                row["type"] != "text" or type(allowance) is not int or allowance < 0):
            raise DocumentError("文本保留容量无效")
        if row["type"] == "text":
            if not isinstance(row.get("text"), str) or "taskId" in row:
                raise DocumentError("文本节点只保存文字，不关联任务")
        else:
            if (not isinstance(row.get("taskId"), str) or not row["taskId"].isascii()
                    or not row["taskId"].isdigit() or not 0 < int(row["taskId"]) < 2**63
                    or "text" in row):
                raise DocumentError("任务节点只关联任务编号，不保存任务标题")
            if row["type"] == "task":
                if row["taskId"] in originals:
                    raise DocumentError("同一任务不能有多个本体节点")
                originals.add(row["taskId"])
        by_id[row["id"]] = row
    root_id = document.get("rootId")
    if root_id not in by_id or by_id[root_id]["parentId"] or by_id[root_id]["type"] != "text":
        raise DocumentError("脑图根节点必须是没有父级的文本节点")
    # Linear traversal also checks disconnected cycles without recursion limits.
    children = {key: [] for key in by_id}
    for row in rows:
        if row["id"] == root_id:
            continue
        if row["parentId"] not in by_id:
            raise DocumentError("脑图节点的父级不存在")
        children[row["parentId"]].append(row["id"])
    seen, stack = set(), [(root_id, 0)]
    while stack:
        key, depth = stack.pop()
        if key in seen or depth > MAX_DEPTH:
            raise DocumentError("脑图存在循环或超过最大层级")
        seen.add(key)
        # Task identity may repeat through references; only node identity
        # defines the structure and its cycles.
        stack.extend((child, depth + 1) for child in children[key])
    if len(seen) != len(rows):
        raise DocumentError("脑图存在循环或孤立节点")
    if capacity_bytes(document) > MAX_BYTES:
        raise DocumentError("脑图文档超过大小限制")
    return document


def task_ids(document):
    return sorted({row["taskId"] for row in document["nodes"] if row["type"] != "text"})


def index(document):
    return {row["id"]: row for row in document["nodes"]}


def selected_roots(document, selected):
    by_id = index(document)
    requested = set(selected)
    if not requested or not requested.issubset(by_id):
        raise DocumentError("选中的脑图节点不存在")
    roots = []
    for row in document["nodes"]:
        if row["id"] not in requested:
            continue
        parent = row["parentId"]
        while parent and parent not in requested:
            parent = by_id[parent]["parentId"]
        if not parent:
            roots.append(row["id"])
    return roots


def descendants(document, selected, *, include_roots=True):
    children = {}
    for row in document["nodes"]:
        children.setdefault(row["parentId"], []).append(row["id"])
    result, stack = set(), list(selected)
    while stack:
        key = stack.pop()
        if key not in result:
            result.add(key)
            stack.extend(children.get(key, ()))
    return result if include_roots else result - set(selected)


def _destination(document, target_id, placement):
    target = index(document).get(target_id)
    if target is None or placement not in {"inside", "before", "after"}:
        raise DocumentError("脑图落点无效")
    if placement != "inside" and not target["parentId"]:
        raise DocumentError("固定根不能新增同级")
    return target["id"] if placement == "inside" else target["parentId"]


def insert(document, rows, *, target_id, placement="inside"):
    result = deepcopy(document)
    parent = _destination(result, target_id, placement)
    additions = deepcopy(rows)
    if not additions:
        return result
    ids = {row["id"] for row in additions}
    for row in additions:
        if row["parentId"] not in ids:
            row["parentId"] = parent
    at = len(result["nodes"])
    if placement != "inside":
        at = next(i for i, row in enumerate(result["nodes"]) if row["id"] == target_id)
        at += placement == "after"
    result["nodes"][at:at] = additions
    return validate(result)


def move(document, selected, *, target_id, placement="inside"):
    roots = selected_roots(document, selected)
    branch_ids = descendants(document, roots)
    if document["rootId"] in branch_ids or target_id in branch_ids:
        raise DocumentError("不能移动固定根或移动到自己的下级")
    remaining = deepcopy(document)
    moving = []
    for row in remaining["nodes"]:
        if row["id"] in branch_ids:
            if row["id"] in roots:
                row["version"] = row.get("version", 1) + 1
            moving.append(row)
    remaining["nodes"] = [row for row in remaining["nodes"] if row["id"] not in branch_ids]
    return insert(remaining, moving, target_id=target_id, placement=placement)


def remove(document, selected, *, subtree=False):
    result = deepcopy(document)
    by_id = index(result)
    removed = set(selected)
    if not removed.issubset(by_id) or document["rootId"] in removed:
        raise DocumentError("不能删除固定根或不存在的节点")
    if subtree:
        removed = descendants(document, removed)
    for row in result["nodes"]:
        if row["id"] in removed:
            continue
        parent = row["parentId"]
        while parent in removed:
            parent = by_id[parent]["parentId"]
        if parent != row["parentId"]:
            row.update(parentId=parent, version=row.get("version", 1) + 1)
    result["nodes"] = [row for row in result["nodes"] if row["id"] not in removed]
    return validate(result)


def copy_branch(document, selected, *, recursive=True, copy_task=None):
    """Reference by default. Independent task copies are an authorized callback."""
    roots = selected_roots(document, selected)
    ids = descendants(document, roots) if recursive else set(roots)
    ids.discard(document["rootId"])
    mapping = {key: node_id() for key in ids}
    rows = []
    for source in document["nodes"]:
        if source["id"] not in ids:
            continue
        row = deepcopy(source)
        row.update(id=mapping[source["id"]], parentId=mapping.get(source["parentId"], ""), version=1)
        row.pop("meta", None)
        if row["type"] != "text":
            row["type"] = "task" if copy_task else "reference"
            if copy_task:
                row["taskId"] = str(copy_task(row["taskId"]))
        rows.append(row)
    return rows
