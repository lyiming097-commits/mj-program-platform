"""Server-authoritative, previewed template -> project synchronization."""
import hashlib
import json
from collections import Counter

from django.core import signing
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.utils import timezone

from .locking import lock_project
from .models import DevelopmentProject, ProjectStage, ProjectStageOutput, ProjectStageOutputLink
from ..attachments.models import Attachment, StageOutputAttachment, TaskAttachment
from ..tasks.models import ProjectTask, ProjectTaskGroup, TaskRequirement
from ..templates.models import ProjectTemplate, ProjectTemplateTask, ProjectTemplateOutput
from ..shared.audit import record_audit_change
from ..shared.audit_snapshots import output_snapshot, project_snapshot, stage_snapshot, task_snapshot
from ..shared.exceptions import DomainError
from ..shared.services import actor_id, public_no


SALT = "dev-management.project-template-sync.v5"


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, cls=DjangoJSONEncoder, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def rows(queryset):
    # No joins: nullable FK joins cannot be locked on PostgreSQL.
    return list(queryset.select_for_update().order_by("pk").values())


def snapshot(template, project):
    template_stages = rows(template.stages.all())
    template_tasks = rows(ProjectTemplateTask.objects.filter(template_stage__template=template))
    template_outputs = rows(ProjectTemplateOutput.objects.filter(template_stage__template=template))
    source = {
        "template": list(ProjectTemplate.objects.filter(pk=template.pk).values())[0],
        "stages": template_stages, "tasks": template_tasks, "outputs": template_outputs,
    }
    stages = rows(project.stages.all())
    tasks = rows(project.tasks.all())
    outputs = rows(ProjectStageOutput.objects.filter(project_stage__project=project))
    task_attachments = rows(TaskAttachment.objects.filter(task__project=project))
    output_attachments = rows(StageOutputAttachment.objects.filter(stage_output__project_stage__project=project))
    target = {
        "project": list(DevelopmentProject.objects.filter(pk=project.pk).values())[0],
        "stages": stages, "tasks": tasks, "outputs": outputs,
        "taskGroups": rows(ProjectTaskGroup.objects.filter(project_stage__project=project)),
        "taskRequirements": rows(TaskRequirement.objects.filter(task__project=project)),
        "taskAttachments": task_attachments, "outputAttachments": output_attachments,
        "outputLinks": rows(ProjectStageOutputLink.objects.filter(stage_output__project_stage__project=project)),
        "attachments": rows(Attachment.objects.filter(pk__in={a["attachment_id"] for a in task_attachments + output_attachments})),
        "requirements": rows(project.requirement_links.all()),
        "softwareDefects": rows(project.software_defect_links.all()),
        "products": rows(project.product_links.all()),
        "participants": rows(project.participants.all()),
        "transitions": rows(project.stage_transitions.all()),
        "logs": rows(project.progress_logs.all()),
    }
    return source, target


def match_items(source, target, source_key, target_key):
    """Reserve ambiguous candidates: none may become a removal or a new copy."""
    matches, used, blocked_source, blocked_target, ambiguities = {}, set(), set(), set(), []
    source_names, target_names = Counter(s["name"] for s in source), Counter(t["name"] for t in target)
    source_keys = Counter(s[source_key] for s in source if s[source_key])
    # Resolve every stable key before considering names, so a new item cannot
    # steal a renamed item's existing record by its old name.
    for item in source:
        candidates = [t for t in target if item[source_key] and t[target_key] == item[source_key]]
        if len(candidates) > 1 or source_keys[item[source_key]] > 1:
            blocked_source.add(item["id"])
            blocked_target.update(t["id"] for t in candidates)
            ambiguities.append((item, candidates, "对应关系不唯一"))
        elif candidates:
            matches[item["id"]] = candidates[0]
            used.add(candidates[0]["id"])
    for item in source:
        if item["id"] in matches or item["id"] in blocked_source:
            continue
        candidates = [t for t in target if t["id"] not in used and t["name"] == item["name"]]
        if any(t["id"] in blocked_target for t in candidates):
            blocked_source.add(item["id"])
            blocked_target.update(t["id"] for t in candidates)
            ambiguities.append((item, candidates, "候选已涉及其他匹配歧义"))
        elif candidates and (source_names[item["name"]] != 1 or target_names[item["name"]] != 1):
            blocked_source.add(item["id"])
            blocked_target.update(t["id"] for t in candidates)
            ambiguities.append((item, candidates, "同名匹配不唯一"))
        elif candidates:
            matches[item["id"]] = candidates[0]
            used.add(candidates[0]["id"])
    # A stable-key ambiguity can also have old-name candidates. Reserve the
    # entire connected candidate set rather than deleting an unmatched alias.
    changed = True
    while changed:
        previous = (len(blocked_source), len(blocked_target))
        names = {s["name"] for s in source if s["id"] in blocked_source}
        blocked_target.update(t["id"] for t in target if t["id"] not in used and t["name"] in names)
        target_names_blocked = {t["name"] for t in target if t["id"] in blocked_target}
        for item in source:
            if item["id"] not in matches and item["id"] not in blocked_source and item["name"] in target_names_blocked:
                blocked_source.add(item["id"])
                ambiguities.append((item, [t for t in target if t["id"] in blocked_target and t["name"] == item["name"]], "候选已涉及其他匹配歧义"))
        changed = previous != (len(blocked_source), len(blocked_target))
    return matches, [t for t in target if t["id"] not in used | blocked_target], blocked_source, ambiguities


def has_task_data(task, target):
    # Assignment and planned dates do not prove execution, whether inherited
    # automatically or entered manually. Other user content remains protected.
    return (any(task.get(key) for key in (
        "description", "detail_content", "progress_text", "completed_at", "completed_by_user_id", "extension",
    )) or task["status"] != "未开始" or task["risk_level"] != "正常"
        or any(link["task_id"] == task["id"] for key in ("taskRequirements", "taskAttachments") for link in target[key]))


def has_output_data(output, target):
    return (any(output.get(key) for key in ("result_text", "submitted_at", "submitted_by_user_id"))
            or any(link["stage_output_id"] == output["id"] for key in ("outputLinks", "outputAttachments") for link in target[key]))


def stage_removal_reasons(stage, target):
    reasons = []
    for key, label in (("status", "节点状态"), ("gate_status", "节点门状态")):
        if stage[key] != "未开始":
            reasons.append(f"{label}为“{stage[key]}”")
    # Stage owners and all planned dates are deliberately excluded as well.
    for key, label in (("gate_note", "节点门说明"),
                       ("actual_start_date", "实际开始日期"), ("actual_end_date", "实际结束日期")):
        if stage.get(key):
            reasons.append(f"已有{label}")
    for item in target["tasks"]:
        if item["project_stage_id"] == stage["id"] and has_task_data(item, target):
            reasons.append(f"任务“{item['name']}”包含执行数据或业务关联")
    for item in target["outputs"]:
        if item["project_stage_id"] == stage["id"] and has_output_data(item, target):
            reasons.append(f"成果“{item['name']}”已有内容、提交记录、链接或附件")
    if any(e["from_stage_id"] == stage["id"] or e["to_stage_id"] == stage["id"] for e in target["transitions"]):
        reasons.append("已有节点流转记录")
    if any(e["project_stage_id"] == stage["id"] for e in target["logs"]):
        reasons.append("已有项目进展记录")
    return reasons


def has_stage_data(stage, target):
    return bool(stage_removal_reasons(stage, target))


STAGE_FIELDS = ("stage_key", "name", "lifecycle_period", "estimated_days", "sequence_no")
TASK_FIELDS = ("template_key", "name", "sort_order", "is_fixed")
OUTPUT_FIELDS = ("output_key", "name", "sort_order", "is_required")


def stage_structure(template_stages, stages, matches, removed, blocked, target, skip):
    """Merge individual safe edits into the existing order, without crossing anchors."""
    current_id = target["project"]["current_stage_id"]
    stages_by_id = {s["id"]: s for s in stages}
    existing_positions = {s["id"]: i for i, s in enumerate(stages)}
    source_positions = {s["id"]: i for i, s in enumerate(template_stages)}
    matched_ids = {s["id"] for s in matches.values()}
    ambiguous_ids = {s["id"] for s in stages} - matched_ids - {s["id"] for s in removed}
    boundaries = ambiguous_ids | {s["id"] for s in stages if s["status"] == "已完成"} | {current_id}
    source_by_target = {stage["id"]: item_id for item_id, stage in matches.items()}

    def boundary_name(stage_id):
        stage = stages_by_id[stage_id]
        label = "已完成节点" if stage["status"] == "已完成" else "当前节点" if stage_id == current_id else "匹配不明确节点"
        return f"{label}“{stage['name']}”"

    # Ambiguous candidates also delimit source order, but never become matches.
    boundary_ranks = {stage_id: [source_positions[item_id]] for stage_id, item_id in source_by_target.items()
                      if stage_id in boundaries}
    for item in template_stages:
        if item["id"] in blocked:
            for stage in stages:
                if stage["id"] in ambiguous_ids and (stage["stage_key"] == item["stage_key"] or stage["name"] == item["name"]):
                    boundary_ranks.setdefault(stage["id"], []).append(source_positions[item["id"]])

    structural_conflicts = bool(blocked)
    safe_removals = []
    for stage in removed:
        if stage["status"] == "已完成":
            continue
        if stage["id"] == current_id:
            structural_conflicts = True
            skip("stage", stage, stage["name"], "remove", "当前节点不能删除或替换，保留该节点及其子项。")
        elif reasons := stage_removal_reasons(stage, target):
            structural_conflicts = True
            skip("stage", stage, stage["name"], "remove", "；".join(reasons) + "。保留该节点及其子项；排序号可随安全增删顺延。")
        else:
            safe_removals.append(stage)
    deleted_ids = {s["id"] for s in safe_removals}
    baseline = [s for s in stages if s["id"] not in deleted_ids]
    merged = [("existing", s["id"]) for s in baseline]

    movable = set()
    for item in template_stages:
        stage = matches.get(item["id"])
        if not stage or stage["status"] == "已完成":
            continue
        rank, position = source_positions[item["id"]], existing_positions[stage["id"]]
        crossed = [boundary_id for boundary_id, ranks in boundary_ranks.items() if boundary_id != stage["id"]
                   and any((position < existing_positions[boundary_id]) != (rank < other) for other in ranks)]
        if crossed:
            structural_conflicts = True
            skip("stage", {**stage, "name": item["name"]}, item["name"], "reorder",
                 f"模板顺序跨越{'、'.join(boundary_name(identity) for identity in crossed)}，仅跳过该节点的移动。", fields=["sequence_no"])
        elif stage["id"] not in boundaries:
            movable.add(stage["id"])

    # Refill only movable slots in each segment. Retained entries and boundary
    # entries keep their relative order; a bad move does not freeze other slots.
    segment = []

    def reorder_segment():
        ordered = sorted((merged[i] for i in segment), key=lambda token: source_positions[source_by_target[token[1]]])
        for position, token in zip(segment, ordered):
            merged[position] = token
        segment.clear()

    for index, token in enumerate(merged):
        if token[1] in boundaries:
            reorder_segment()
        elif token[1] in movable:
            segment.append(index)
    reorder_segment()

    def fits_completed_boundaries(tokens):
        # Completed records, including sequence numbers, must never be written.
        previous = 0
        pending = 0
        for kind, identity in tokens:
            stage = stages_by_id[identity] if kind == "existing" else None
            if stage and stage["status"] == "已完成":
                if previous + pending >= stage["sequence_no"]:
                    return False
                previous, pending = stage["sequence_no"], 0
            else:
                pending += 1
        return previous + pending <= 32767

    for item in template_stages:
        if item["id"] in matches or item["id"] in blocked:
            continue
        rank = source_positions[item["id"]]
        predecessors = [s for s in template_stages[:rank] if s["id"] in matches]
        successors = [s for s in template_stages[rank + 1:] if s["id"] in matches]
        predecessor = ("existing", matches[predecessors[-1]["id"]]["id"]) if predecessors else None
        successor = ("existing", matches[successors[0]["id"]]["id"]) if successors else None
        left = merged.index(predecessor) if predecessor else -1
        right = merged.index(successor) if successor else len(merged)
        current = merged.index(("existing", current_id)) if current_id in existing_positions else None
        # An explicitly trailing addition can append after retained boundaries;
        # it must not claim a position before one of them in template order.
        crossed = [token[1] for token in merged[left + 1:right] if token[0] == "existing" and token[1] in boundaries
                   and (successor is not None or any(other > rank for other in boundary_ranks.get(token[1], [])))]
        reason = ""
        if current is not None and (not predecessor or left < current):
            reason = "新增位置在当前节点之前，或缺少明确前置节点证明其位于当前节点之后。"
        elif left >= right:
            reason = "最近明确匹配的前后节点位置矛盾，无法安全确定新增位置。"
        elif crossed:
            reason = f"新增位置跨越{'、'.join(boundary_name(identity) for identity in crossed)}。"
        elif successor and successor[1] in boundaries:
            # Inserting immediately before a completed/ambiguous boundary is
            # well-defined only with a predecessor on the same side of it.
            if not predecessor:
                reason = "缺少同侧明确匹配的前置节点，无法确定保护边界前的新增位置。"
        candidate = [*merged[:right], ("new", item["id"]), *merged[right:]]
        if not reason and not fits_completed_boundaries(candidate):
            reason = "新增后无法保持已完成节点的排序号或超出安全排序范围。"
        if reason:
            structural_conflicts = True
            skip("stage", item, item["name"], "add", reason + "跳过该新增节点及其子项。")
        else:
            merged = candidate

    structure_changed = merged != [("existing", s["id"]) for s in stages]
    sequence, previous = {}, 0
    for kind, identity in merged:
        stage = stages_by_id[identity] if kind == "existing" else None
        previous = stage["sequence_no"] if stage and (stage["status"] == "已完成" or not structure_changed) else previous + 1
        sequence[(kind, identity)] = previous
    return safe_removals, sequence, structure_changed, structural_conflicts


def build_plan(source, target):
    conflicts, skipped, changes, operations = [], [], [], []
    stages = sorted(target["stages"], key=lambda s: (s["sequence_no"], s["id"]))
    unfinished = [s for s in stages if s["status"] != "已完成"]
    completed = [s for s in stages if s["status"] == "已完成"]
    for stage in completed:
        changes.append({"kind": "stage", "action": "skip", "name": stage["name"], "stageName": stage["name"], "fields": []})
    if stages and not unfinished:
        return {"changes": changes, "conflicts": [], "skippedChanges": [], "operations": [], "removeStages": [],
                "preserveStageStructure": False, "canSync": False, "noChanges": True, "outcome": "no_changes"}

    def skip(kind, item, stage_name, action, reason, *, candidates=(), fields=()):
        name = item.get("name", stage_name)
        path = stage_name if kind == "stage" else f"{stage_name} / {name}"
        skipped.append({"kind": kind, "objectId": item.get("id"), "name": name,
                        "stageName": stage_name, "path": path, "action": action,
                        "fields": list(fields), "reason": reason,
                        "candidateIds": [candidate["id"] for candidate in candidates]})
        conflicts.append(f"{path}：{reason}")

    def operation(kind, item, current, values, stage_name):
        template_field = {"stage": "template_stage_id", "task": "template_task_id", "output": "template_output_id"}[kind]
        values = {**values, template_field: item["id"]}
        fields = [key for key, value in values.items() if not current or current[key] != value]
        # Foreign keys used only for correspondence are not visible edits.
        display_fields = [key for key in fields if key != template_field]
        if display_fields or not current:
            changes.append({"kind": kind, "action": "update" if current else "add", "name": item["name"],
                            "stageName": stage_name, "fields": display_fields})
        return {"template": item, "existing": current, "values": values, "write": bool(fields)}

    def removal(kind, item, stage_name):
        changes.append({"kind": kind, "action": "remove", "name": item["name"], "stageName": stage_name, "fields": []})

    def children(template_stage, stage, kind):
        task = kind == "task"
        table = "tasks" if task else "outputs"
        source_key, target_key = ("task_key", "template_key") if task else ("output_key", "output_key")
        fields = TASK_FIELDS if task else OUTPUT_FIELDS
        label = "任务" if task else "成果"
        items = sorted([t for t in source[table] if t["template_stage_id"] == template_stage["id"]], key=lambda t: (t["sort_order"], t["id"]))
        existing = sorted([t for t in target[table] if stage and t["project_stage_id"] == stage["id"] and (not task or t["deleted_at"] is None)],
                          key=lambda t: (t["sort_order"], t["id"]))
        mapped, removals, blocked, ambiguities = match_items(items, existing, source_key, target_key)
        for item, candidates, reason in ambiguities:
            skip(kind, item, template_stage["name"], "match", f"{reason}，保留相关候选，不同步该{label}。", candidates=candidates)
        safe_removals = []
        conflicted = bool(blocked)
        for item in removals:
            if (has_task_data if task else has_output_data)(item, target):
                conflicted = True
                skip(kind, item, template_stage["name"], "remove", "包含执行数据或业务关联，保留该项。")
            else:
                safe_removals.append(item)
                removal(kind, item, template_stage["name"])
        if conflicted:
            skip(kind, {"name": f"{label}列表"}, template_stage["name"], "reorder", "排序未完全同步：保留现有条目的相对顺序，安全新增项按模板顺序追加。")
        next_order = max((t["sort_order"] for t in existing), default=-1) + 1
        result = []
        for index, item in enumerate(items):
            if item["id"] in blocked:
                continue
            current = mapped.get(item["id"])
            order = (current["sort_order"] if current else next_order) if conflicted else index
            if conflicted and not current:
                next_order += 1
            values = {key: item[source_key] if key == target_key else order if key == "sort_order" else item[key] for key in fields}
            result.append(operation(kind, item, current, values, template_stage["name"]))
        return result, safe_removals

    template_stages = sorted([s for s in source["stages"] if s["is_active"]], key=lambda s: (s["sequence_no"], s["id"]))
    matches, removed, blocked, ambiguities = match_items(template_stages, stages, "stage_key", "stage_key")
    for item, candidates, reason in ambiguities:
        skip("stage", item, item["name"], "match", f"{reason}，保留相关节点及全部子项。", candidates=candidates)
    removed, sequence, structure_changed, structural_conflicts = stage_structure(
        template_stages, stages, matches, removed, blocked, target, skip,
    )
    for template_stage in template_stages:
        stage = matches.get(template_stage["id"])
        if template_stage["id"] in blocked or (stage and stage["status"] == "已完成"):
            continue
        token = ("existing", stage["id"]) if stage else ("new", template_stage["id"])
        if token not in sequence:
            continue
        values = {key: template_stage[key] for key in STAGE_FIELDS}
        values["sequence_no"] = sequence[token]
        op = operation("stage", template_stage, stage, values, template_stage["name"])
        tasks, removed_tasks = children(template_stage, stage, "task")
        outputs, removed_outputs = children(template_stage, stage, "output")
        operations.append({**op, "tasks": tasks, "outputs": outputs, "removeTasks": removed_tasks, "removeOutputs": removed_outputs})
    # Retained deletion/ambiguity conflicts may shift only their sequence. Never
    # feed them through correspondence or content/child synchronization.
    operated_ids = {op["existing"]["id"] for op in operations if op["existing"]}
    for stage in stages:
        order = sequence.get(("existing", stage["id"]))
        if stage["id"] not in operated_ids and order is not None and order != stage["sequence_no"]:
            changes.append({"kind": "stage", "action": "update", "name": stage["name"], "stageName": stage["name"], "fields": ["sequence_no"]})
            operations.append({"existing": stage, "values": {"sequence_no": order}, "write": True,
                               "tasks": [], "outputs": [], "removeTasks": [], "removeOutputs": []})
    for stage in removed:
        removal("stage", stage, stage["name"])
        for key, kind in (("tasks", "task"), ("outputs", "output")):
            for item in target[key]:
                if item["project_stage_id"] == stage["id"] and (kind != "task" or item["deleted_at"] is None):
                    removal(kind, item, stage["name"])
    provenance_changed = target["project"]["template_id"] != source["template"]["id"] or target["project"]["template_revision"] != source["template"]["revision"]
    actionable = bool(removed or any(op["write"] or op["removeTasks"] or op["removeOutputs"] or
                                    any(child["write"] for key in ("tasks", "outputs") for child in op[key]) for op in operations))
    actionable = actionable or bool(provenance_changed and not skipped)
    return {"changes": changes, "conflicts": list(dict.fromkeys(conflicts)), "skippedChanges": skipped,
            "operations": operations, "removeStages": removed, "preserveStageStructure": structural_conflicts and not structure_changed,
            "canSync": actionable, "noChanges": not actionable and not skipped,
            "outcome": "partial" if actionable and skipped else "complete" if actionable else "no_changes"}


class ProjectTemplateSyncService:
    @classmethod
    @transaction.atomic
    def run(cls, *, project_id, template_id, request, preview_token=None, template_version=None):
        # Source first; template edits may clear project child foreign keys.
        template = ProjectTemplate.objects.select_for_update().filter(pk=template_id, is_active=True).first()
        if template is None:
            if preview_token is not None or template_version:
                raise DomainError("来源模板已删除或停用，请重新选择模板", code="TEMPLATE_SYNC_SOURCE_CHANGED", status_code=409)
            raise DomainError("项目模板不存在或已停用", code="TEMPLATE_NOT_FOUND", status_code=404)
        project = lock_project(project_id)
        from ..access.permission_service import request_can_manage_project
        from ..shared.authentication import raw_request
        if not request_can_manage_project(raw_request(request), project):
            raise DomainError("没有目标项目管理权限", code="TEMPLATE_SYNC_FORBIDDEN", status_code=403)
        if project.project_type != template.project_type:
            raise DomainError("只能同步到同类型项目", code="TEMPLATE_SYNC_TYPE_MISMATCH", status_code=400)
        source, target = snapshot(template, project)
        version, target_version = fingerprint(source), fingerprint(target)
        if template_version and template_version != version:
            raise DomainError("来源模板已变化，请刷新全部预览后重试", code="TEMPLATE_SYNC_SOURCE_CHANGED", status_code=409)
        payload = {"templateId": template.pk, "projectId": project.pk, "source": version, "target": target_version, "user": actor_id(request)}
        plan = build_plan(source, target)
        if preview_token is not None:
            try:
                expected = signing.loads(preview_token, salt=SALT, max_age=3600)
            except signing.BadSignature:
                raise DomainError("同步预览已失效，请刷新预览", code="TEMPLATE_SYNC_STALE", status_code=409)
            if expected.get("source") != version:
                raise DomainError("来源模板已变化，请刷新全部预览后重试", code="TEMPLATE_SYNC_SOURCE_CHANGED", status_code=409)
            if expected != payload:
                raise DomainError("项目节点、任务、成果或关联已变化，请刷新预览", code="TEMPLATE_SYNC_STALE", status_code=409)
            if plan["canSync"]:
                cls.apply(project, template, plan, request)
        counts = dict(Counter(c["action"] for c in plan["changes"]))
        counts.update(completedSkip=counts.get("skip", 0), conflictSkip=len(plan["skippedChanges"]))
        result = {"projectId": project.pk, "projectName": project.name, "templateId": template.pk,
                  "templateVersion": version, "previewToken": signing.dumps(payload, salt=SALT, compress=True),
                  "changes": plan["changes"], "conflicts": plan["conflicts"], "skippedChanges": plan["skippedChanges"],
                  "preserveStageStructure": plan["preserveStageStructure"], "canSync": plan["canSync"],
                  "outcome": plan["outcome"], "noChanges": plan["noChanges"], "counts": counts}
        if preview_token is not None:
            from .serializers import ProjectDetailSerializer
            result["project"] = ProjectDetailSerializer(project, context={"request": request}).data
        return result

    @staticmethod
    def apply(project, template, plan, request):
        before = project_snapshot(project)

        def audited_save(obj, values, snapshotter, kind, *, previous=None):
            previous = previous if previous is not None else snapshotter(obj) if obj.pk else None
            for key, value in values.items():
                setattr(obj, key, value)
            obj.save()
            record_audit_change(request, object_type=kind, object_id=obj.pk, action="update" if previous else "create",
                                summary=f"模板同步：{obj.name}", before=previous, after=snapshotter(obj))

        # Vacate sequence numbers before applying permutations (immediate unique constraint).
        moving_ids = [op["existing"]["id"] for op in plan["operations"] if op["existing"] and
                      "sequence_no" in op["values"] and op["values"]["sequence_no"] != op["existing"]["sequence_no"]]
        stage_before = {op["existing"]["id"]: stage_snapshot(ProjectStage.objects.get(pk=op["existing"]["id"]))
                        for op in plan["operations"] if op["existing"] and op["write"]}
        for stage in plan["removeStages"]:
            obj = ProjectStage.objects.get(pk=stage["id"])
            previous = stage_snapshot(obj)
            for model_rows, kind, snapshotter in (
                (obj.tasks.filter(deleted_at__isnull=True), "task", task_snapshot),
                (obj.outputs.all(), "stage_output", output_snapshot),
            ):
                for child in model_rows:
                    record_audit_change(request, object_type=kind, object_id=child.pk, action="delete",
                                        summary=f"模板同步：{child.name}", before=snapshotter(child))
            obj.delete()
            record_audit_change(request, object_type="stage", object_id=stage["id"], action="delete", summary=f"模板同步：{stage['name']}", before=previous)
        occupied = set(project.stages.values_list("sequence_no", flat=True))
        occupied.update(op["values"]["sequence_no"] for op in plan["operations"] if "sequence_no" in op["values"])
        temporary = [number for number in range(1, 32768) if number not in occupied][:len(moving_ids)]
        if len(temporary) < len(moving_ids):
            raise DomainError("节点数量超出安全排序范围", code="TEMPLATE_SYNC_CONFLICT", status_code=409)
        for stage_id, number in zip(moving_ids, temporary):
            ProjectStage.objects.filter(pk=stage_id).update(sequence_no=number)
        for op in plan["operations"]:
            stage = ProjectStage.objects.get(pk=op["existing"]["id"]) if op["existing"] else ProjectStage(project=project)
            if op["write"]:
                audited_save(stage, op["values"], stage_snapshot, "stage", previous=stage_before.get(stage.pk))
            for item in op["removeTasks"]:
                task = ProjectTask.objects.get(pk=item["id"])
                previous = task_snapshot(task)
                task.deleted_at, task.updated_by_user_id = timezone.now(), actor_id(request)
                task.save(update_fields=["deleted_at", "updated_by_user_id", "updated_at"])
                record_audit_change(request, object_type="task", object_id=task.pk, action="delete", summary=f"模板同步：{task.name}", before=previous)
            for item in op["removeOutputs"]:
                output = ProjectStageOutput.objects.get(pk=item["id"])
                previous = output_snapshot(output)
                output.delete()
                record_audit_change(request, object_type="stage_output", object_id=item["id"], action="delete", summary=f"模板同步：{item['name']}", before=previous)
            for item in op["tasks"]:
                if not item["write"]:
                    continue
                task = ProjectTask.objects.get(pk=item["existing"]["id"]) if item["existing"] else ProjectTask(
                    project=project, project_stage=stage, task_no=public_no("T"),
                    description=item["template"]["description"], created_by_user_id=actor_id(request),
                )
                task.updated_by_user_id = actor_id(request)
                audited_save(task, item["values"], task_snapshot, "task")
            for item in op["outputs"]:
                if not item["write"]:
                    continue
                output = ProjectStageOutput.objects.get(pk=item["existing"]["id"]) if item["existing"] else ProjectStageOutput(project_stage=stage)
                audited_save(output, item["values"], output_snapshot, "stage_output")
        if plan["outcome"] == "complete":
            project.template, project.template_revision = template, template.revision
        count = project.stages.count()
        project.progress = round(project.stages.filter(status="已完成").count() * 100 / count, 2) if count else 0
        project.updated_by_user_id = actor_id(request)
        project_fields = ["progress", "updated_by_user_id", "updated_at"]
        if plan["outcome"] == "complete":
            project_fields += ["template", "template_revision"]
        project.save(update_fields=project_fields)
        project.refresh_from_db()
        record_audit_change(request, object_type="project", object_id=project.pk, action="update",
                            summary=f"从模板{'部分' if plan['outcome'] == 'partial' else ''}同步节点、任务和成果：{project.name}", before=before,
                            after={**project_snapshot(project), "templateSync": {"outcome": plan["outcome"],
                                   "changes": [c for c in plan["changes"] if c["action"] != "skip"],
                                   "skippedChanges": plan["skippedChanges"]}})
