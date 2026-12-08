from __future__ import annotations

import json


AUDIT_OBJECT_TYPE_CHOICES = (
    ("app_permissions", "应用权限配置"),
    ("school_project_structure_tree", "项目结构树关联"),
    ("software_defect", "原型需求"),
    ("attachment", "附件"),
    ("custom_product_tree", "原型结构树"),
    ("custom_product_node", "结构节点"),
    ("product_comment", "节点留言"),
)

AUDIT_ACTION_CHOICES = (
    ("create", "新建"),
    ("copy", "复制"),
    ("update", "信息调整"),
    ("delete", "删除"),
    ("transition", "流转阶段"),
    ("deactivate", "停用"),
    ("activate", "恢复启用"),
    ("move", "移动"),
    ("link", "建立业务关联"),
    ("unlink", "取消业务关联"),
    ("accept", "受理"),
    ("complete", "确认完成"),
)

_OBJECT_TYPE_LABELS = dict(AUDIT_OBJECT_TYPE_CHOICES)
_ACTION_LABELS = dict(AUDIT_ACTION_CHOICES)

_FIELD_LABELS = {
    "tree": "关联原型结构树",
    "defectNo": "原型需求编号",
    "attachmentNo": "附件编号",
    "title": "标题",
    "name": "名称",
    "description": "说明",
    "summary": "说明",
    "status": "状态",
    "stage": "阶段",
    "owner": "负责人",
    "priority": "优先级",
    "score": "评审分数",
    "targetDate": "目标日期",
    "defectType": "原型需求类型",
    "attachments": "附件",
    "links": "业务关联",
    "active": "是否启用",
    "productId": "结构节点 ID",
    "productSource": "结构来源",
    "customTreeId": "原型结构树",
    "customScopeNodeId": "结构节点",
    "customProductId": "结构节点",
    "productPath": "结构路径",
    "productDomain": "结构节点",
    "productCategoryA": "二级分类",
    "productCategoryB": "层级名称",
    "kingdeeCode": "历史内部编码",
    "product": "结构节点",
    "nodeId": "结构节点 ID",
    "nodeName": "结构节点",
    "scopeNode": "结构节点",
    "structurePath": "结构路径",
    "scopeActive": "节点启用状态",
    "levelLabel": "节点类型",
    "content": "留言内容",
    "author": "留言人",
    "acceptedBy": "受理人",
    "acceptedAt": "受理时间",
    "acceptors": "受理人",
    "contentType": "文件类型",
    "category": "附件分类",
}


def audit_object_type_label(value) -> str:
    return _OBJECT_TYPE_LABELS.get(str(value or ""), "其他业务对象")


def audit_action_label(value) -> str:
    return _ACTION_LABELS.get(str(value or ""), "其他操作")


def _clean_text(value) -> str:
    if value is None or isinstance(value, (dict, list, tuple, set)):
        return ""
    return str(value).strip()


def _reference_label(value) -> str:
    if isinstance(value, dict):
        return _clean_text(value.get("label") or value.get("name") or value.get("number"))
    return _clean_text(value)


def extract_object_label(object_type, before=None, after=None, summary="") -> str:
    before = before if isinstance(before, dict) else {}
    after = after if isinstance(after, dict) else {}
    snapshots = (after, before)
    object_type = str(object_type or "")
    candidates = ("title",) if object_type == "software_defect" else ("name", "title")
    for snapshot in snapshots:
        for key in candidates:
            label = _reference_label(snapshot.get(key))
            if label:
                return label[:255]
    return _clean_text(summary)[:255]


def _value_text(value) -> str:
    if value in (None, ""):
        return "未填写"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, dict):
        return _reference_label(value) or "内容已调整"
    if isinstance(value, list):
        return f"{len(value)} 项内容"
    return str(value)


def _quoted(value) -> str:
    return f"“{_value_text(value)}”"


def _target(log) -> str:
    object_type = audit_object_type_label(getattr(log, "object_type", ""))
    label = _clean_text(getattr(log, "object_label_snapshot", ""))
    return f"{object_type}「{label}」" if label else object_type


def _canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _collection_difference(before, after):
    remaining = {}
    for item in after if isinstance(after, list) else []:
        signature = _canonical(item)
        remaining.setdefault(signature, []).append(item)
    removed = []
    for item in before if isinstance(before, list) else []:
        signature = _canonical(item)
        matches = remaining.get(signature)
        if matches:
            matches.pop()
        else:
            removed.append(item)
    added = [item for matches in remaining.values() for item in matches]
    return added, removed


def _field_label(key, object_type="") -> str:
    if key == "stage" and object_type == "software_defect":
        return "原型需求阶段"
    if key == "priority" and object_type == "software_defect":
        return "原型需求优先级"
    return _FIELD_LABELS.get(key, "")


def _generic_update_text(target, before, after, object_type="") -> str:
    keys = list(dict.fromkeys([*before.keys(), *after.keys()]))
    if keys == ["status"] or (len(keys) == 1 and "status" in keys):
        return f"将{target}的状态从{_quoted(before.get('status'))}调整为{_quoted(after.get('status'))}"

    labels = list(dict.fromkeys(label for key in keys if (label := _field_label(key, object_type))))
    count = len(keys)
    if not labels:
        return f"修改了{target}的部分信息"
    if count == 1:
        return f"修改了{target}的{labels[0]}"
    if count == 2 and len(labels) >= 2:
        return f"修改了{target}的{labels[0]}、{labels[1]}两项信息"
    preview = "、".join(labels[:3])
    return f"修改了{target}的{preview}等 {count} 项信息"


def operation_text(log) -> str:
    target = _target(log)
    object_type = str(getattr(log, "object_type", "") or "")
    action = str(getattr(log, "action", "") or "")
    before = getattr(log, "before_values", None) or {}
    after = getattr(log, "after_values", None) or {}

    if int(getattr(log, "detail_version", 0) or 0) < 1:
        return f"记录了{target}的一次操作，旧日志未记录具体内容"

    if action == "create":
        return f"新建了{target}"
    if action == "delete":
        return f"删除了{target}"
    if action == "accept":
        before_acceptors = before.get("acceptors") if isinstance(before.get("acceptors"), list) else []
        after_acceptors = after.get("acceptors") if isinstance(after.get("acceptors"), list) else []
        added_acceptors, _ = _collection_difference(before_acceptors, after_acceptors)
        accepted_by = _reference_label(
            added_acceptors[-1] if added_acceptors else after.get("acceptedBy")
        )
        return f"受理了{target}，受理人为「{accepted_by}」" if accepted_by else f"受理了{target}"
    if action == "complete":
        return f"确认完成并删除了{target}"
    if action == "update":
        return _generic_update_text(target, before, after, object_type)
    if action == "transition":
        return f"将{target}流转至{_quoted(after.get('stage'))}"
    if action == "deactivate":
        return f"停用了{target}"
    if action in {"link", "unlink"}:
        added, removed = _collection_difference(before.get("links"), after.get("links"))
        affected = added if action == "link" else removed
        related = affected[0] if affected else None
        related_type = {
            "softwareDefect": "原型需求",
        }.get(related.get("type") if isinstance(related, dict) else "", "业务内容")
        name = _reference_label(related)
        if action == "link":
            return f"将{target}关联到{related_type}「{name}」" if name else f"为{target}建立了业务关联"
        return f"取消了{target}与{related_type}「{name}」的关联" if name else f"取消了{target}的业务关联"
    if action == "move":
        return f"移动了{target}"

    return f"记录了{target}的一次业务操作，具体内容请查看技术信息"


__all__ = [
    "AUDIT_ACTION_CHOICES",
    "AUDIT_OBJECT_TYPE_CHOICES",
    "audit_action_label",
    "audit_object_type_label",
    "extract_object_label",
    "operation_text",
]
