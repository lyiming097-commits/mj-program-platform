"""Explicitly authorized import corrections can inherit an ancestor's decision.

Ordinary version changes still invalidate reviews. This maintenance route requires
an exact, reviewed plan; it preserves both original decisions and subsequent edits.
"""
import copy
import hashlib
import json
import os
import re
from pathlib import Path

from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction

from .models import AuditLog, Solution, SolutionAnomalyReview
from .solution_anomalies import (
    content_revision, is_effective_version, review_output, solution_anomaly_output, role_notes, role_notes_complete,
)

ACTION = "inherit_anomaly_review"
PLAN_KIND = "import_correction_review_carryover"


def snapshot(instance):
    return json.loads(json.dumps({f.attname: getattr(instance, f.attname) for f in instance._meta.concrete_fields}, cls=DjangoJSONEncoder))


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def carry_over_reviews(plan, *, apply=False, backup_dir="/app/images/admin-repairs"):
    if plan.get("kind") != PLAN_KIND or not str(plan.get("authorization_note") or "").strip():
        raise ValueError("仅支持已明确授权的数据校正审核承接计划")
    operations = plan.get("operations") or []
    targets = [o["target_solution_id"] for o in operations]
    if len(targets) != len(set(targets)):
        raise ValueError("同一当前方案不能重复承接多个审核")
    plan_key = fingerprint(plan)
    results = []
    with transaction.atomic():
        if connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL lock_timeout = '10s'")
                cursor.execute("SELECT pg_advisory_xact_lock(%s)", [748210131])
        repositories = {o["repository_id"] for o in operations}
        versions = list(Solution.objects.select_for_update(of=("self",)).filter(
            repository_id__in=repositories,
        ).select_related("opportunity").order_by("pk").prefetch_related("items__product"))
        by_id = {s.pk: s for s in versions}
        reviews = {r.solution_id: r for r in SolutionAnomalyReview.objects.select_for_update().filter(solution_id__in=by_id).order_by("pk")}
        prepared = []
        for operation in operations:
            key = operation["operation_key"]
            if not re.fullmatch(r"[0-9a-f]{64}", key):
                raise ValueError("操作标识无效")
            source = by_id[operation["source_solution_id"]]
            target = by_id[operation["target_solution_id"]]
            review = reviews.get(source.pk)
            existing = reviews.get(target.pk)
            if not is_effective_version(target) or source.is_current or source.is_deleted:
                raise ValueError("源历史版本或目标当前版本已变化")
            if source.repository_id != target.repository_id or source.opportunity_id != target.opportunity_id:
                raise ValueError("审核必须在原项目的同一方案仓库内承接")
            if str(target.repository_id) != operation["repository_id"] or target.opportunity_id != operation["opportunity_id"]:
                raise ValueError("方案归属已变化")
            crm_id = target.opportunity.linked_crm_opportunity_id or target.opportunity.source_opportunity_id
            if crm_id != operation["crm_id"]:
                raise ValueError("CRM 商机关联已变化")
            if content_revision(target) != operation["expected_target_content_revision"]:
                raise ValueError("当前方案内容已变化，请重新核对")
            if content_revision(source) != operation["expected_source_content_revision"]:
                raise ValueError("历史方案内容已变化")
            if review is None or review.pk != operation["source_review_id"] or fingerprint(snapshot(review)) != operation["expected_source_review_fingerprint"]:
                raise ValueError("原审核记录已变化")
            # A correction deliberately carries the historical decision across
            # changed data. Check both present content and the original decision
            # against the reviewed plan; retain its old approval hash in audit.
            # Follow ancestry and reject an intervening manual decision, including
            # revocations. A matching name or CRM link alone is insufficient.
            ancestor = target
            seen = set()
            while ancestor.pk != source.pk:
                if ancestor.pk in seen or not ancestor.base_version_id:
                    raise ValueError("历史方案不是当前方案的来源版本")
                seen.add(ancestor.pk)
                if ancestor.pk != target.pk and ancestor.pk in reviews:
                    raise ValueError("中间版本已有其他人工审核，不能跨过承接")
                ancestor = by_id.get(ancestor.base_version_id)
                if ancestor is None:
                    raise ValueError("方案版本链不完整")
                if ancestor.repository_id != target.repository_id or ancestor.opportunity_id != target.opportunity_id:
                    raise ValueError("方案版本链跨越了其他项目或仓库")
            prior = AuditLog.objects.filter(action=ACTION, object_id=target.pk, after_json__operationKey=key).first()
            if prior:
                if existing is None or existing.pk != prior.after_json["targetReviewId"]:
                    raise ValueError("已承接的审核记录后来发生变化")
                results.append({"sourceReviewId": review.pk, "targetReviewId": existing.pk, "sourceSolutionId": source.pk, "targetSolutionId": target.pk, "alreadyApplied": True})
                continue
            if existing is not None:
                raise ValueError("当前方案已有人工审核，保留当前记录")
            prepared.append((operation, source, target, review))
        audit_path = None
        if apply and prepared:
            directory = Path(backup_dir)
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            path = directory / f"anomaly-review-carryover-{plan_key}.json"
            if not path.exists():
                with path.open("x", encoding="utf-8") as handle:
                    path.chmod(0o600)
                    json.dump({"plan": plan, "source_reviews": [snapshot(r) for _, _, _, r in prepared], "target_reviews_before": []}, handle, cls=DjangoJSONEncoder, ensure_ascii=False, indent=2)
                    handle.flush()
                    os.fsync(handle.fileno())
            audit_path = str(path)
        for operation, source, target, review in prepared:
            inherited_state = "revoked" if review.revoked_at else ("confirmed_normal" if role_notes_complete(review) else "pending")
            if not apply:
                results.append({"sourceReviewId": review.pk, "sourceSolutionId": source.pk, "targetSolutionId": target.pk, "state": inherited_state})
                continue
            state = solution_anomaly_output(target, detail=True)
            inherited = SolutionAnomalyReview.objects.create(
                solution=target, content_revision=state["contentRevision"],
                reason=review.reason, role_notes=copy.deepcopy(role_notes(review)), reviewer_user_id=review.reviewer_user_id,
                historical_role_notes=copy.deepcopy(review.historical_role_notes),
                reviewer_name=review.reviewer_name, actor_user_id=review.actor_user_id,
                actor_name=review.actor_name, source_service=review.source_service,
                anomaly_snapshot=copy.deepcopy(state["anomalies"]),
                request_key="carryover-" + operation["operation_key"],
                revoked_at=review.revoked_at, invalidated_at=None,
                last_request={"action": ACTION, "operationKey": operation["operation_key"], "sourceReviewId": review.pk, "sourceSolutionId": source.pk, "sourceContentRevision": review.content_revision},
            )
            # auto_now_add otherwise replaces the original approval timestamp.
            SolutionAnomalyReview.objects.filter(pk=inherited.pk).update(reviewed_at=review.reviewed_at)
            inherited.reviewed_at = review.reviewed_at
            result = {"operationKey": operation["operation_key"], "sourceReviewId": review.pk, "targetReviewId": inherited.pk, "sourceSolutionId": source.pk, "targetSolutionId": target.pk, "crmId": operation["crm_id"], "state": inherited_state, "auditFile": audit_path}
            AuditLog.objects.create(
                object_type="solution", object_id=target.pk, action=ACTION,
                operator_name="订单校正审核迁移", before_json=snapshot(review),
                after_json={**review_output(inherited, inherited_state == "confirmed_normal", not bool(review.revoked_at)), **result,
                    "sourceCurrentContentRevision": operation["expected_source_content_revision"],
                    "authorizationNote": plan["authorization_note"], "operationReason": review.reason,
                    "operationUserId": "signed-order-reconciliation", "operationSourceService": "import-correction"},
                change_summary=f"数据校正：承接方案 {source.pk} V{source.version_no} 的原审核至 V{target.version_no}；保留原审核人、时间和撤销状态",
            )
            results.append(result)
    return {"applied": apply, "planKey": plan_key, "created": len(prepared) if apply else 0, "results": results}
