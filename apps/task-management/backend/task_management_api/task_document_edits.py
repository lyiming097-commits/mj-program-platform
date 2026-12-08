"""Small, atomic layout edits; never accept a client replacement of the graph."""
from copy import deepcopy
import uuid

from . import task_document as graph


def apply(request, document, edits, tasks, workspace):
    from .task_document_service import _require_nodes
    if not isinstance(edits, list) or not 1 <= len(edits) <= 200:
        raise graph.DocumentError("每批脑图编辑须包含 1 至 200 项")
    data = deepcopy(document.document)
    for edit in edits:
        if not isinstance(edit, dict):
            raise graph.DocumentError("脑图编辑格式无效")
        action = edit.get("action")
        fields = {
            "create-text": {"action", "id", "text", "targetId", "placement"},
            "rename-text": {"action", "id", "text"},
            "move": {"action", "nodeIds", "targetId", "placement"},
        }
        if not isinstance(action, str) or action not in fields or set(edit) - fields[action]:
            raise graph.DocumentError("不支持此脑图编辑")
        # Every step sees the preceding edits, including locally-created parents.
        document.document = data
        rows = graph.index(data)
        if action in {"create-text", "rename-text"}:
            key, text = edit.get("id"), edit.get("text")
            if not isinstance(key, str) or not isinstance(text, str):
                raise graph.DocumentError("文本节点格式无效")
        if action == "rename-text":
            row = rows.get(key)
            if not row or row["type"] != "text" or key == data["rootId"]:
                raise graph.DocumentError("只能修改普通文本节点")
            row.update(text=text, version=row.get("version", 1) + 1)
            graph.validate(data)
            continue
        target, placement = edit.get("targetId"), edit.get("placement", "inside")
        if not isinstance(target, str) or not isinstance(placement, str) or placement not in {"inside", "before", "after"}:
            raise graph.DocumentError("脑图落点无效")
        _require_nodes(request, document, [target], tasks, workspace)
        if action == "create-text":
            try:
                valid_id = str(uuid.UUID(key)) == key
            except ValueError:
                valid_id = False
            if not valid_id or key in rows:
                raise graph.DocumentError("新节点编号无效或已存在")
            data = graph.insert(data, [{"id": key, "parentId": "", "type": "text", "text": text, "version": 1}],
                target_id=target, placement=placement)
        else:
            selected = edit.get("nodeIds")
            if not isinstance(selected, list) or not selected:
                raise graph.DocumentError("请选择需要移动的节点")
            _require_nodes(request, document, selected, tasks, workspace, descendants=True)
            data = graph.move(data, selected, target_id=target, placement=placement)
    return data
