from __future__ import annotations

import json


AUDIT_OBJECT_TYPE_CHOICES = (
    ("external_person", "外部人员"),
    ("requirement", "硬件需求"),
    ("software_defect", "软件需求"),
    ("project", "项目"),
    ("project_weekly_report", "项目周报"),
    ("project_comment", "项目留言"),
    ("stage", "项目阶段"),
    ("stage_output", "阶段产出"),
    ("task", "任务"),
    ("template", "项目模板"),
    ("project_stage_tag", "项目节点标签"),
    ("version", "版本"),
    ("version_branch", "版本分支"),
    ("material_collection", "资料夹"),
    ("material_definition", "默认主干与资料夹"),
    ("development_material_folder", "资料目录"),
    ("development_material_file", "资料文件"),
    ("attachment", "附件"),
    ("custom_product_catalog", "产品目录"),
    ("custom_product_catalog_path", "产品目录路径"),
    ("custom_product_tree", "自定义产品树"),
    ("custom_product_node", "自定义产品节点"),
    ("product_comment", "产品留言"),
    ("product_company", "业务公司"),
    ("product_camp", "产品阵营"),
    ("product_series", "产品系列"),
    ("data_cleanup", "数据清理"),
    ("permission_configuration", "权限配置"),
    ("general_configuration", "通用"),
    ("version_attachment_retention", "滑动保留附件数"),
)

AUDIT_ACTION_CHOICES = (
    ("exclude_statistics", "删除统计记录"),
    ("create", "新建"),
    ("update", "信息调整"),
    ("delete", "删除"),
    ("review", "完成评审"),
    ("verify", "完成版本核验"),
    ("unverify", "撤销版本核验"),
    ("reset_verification", "重置版本核验"),
    ("transition", "流转阶段"),
    ("convert", "转为项目"),
    ("change_product", "更改产品归属"),
    ("advance", "推进阶段"),
    ("rollback", "回退阶段"),
    ("pause", "暂停"),
    ("resume", "恢复"),
    ("archive", "归档"),
    ("unarchive", "取消归档"),
    ("deactivate", "停用"),
    ("activate", "恢复启用"),
    ("rename", "重命名"),
    ("move", "移动"),
    ("replace_participants", "调整参与人"),
    ("link_requirement", "关联硬件需求"),
    ("unlink_requirement", "取消关联硬件需求"),
    ("link_software_defect", "关联软件需求"),
    ("unlink_software_defect", "取消关联软件需求"),
    ("add_stages", "添加项目阶段"),
    ("add_progress_log", "记录项目进度"),
    ("resolve_source", "确认来源版本"),
    ("replace", "调整权限配置"),
    ("link", "建立业务关联"),
    ("unlink", "取消业务关联"),
    ("restore", "恢复附件"),
    ("request_purge", "请求清理附件"),
    ("purge_batch", "异步批量清理"),
    ("accept", "受理"),
    ("acknowledge", "标记已知晓"),
    ("complete", "确认完成"),
)

_OBJECT_TYPE_LABELS = dict(AUDIT_OBJECT_TYPE_CHOICES)
_ACTION_LABELS = dict(AUDIT_ACTION_CHOICES)

_FIELD_LABELS = {
    "phone": "手机号",
    "technicalResources": "技术资源",
    "statisticsExcluded": "已移除统计",
    "verifications": "版本核验",
    "verificationRevision": "核验修订号",
    "requirementNo": "硬件需求编号",
    "defectNo": "软件需求编号",
    "projectNo": "项目编号",
    "taskNo": "任务编号",
    "taskGroupId": "任务分组",
    "taskGroups": "节点任务分组",
    "branchNo": "分支编号",
    "attachmentNo": "附件编号",
    "catalogNo": "目录编号",
    "logNo": "版本记录编号",
    "title": "标题",
    "name": "名称",
    "tag": "节点标签",
    "description": "说明",
    "summary": "说明",
    "status": "状态",
    "stage": "阶段",
    "rejectionReason": "驳回原因",
    "currentStage": "当前阶段",
    "owner": "负责人",
    "assignee": "执行人",
    "priority": "优先级",
    "score": "评审分数",
    "targetDate": "目标日期",
    "startDate": "开始日期",
    "dueDate": "截止日期",
    "plannedStartDate": "计划开始日期",
    "plannedDueDate": "计划完成日期",
    "actualStartDate": "实际开始日期",
    "actualEndDate": "实际完成日期",
    "progress": "进度",
    "risk": "风险等级",
    "participants": "参与人",
    "requirements": "关联硬件需求",
    "softwareDefects": "关联软件需求",
    "requirementType": "硬件需求类型",
    "source": "硬件需求类型",
    "defectType": "软件需求类型",
    "attachments": "附件",
    "projects": "关联项目",
    "stages": "项目阶段",
    "lifecyclePeriod": "生命周期周期",
    "outputs": "阶段产出",
    "links": "业务关联",
    "rules": "权限规则",
    "versionAttachmentRetention": "滑动保留附件数",
    "enabled": "是否启用",
    "active": "是否启用",
    "retainedVersionCount": "保留版本数",
    "softDeleteDays": "历史清理期限",
    "restoredAttachmentCount": "恢复附件数",
    "purgeStatus": "清理状态",
    "company": "业务公司",
    "productCamp": "产品阵营",
    "productArchiveId": "产品档案 ID",
    "productId": "产品 ID",
    "productSource": "产品来源",
    "customTreeId": "自定义产品树",
    "customScopeNodeId": "自定义归属节点",
    "customProductId": "自定义产品",
    "productPath": "产品路径",
    "productDomain": "产品域",
    "productCategoryA": "二级分类",
    "productCategoryB": "产品分类",
    "kingdeeCode": "金蝶编码",
    "product": "产品",
    "content": "留言内容",
    "author": "留言人",
    "acceptedBy": "受理人",
    "acceptedAt": "受理时间",
    "acceptors": "受理人",
    "acknowledgedAt": "知晓时间",
    "projectType": "项目类型",
    "template": "项目模板",
    "templateKey": "模板编号",
    "version": "版本号",
    "versionType": "版本类型",
    "branch": "版本分支",
    "branchType": "版本线类型",
    "parentBranch": "父级版本线",
    "baseVersion": "来源版本",
    "releaseDate": "发布日期",
    "contentType": "文件类型",
    "category": "附件分类",
    "result": "产出结果",
    "gateStatus": "评审状态",
    "gateNote": "评审说明",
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


def _catalog_path(value) -> str:
    if not isinstance(value, dict):
        return ""
    return " / ".join(filter(None, (
        _clean_text(value.get("company")),
        _clean_text(value.get("productCamp")),
        _clean_text(value.get("product")),
    )))


def extract_object_label(object_type, before=None, after=None, summary="") -> str:
    before = before if isinstance(before, dict) else {}
    after = after if isinstance(after, dict) else {}
    snapshots = (after, before)
    object_type = str(object_type or "")

    if object_type in {"permission_configuration", "general_configuration"}:
        return "权限配置" if object_type == "permission_configuration" else "通用"
    if object_type in {"requirement", "software_defect"}:
        candidates = ("title",)
    elif object_type in {"project_weekly_report", "project", "stage", "stage_output", "task", "version_branch", "material_collection", "development_material_folder", "development_material_file", "attachment", "custom_product_tree", "custom_product_node", "product_comment", "project_stage_tag"}:
        candidates = ("name",)
    elif object_type == "template":
        candidates = ("templateKey", "projectType")
    elif object_type == "version":
        candidates = ("version",)
    elif object_type == "custom_product_catalog":
        for snapshot in snapshots:
            label = _catalog_path(snapshot)
            if label:
                return label[:255]
        candidates = ()
    elif object_type == "custom_product_catalog_path":
        for snapshot in snapshots:
            paths = snapshot.get("paths")
            if isinstance(paths, list) and paths:
                label = _catalog_path(paths[0])
                if label:
                    return label[:255]
        candidates = ()
    else:
        candidates = ("name", "title", "version", "templateKey")

    for snapshot in snapshots:
        for key in candidates:
            label = _reference_label(snapshot.get(key))
            if label:
                if object_type == "template" and key == "projectType" and snapshot.get("revision") not in (None, ""):
                    label = f"{label}（修订 {snapshot['revision']}）"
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


def _names(values) -> list[str]:
    return [label for label in (_reference_label(value) for value in values) if label]


def _name_list(values, count_label="人") -> str:
    names = _names(values)
    if not names:
        return f"{len(values)} {count_label}"
    preview = "、".join(names[:3])
    return f"{preview}等 {len(values)} {count_label}" if len(values) > 3 else preview


def _first_reference_difference(before, after, key):
    added, removed = _collection_difference(before.get(key), after.get(key))
    return (added[0] if added else None), (removed[0] if removed else None), added, removed


def _catalog_rename_text(before, after, target) -> str:
    before_paths = before.get("paths") if isinstance(before.get("paths"), list) else []
    after_paths = after.get("paths") if isinstance(after.get("paths"), list) else []
    old_path = _catalog_path(before_paths[0]) if before_paths else ""
    new_path = _catalog_path(after_paths[0]) if after_paths else ""
    if old_path and new_path:
        return f"将产品目录路径「{old_path}」重命名为「{new_path}」"
    return f"重命名了{target}"


def _field_label(key, object_type="") -> str:
    if key == "stage" and object_type == "requirement":
        return "硬件需求阶段"
    if key == "stage" and object_type == "software_defect":
        return "软件需求阶段"
    if key == "priority" and object_type == "requirement":
        return "硬件需求优先级"
    if key == "priority" and object_type == "software_defect":
        return "软件需求优先级"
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
    if action == "acknowledge":
        return f"已知晓{target}的受理结果"
    if action == "complete":
        return f"确认完成并删除了{target}"
    if action == "update":
        return _generic_update_text(target, before, after, object_type)
    if action == "review":
        result = after.get("stage", after.get("status"))
        reason = after.get("rejectionReason")
        suffix = f"，原因：{reason}" if reason else ""
        return f"完成了{target}的评审，结果为{_quoted(result)}{suffix}"
    if action == "transition":
        return f"将{target}流转至{_quoted(after.get('stage'))}"
    if action == "convert":
        added_project, _, _, _ = _first_reference_difference(before, after, "projects")
        project_label = _reference_label(added_project)
        return f"将{target}转为项目「{project_label}」" if project_label else f"将{target}转为项目"
    if action in {"advance", "rollback"}:
        key = "currentStage" if "currentStage" in before or "currentStage" in after else "status"
        old_value = _reference_label(before.get(key)) or _value_text(before.get(key))
        new_value = _reference_label(after.get(key)) or _value_text(after.get(key))
        verb = "推进至" if action == "advance" else "回退至"
        return f"将{target}从阶段“{old_value}”{verb}“{new_value}”"
    if action == "pause":
        return f"暂停了{target}"
    if action == "resume":
        return f"恢复了{target}"
    if action == "archive":
        return f"归档了{target}"
    if action == "unarchive":
        return f"取消归档了{target}"
    if action == "deactivate":
        return f"停用了{target}"
    if action == "replace_participants":
        added, removed = _collection_difference(before.get("participants"), after.get("participants"))
        changes = []
        if added:
            changes.append(f"新增{_name_list(added)}")
        if removed:
            changes.append(f"移除{_name_list(removed)}")
        return f"调整了{target}的参与人：{'，'.join(changes)}" if changes else f"调整了{target}的参与人"
    if action in {"link_requirement", "unlink_requirement"}:
        added, removed = _collection_difference(before.get("requirements"), after.get("requirements"))
        affected = added if action == "link_requirement" else removed
        name = _reference_label(affected[0]) if affected else ""
        if action == "link_requirement":
            return f"为{target}关联了硬件需求「{name}」" if name else f"为{target}关联了硬件需求"
        return f"取消了{target}与硬件需求「{name}」的关联" if name else f"取消了{target}的硬件需求关联"
    if action in {"link_software_defect", "unlink_software_defect"}:
        added, removed = _collection_difference(before.get("softwareDefects"), after.get("softwareDefects"))
        affected = added if action == "link_software_defect" else removed
        name = _reference_label(affected[0]) if affected else ""
        if action == "link_software_defect":
            return f"为{target}关联了软件需求「{name}」" if name else f"为{target}关联了软件需求"
        return f"取消了{target}与软件需求「{name}」的关联" if name else f"取消了{target}的软件需求关联"
    if action in {"link", "unlink"}:
        added, removed = _collection_difference(before.get("links"), after.get("links"))
        affected = added if action == "link" else removed
        related = affected[0] if affected else None
        related_type = {
            "requirement": "硬件需求",
            "task": "任务",
            "stageOutput": "阶段产出",
        }.get(related.get("type") if isinstance(related, dict) else "", "业务内容")
        name = _reference_label(related)
        if action == "link":
            return f"将{target}关联到{related_type}「{name}」" if name else f"为{target}建立了业务关联"
        return f"取消了{target}与{related_type}「{name}」的关联" if name else f"取消了{target}的业务关联"
    if action == "add_stages":
        added, _ = _collection_difference(before.get("stages"), after.get("stages"))
        return f"为{target}添加了 {len(added)} 个阶段：{_name_list(added, '个')}" if added else f"为{target}添加了项目阶段"
    if action == "add_progress_log":
        progress = after.get("progressLog") if isinstance(after.get("progressLog"), dict) else {}
        title = _clean_text(progress.get("title"))
        return f"为{target}记录了项目进度「{title}」" if title else f"为{target}记录了项目进度"
    if action == "resolve_source":
        version = _reference_label(after.get("baseVersion"))
        return f"将{target}的来源版本确认为「{version}」" if version else f"确认了{target}的来源版本"
    if action == "replace":
        added, removed = _collection_difference(before.get("rules"), after.get("rules"))
        return f"调整了权限配置：新增 {len(added)} 条规则，移除 {len(removed)} 条规则"
    if action == "rename":
        return _catalog_rename_text(before, after, target)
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
