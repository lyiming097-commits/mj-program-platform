"""Explicit deliverable identity, immutable contents and transactional publication."""
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from . import access, presales_tasks as tasks
from .models import (PresalesDeliverable, PresalesDeliverableVersion, PresalesDeliverableFile,
                     PrivateAttachment, ServiceProject, ProjectNode)
from .presales_deliverable_models import CATEGORIES
from .consolidation_projection import projected_snapshot
from .services import create_audit_fields, record_project_event


def file_json(file):
    return {"id": file.pk, "name": file.original_name, "size": file.size, "targetType":file.target_type,"targetId":file.target_id,
            "uploadedAt": file.created_at.isoformat(),
            "downloadUrl": f"/api/after-sales-2/attachments/{file.pk}/download"}


def version_json(row):
    return {"id": row.pk, "number": row.number, "name": row.name_snapshot, "state": row.state,
        "sourceTaskId": row.source_task_id, "sourceNodeId": row.source_node_id, "roundId": row.round_id,
        "sourceRevision": row.source_revision, "submittedBy": row.created_by, "submittedName": row.submitter_name,
        "createdAt": row.created_at.isoformat(), "effectiveAt": tasks.scalar(row.effective_at), "evidence": row.evidence,
        "attachments": [file_json(f.attachment) for f in row.files.all()]}


def visible_versions(request, project):
    qs = PresalesDeliverableVersion.objects.filter(item__project=project).select_related("source_task")
    from django.db.models import Q
    # Pending task uploads remain within the task's authorized context.
    if not request.GET.get("sourceTaskId"):
        qs = qs.filter(Q(state="effective") | Q(state="classified", source_task__isnull=True))
    else:
        raw = request.GET["sourceTaskId"]
        if not raw.isascii() or not raw.isdigit() or not 0 < int(raw) <= 9223372036854775807:
            tasks.fail("任务编号无效")
        task = tasks.get_task(request, int(raw))
        if task.project_id != project.pk:
            tasks.fail("任务不属于项目")
        qs = qs.filter(Q(state="effective") | Q(state="classified", source_task__isnull=True) | Q(source_task=task))
    return qs.prefetch_related("files__attachment")


def effective_items(project, node_id=None):
    result = []
    for item in PresalesDeliverable.objects.filter(project=project).order_by("category", "id"):
        versions = item.versions.filter(state="effective").prefetch_related("files__attachment")
        if node_id is not None:
            versions = versions.filter(source_node_id=node_id)
        latest = versions.first()
        if latest:
            result.append({"id": item.pk, "name": latest.name_snapshot, "category": item.category,
                           "revision": item.revision, "latest": version_json(latest)})
    return result


def unclassified(project, task_id=None):
    nodes = list(project.nodes.values_list("id", flat=True))
    task_ids = list(project.presales_tasks.values_list("id", flat=True))
    reason_ids = {int(value) for node in project.nodes.all() for row in (node.business_data or {}).get("schemeRounds", []) if isinstance(row, dict) for value in row.get("reasonAttachmentIds", []) if str(value).isdigit()}
    from django.db.models import Q
    from .models import PresalesTaskReview
    proven = set()
    for review in PresalesTaskReview.objects.filter(task__project=project, result="approved"):
        proven.update(projected_snapshot("presales_task_reviews", review.pk, review.snapshot).get("archiveIds", []))
    for task in project.presales_tasks.filter(status="completed", review_status="not_required"):
        proven.update(projected_snapshot("presales_tasks", task.pk, task.completion_snapshot).get("archiveIds", []))
    task_files = Q(target_type="presales_task", target_id__in=task_ids, pk__in=proven)
    if task_id:
        task_files |= Q(target_type="presales_task", target_id=task_id)
    return PrivateAttachment.objects.filter(
        Q(target_type="project_node", target_id__in=nodes) |
        task_files |
        Q(target_type="presales_project", target_id=project.pk)
    ).exclude(pk__in=reason_ids).exclude(deliverable_files__isnull=False).exclude(category__in=["scheme_reason", "review_feedback"])


@tasks.endpoint(["GET", "POST"])
def collection(request, project_id):
    project = tasks.project(request, project_id, write=request.method != "GET")
    if request.method == "GET":
        versions = visible_versions(request, project)
        by_item = {}
        for row in versions.order_by("item_id", "-number"):
            item = row.item
            entry = by_item.setdefault(item.pk, {"id": item.pk, "name": row.name_snapshot, "category": item.category,
                "revision": item.revision, "latest": None, "versions": []})
            value = version_json(row)
            entry["versions"].append(value)
            if row.state == "effective" and entry["latest"] is None:
                entry["latest"] = value
        return JsonResponse({"ok": True, "supported": True, "categories": list(CATEGORIES),
            "items": list(by_item.values()), "unclassified": [file_json(f) for f in unclassified(project, request.GET.get("sourceTaskId"))],
            "abilities": {"canClassifyHistory": access.manages_service(request)}})
    payload = tasks.body(request)
    allowed = {"itemId", "name", "category", "expectedRevision", "sourceTaskId", "sourceNodeId", "roundId", "attachmentIds", "requestKey", "classifyHistory", "sourceProject"}
    if set(payload) - allowed:
        tasks.fail("不支持的成果字段")
    from .presales_accounting import request_key
    key = request_key(payload.get("requestKey"))
    with transaction.atomic():
        project = ServiceProject.objects.select_for_update().get(pk=project.pk)
        prior = PresalesDeliverableVersion.objects.filter(created_by=request.auth_user_id, request_key=key).first()
        if prior:
            if prior.item.project_id != project.pk or prior.request_payload != payload:
                tasks.fail("幂等键已用于不同成果", "IDEMPOTENCY_CONFLICT", 409)
            return JsonResponse({"ok": True, "version": version_json(prior), "replayed": True})
        if project.deleted_at or (project.status in {"completed", "cancelled"} and payload.get("classifyHistory") is not True):
            tasks.fail("项目已结束，成果只读", "PROJECT_ENDED", 409)
        source_task = source_node = None
        history = payload.get("classifyHistory", False)
        if type(history) is not bool:
            tasks.fail("历史归类标记无效")
        task_id, node_id = payload.get("sourceTaskId"), payload.get("sourceNodeId")
        if "sourceProject" in payload and type(payload["sourceProject"]) is not bool:
            tasks.fail("项目来源标记无效")
        if sum((bool(task_id), bool(node_id), payload.get("sourceProject") is True)) != 1:
            tasks.fail("每个成果版本必须且只能选择一个来源")
        for raw in (task_id, node_id, payload.get("itemId")):
            if raw is not None and (type(raw) is not int or not 0 < raw <= 9223372036854775807):
                tasks.fail("成果关联编号无效")
        if task_id:
            source_task = tasks.locked_task(request, task_id)
            if source_task.project_id != project.pk:
                tasks.fail("任务不属于该项目")
            source_node = source_task.node
            if not history:
                tasks.policy.require(request, source_task, "canSaveDraft")
            source_revision = str(source_task.revision)
        elif node_id:
            source_node = ProjectNode.objects.select_for_update().filter(pk=node_id, project=project).first()
            if not source_node:
                tasks.fail("节点不属于该项目")
            access.require_node(request, source_node)
            if not history and (not source_node.enabled or source_node.status in {"completed", "skipped"}):
                tasks.fail("节点只读", "PROJECT_NODE_VERSION_LOCKED", 409)
            source_revision = source_node.updated_at.isoformat()
        elif payload.get("sourceProject") is True and history:
            access.require_service(request)
            source_revision = str(project.updated_at.isoformat())
        else:
            tasks.fail("请选择来源任务或节点")
        if history:
            access.require_service(request)
        elif task_id and node_id:
            tasks.fail("任务成果无需重复指定节点")
        ids = payload.get("attachmentIds")
        if not isinstance(ids, list) or not 1 <= len(ids) <= 50 or any(type(x) is not int or not 0 < x <= 9223372036854775807 for x in ids) or len(set(ids)) != len(ids):
            tasks.fail("每个成果版本须包含1至50个不同附件")
        target_type, target_id = ("presales_task", source_task.pk) if source_task else ("project_node", source_node.pk) if source_node else ("presales_project", project.pk)
        files = list(PrivateAttachment.objects.select_for_update().filter(pk__in=ids, target_type=target_type, target_id=target_id))
        if len(files) != len(ids) or any(f.category in {"scheme_reason", "review_feedback"} for f in files):
            tasks.fail("附件缺失、来源不符或属于原因／审核意见附件")
        round_id = payload.get("roundId", source_task.round_id if source_task else "")
        if not isinstance(round_id, str) or len(round_id) > 80:
            tasks.fail("轮次编号无效")
        if source_node and not source_task:
            rounds = (source_node.business_data or {}).get("schemeRounds") or []
            reason_ids = {str(value) for r in rounds if isinstance(r, dict) for value in r.get("reasonAttachmentIds", [])}
            if any(str(f.pk) in reason_ids or f.category != "scheme_submission" for f in files):
                tasks.fail("原因附件及非节点成果附件不能归为成果")
            if history:
                containing = [r for r in rounds if set(map(str, ids)).issubset(set(map(str, r.get("attachmentIds", []))))]
                round_id = str(containing[-1].get("roundId", containing[-1].get("id", ""))) if containing else ""
            elif rounds:
                latest = rounds[-1]
                if round_id != str(latest.get("roundId", latest.get("id", ""))):
                    tasks.fail("请选择当前真实轮次", "DELIVERABLE_ROUND_CONFLICT", 409)
                if not set(map(str, ids)).issubset(set(map(str, latest.get("attachmentIds", [])))):
                    tasks.fail("附件不属于该轮成果")
            elif round_id:
                tasks.fail("节点不存在该轮次")
        if payload.get("itemId"):
            item = PresalesDeliverable.objects.select_for_update().filter(pk=payload["itemId"], project=project).first()
            if not item:
                tasks.fail("成果项不存在", "DELIVERABLE_NOT_FOUND", 404)
            if type(payload.get("expectedRevision")) is not int or payload["expectedRevision"] != item.revision:
                tasks.fail("成果项已更新，填写已保留", "REVISION_CONFLICT", 409)
            name = payload.get("name", item.name)
            if "category" in payload and payload["category"] != item.category:
                tasks.fail("已有成果项类别不可变更，请新增成果项")
        else:
            if payload.get("category") not in CATEGORIES:
                tasks.fail("请选择固定成果类别")
            name = payload.get("name")
            item = PresalesDeliverable(project=project, category=payload["category"], **create_audit_fields(request))
        if not isinstance(name, str) or not name.strip() or len(name) > 200:
            tasks.fail("请填写成果名称（最多200字）")
        item.name = name.strip()
        number = (item.versions.order_by("-number").values_list("number", flat=True).first() or 0) + 1 if item.pk else 1
        if item.pk:
            item.revision += 1
        item.save()
        row = PresalesDeliverableVersion.objects.create(item=item, number=number, name_snapshot=item.name,
            source_task=source_task, source_node=source_node, round_id=round_id, source_revision=source_revision,
            state="classified" if history else "prepared", request_key=key, request_payload=payload,
            submitter_name=getattr(request, "auth_user_name", "") or request.auth_user_id, **create_audit_fields(request))
        PresalesDeliverableFile.objects.bulk_create([PresalesDeliverableFile(version=row, attachment=f) for f in files])
        if history:
            evidence = historical_evidence(source_task, source_node, ids, round_id)
            if evidence and not item.versions.filter(state="effective").exists():
                publish(request, [row.pk], evidence)
        record_project_event(request, project, node=source_node, event_type="presales_deliverable", title="成果归类" if history else "登记成果版本",
                             after={"itemId": item.pk, "versionId": row.pk, "number": number, "attachmentIds": ids})
        row.refresh_from_db()
        return JsonResponse({"ok": True, "version": version_json(row)}, status=201)


def historical_evidence(task, node, ids, round_id):
    if task:
        # Evidence must be in a frozen completed submission, never current uploads.
        snapshots = [("review", r.pk, projected_snapshot("presales_task_reviews", r.pk, r.snapshot)) for r in task.reviews.filter(result="approved")]
        if task.completion_snapshot and task.review_status == "not_required":
            snapshots.append(("completed_task", task.pk, projected_snapshot("presales_tasks", task.pk, task.completion_snapshot)))
        for kind, pk, snapshot in snapshots:
            if set(ids).issubset(set(snapshot.get("archiveIds", []))):
                return {"kind": kind, "id": pk, "historicalClassification": True}
    # Node evidence requires an actual submitted version event. Its event did not
    # historically freeze file IDs, so it cannot prove these particular files.
    return None


def prepare_task_submission(task, snapshot):
    rows = PresalesDeliverableVersion.objects.filter(source_task=task, state__in=["prepared", "submitted"])
    ids = list(rows.values_list("pk", flat=True))
    rows.update(state="submitted")
    snapshot["deliverableVersionIds"] = ids


def publish(request, ids, evidence):
    # Caller holds the project lock and the business action's transaction.
    for row in PresalesDeliverableVersion.objects.select_for_update().filter(pk__in=ids).select_related("item"):
        if row.state == "effective":
            continue
        row.state, row.evidence, row.effective_at = "effective", evidence, timezone.now()
        row.save(update_fields=["state", "evidence", "effective_at"])
        record_project_event(request, row.item.project, node=row.source_node, event_type="presales_deliverable_published",
                             title="成果版本生效", after={"itemId": row.item_id, "versionId": row.pk, "number": row.number, "evidence": evidence})


def publish_node_submission(request, node):
    if node.project.service_type != "presales":
        return
    rounds = (node.business_data or {}).get("schemeRounds") or []
    round_id = str(rounds[-1].get("roundId", rounds[-1].get("id", ""))) if rounds else ""
    rows = PresalesDeliverableVersion.objects.filter(source_node=node, source_task__isnull=True, state="prepared", round_id=round_id)
    publish(request, list(rows.values_list("pk", flat=True)), {"kind": "node_submission", "nodeId": node.pk,
        "versionNumber": node.business_data.get("versionNumber"), "roundId": round_id})


def protect_attachment(attachment_id):
    if PresalesDeliverableFile.objects.filter(attachment_id=attachment_id).exists():
        tasks.fail("附件已关联成果版本，不能删除；请新增成果版本保留追溯", "DELIVERABLE_ATTACHMENT_PROTECTED", 409)
