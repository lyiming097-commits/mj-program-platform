"""Shared anomaly calculation and version-bound review, for UI and service APIs."""

import hashlib
import json
import re
from decimal import Decimal

from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .api_utils import ApiError
from .models import AuditLog, Solution, SolutionAnomalyReview


REVIEW_PERMISSION = "solution.anomaly.review"
EDIT_REVIEW_PERMISSION = "solution.anomaly.review.edit"
REVOKE_REVIEW_PERMISSION = "solution.anomaly.review.revoke"
ANOMALY_NOTE_ROLES = (
    ("sales_manager", "销售经理"),
    ("sales_supervisor", "销售主管"),
    ("business", "商务"),
    ("finance", "财务"),
)
ANOMALY_NOTE_ROLE_LABELS = dict(ANOMALY_NOTE_ROLES)
ANOMALY_NOTE_PERMISSIONS = {
    role: f"solution.anomaly.note.{role}"
    for role, _ in ANOMALY_NOTE_ROLES
}
REVIEW_PERMISSIONS = (
    REVIEW_PERMISSION,
    EDIT_REVIEW_PERMISSION,
    REVOKE_REVIEW_PERMISSION,
    *ANOMALY_NOTE_PERMISSIONS.values(),
)
REVIEW_ACTIONS = {
    "confirm": ("confirm_non_anomalous", "确认非异常"),
    "edit": ("edit_anomaly_review", "修改审核说明"),
    "revoke": ("revoke_anomaly_review", "撤销审核"),
}
PRICING_ANOMALIES = (
    ("A1_MISSING", "A1缺失"),
    ("PRODUCT_UNMATCHED", "商品未匹配"),
    ("GROSS_MARGIN_ABNORMAL", "毛利异常"),
)
ANOMALY_LABELS = dict(PRICING_ANOMALIES)

# This is a persisted hash format, not a reflection of the database schema.
# Keep it explicit so adding model fields cannot silently invalidate reviews.
# New business inputs require a deliberate revision/compatibility policy.
REVISION_SOLUTION_FIELDS = (
    "id", "opportunity_id", "name", "status", "discount", "classroom_configs",
    "quote_units", "bid_price", "budget_price", "remark", "change_description",
    "repository_id", "version_no", "base_version_id", "opportunity_snapshot",
    "quote_targets", "auxiliary_fees",
)
REVISION_ITEM_FIELDS = (
    "id", "solution_id", "product_id", "snapshot_json", "quantity", "unit_price",
    "discount", "cost_price", "a1_unit_price", "a0_unit_price", "bom_unit_price",
    "dealer_unit_price", "actual_factory_unit_price", "dealer_margin_rate",
    "budget_audit_margin_rate", "bid_unit_price", "bid_adjustment", "remark",
    "sort_order", "classroom_type", "lineage_key",
)
ADMIN_PRICE_FIELDS = ("a0_unit_price", "bom_unit_price")
LEGACY_REVISION_ITEM_FIELDS = tuple(
    field for field in REVISION_ITEM_FIELDS if field not in ADMIN_PRICE_FIELDS
)


def quote_unit_price(item):
    from .views_sales import _is_excel_import_item

    price = item.actual_factory_unit_price
    if price is None:
        price = Decimal("0") if _is_excel_import_item(item) else item.dealer_unit_price
    return price if price is not None else (item.unit_price or Decimal("0"))


def item_pricing_anomalies(item):
    snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
    codes = set()
    if item.a1_unit_price is None:
        codes.add("A1_MISSING")
    if snapshot.get("import_unmatched") is True or str(snapshot.get("import_match_status") or "").strip().casefold() == "unmatched":
        codes.add("PRODUCT_UNMATCHED")
    return codes


def _business_values(instance, fields):
    return {field: getattr(instance, field) for field in fields}


def _content_revision(solution, rows, item_fields):
    data = {
        "solution": _business_values(solution, REVISION_SOLUTION_FIELDS),
        "orderType": solution.opportunity.order_type,
        "items": [
            _business_values(item, item_fields)
            for item in sorted(rows, key=lambda row: row.pk)
        ],
    }
    return hashlib.sha256(json.dumps(data, cls=DjangoJSONEncoder, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def content_revision(solution, items=None):
    rows = list(solution.items.all()) if items is None else items
    return _content_revision(solution, rows, REVISION_ITEM_FIELDS)


def is_effective_version(solution):
    return bool(
        solution.is_current and not solution.is_deleted
        and not solution.opportunity.is_deleted
        and solution.review_status == "approved" and solution.version_no > 0
    )


def _review_matches_revision(review, solution, rows, revision=None):
    if review.content_revision == (revision or content_revision(solution, rows)):
        return True
    # Migration 0061 added nullable A0/BOM prices to existing items. Reviews
    # made before it omitted these keys. Accept that exact old hash only while
    # every new price is still NULL (zero is an actual edit, not an empty value).
    if any(getattr(item, field) is not None for item in rows for field in ADMIN_PRICE_FIELDS):
        return False
    return review.content_revision == _content_revision(
        solution, rows, LEGACY_REVISION_ITEM_FIELDS,
    )


def review_matches_current_version(solution, items=None, revision=None):
    review = getattr(solution, "anomaly_review", None)
    if not review or review.invalidated_at or review.revoked_at or not is_effective_version(solution):
        return False
    rows = list(solution.items.all()) if items is None else list(items)
    return _review_matches_revision(review, solution, rows, revision)


def _role_note(note):
    if not isinstance(note, dict):
        return None
    content = note.get("content")
    if not isinstance(content, str) or not content.strip():
        return None
    return {
        "content": content.strip(),
        "userId": str(note.get("userId") or "").strip()[:128],
        "userName": str(note.get("userName") or "").strip()[:80],
        "writtenAt": str(note.get("writtenAt") or "").strip(),
    }


def role_notes(review):
    # Explanations belong to roles, independently of the decision revision.
    # Read the already-published historical storage without requiring a rewrite.
    historical = review.historical_role_notes if review and isinstance(review.historical_role_notes, dict) else {}
    current = review.role_notes if review and isinstance(review.role_notes, dict) else {}
    normalized = {
        role: normalized
        for role, _ in ANOMALY_NOTE_ROLES
        if (normalized := _role_note(current.get(role)) or _role_note(historical.get(role)))
    }
    # A deployment can be rolling while the data migration is still catching
    # up. Treat an old one-column explanation as the requested finance entry;
    # it remains incomplete until the other three roles fill their entries.
    if not normalized and review and isinstance(review.reason, str) and review.reason.strip():
        normalized["finance"] = {
            "content": review.reason.strip(),
            "userId": str(review.reviewer_user_id or "").strip()[:128],
            "userName": str(review.reviewer_name or "").strip()[:80],
            "writtenAt": review.reviewed_at.isoformat() if review.reviewed_at else "",
        }
    return normalized


def role_notes_complete(review):
    notes = role_notes(review)
    return all(role in notes for role, _ in ANOMALY_NOTE_ROLES)


def review_has_notes(review):
    return bool(role_notes(review))


def role_notes_summary(notes):
    return "；".join(
        f"{ANOMALY_NOTE_ROLE_LABELS[role]}：{notes[role]['content']}"
        for role, _ in ANOMALY_NOTE_ROLES
        if role in notes
    )


def can_write_note_role(user, role, *, codes=None):
    if role not in ANOMALY_NOTE_PERMISSIONS:
        return False
    if codes is None:
        from .api_utils import permission_codes
        codes = set(permission_codes(user))
    return bool(
        getattr(user, "can_use_system_admin", False)
        or "*" in codes
        # Existing anomaly reviewers retain their full collaborative authority.
        or REVIEW_PERMISSION in codes
        or EDIT_REVIEW_PERMISSION in codes
        or ANOMALY_NOTE_PERMISSIONS[role] in codes
    )


def can_write_any_note(user):
    return any(can_write_note_role(user, role) for role, _ in ANOMALY_NOTE_ROLES)


def review_is_effective(solution, items=None, revision=None):
    review = getattr(solution, "anomaly_review", None)
    return bool(
        review
        and review_matches_current_version(solution, items, revision)
        and role_notes_complete(review)
    )


def invalidate_reviews(solution_ids):
    SolutionAnomalyReview.objects.filter(
        solution_id__in=solution_ids, invalidated_at__isnull=True, revoked_at__isnull=True,
    ).update(invalidated_at=timezone.now(), revision=F("revision") + 1)


def invalidate_changed_review(solution_id):
    solution = Solution.objects.select_related("opportunity", "anomaly_review").filter(
        pk=solution_id, anomaly_review__invalidated_at__isnull=True,
        anomaly_review__isnull=False, anomaly_review__revoked_at__isnull=True,
    ).first()
    # A version with only some role notes is still current. It must remain
    # pending rather than being marked invalidated until the scheme changes.
    if solution and not review_matches_current_version(solution):
        invalidate_reviews([solution_id])


def review_output(review, effective, version_matches=False):
    if not review:
        return None
    notes = role_notes(review)
    return {
        "id": review.id,
        "contentRevision": review.content_revision,
        "reason": role_notes_summary(notes) if review.historical_role_notes else review.reason,
        "roleNotes": notes,
        "historicalRoleNotes": {},  # legacy response key; no reconfirmation queue
        "completedRoles": [role for role, _ in ANOMALY_NOTE_ROLES if role in notes],
        "roleNotesComplete": role_notes_complete(review),
        "versionMatches": version_matches,
        "reviewerUserId": review.reviewer_user_id,
        "reviewerName": review.reviewer_name,
        "actorUserId": review.actor_user_id,
        "actorName": review.actor_name,
        "sourceService": review.source_service,
        "reviewedAt": review.reviewed_at.isoformat(),
        "effective": effective,
        "invalidatedAt": review.invalidated_at.isoformat() if review.invalidated_at else None,
        "revokedAt": review.revoked_at.isoformat() if review.revoked_at else None,
        "revision": review.revision,
        "anomalies": review.anomaly_snapshot,
    }


def review_history(solution):
    labels = {value[0]: value[1] for value in REVIEW_ACTIONS.values()}
    labels["inherit_anomaly_review"] = "数据校正承接原审核"
    labels["inherit_anomaly_notes"] = "沿用各岗位说明"
    records = AuditLog.objects.filter(
        object_type="solution", object_id=solution.pk,
        action__in=list(labels),
    ).order_by("-id")
    return [{
        "id": record.id, "action": record.action, "label": labels[record.action],
        "operatorName": record.operator_name,
        "operatorUserId": (record.after_json or {}).get("operationUserId", (record.after_json or {}).get("reviewerUserId", "")),
        "actorName": (record.after_json or {}).get("operationActorName", (record.after_json or {}).get("actorName", "")),
        "actorUserId": (record.after_json or {}).get("operationActorUserId", (record.after_json or {}).get("actorUserId", "")),
        "createdAt": record.created_at.isoformat(),
        "previousReason": (record.before_json or {}).get("reason", ""),
        "reason": (record.after_json or {}).get("operationReason", (record.after_json or {}).get("reason", "")),
        "noteRole": (record.after_json or {}).get("operationRole", ""),
        "noteRoleLabel": (record.after_json or {}).get("operationRoleLabel", ""),
        "sourceService": (record.after_json or {}).get("operationSourceService", (record.after_json or {}).get("sourceService", "")),
    } for record in records]


def solution_pricing_anomalies(solution, items=None):
    from .views_sales import (
        _auxiliary_solution_total, _classroom_count,
        _is_product_order_type, _solution_order_type,
    )

    rows = list(solution.items.all()) if items is None else items
    is_product_business = _is_product_order_type(_solution_order_type(solution))
    anomalies = []
    quote_total = Decimal("0")
    a1_total = Decimal("0")
    a1_complete = True
    for item in rows:
        quote = quote_unit_price(item)
        classroom_count = 1 if is_product_business else _classroom_count(solution, item.classroom_type)
        total_quantity = (item.quantity or Decimal("0")) * classroom_count
        quote_total += quote * total_quantity
        if item.a1_unit_price is not None:
            a1_total += item.a1_unit_price * total_quantity
        elif total_quantity:
            a1_complete = False
        codes = item_pricing_anomalies(item)
        if not codes:
            continue
        snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
        margin = None
        if item.a1_unit_price is not None and quote > 0:
            margin = float(((quote - item.a1_unit_price) / quote * 100).quantize(Decimal("0.0001")))
        anomalies.append({
            "itemId": item.id,
            "productName": snapshot.get("name") or (item.product.name if item.product else "未命名产品"),
            "classroomType": item.classroom_type,
            "totalQuantity": str(total_quantity),
            "a1UnitPrice": str(item.a1_unit_price) if item.a1_unit_price is not None else None,
            "quoteUnitPrice": str(quote),
            "quoteTotal": str((quote * total_quantity).quantize(Decimal("0.01"))),
            "grossMarginRate": margin,
            "codes": [code for code, _ in PRICING_ANOMALIES if code in codes],
            "reasons": [label for code, label in PRICING_ANOMALIES if code in codes],
        })
    # Both sales types use the whole order's margin, with their own thresholds.
    # Missing contributing A1 prices cannot be treated as zero cost.
    if a1_complete and quote_total > 0:
        auxiliary_total = _auxiliary_solution_total(
            solution.auxiliary_fees, solution, solution_items=rows,
        )
        rate = (quote_total - a1_total - auxiliary_total) / quote_total * 100
        minimum, maximum = (0, 20) if is_product_business else (20, 35)
        if rate > maximum or rate < minimum:
            anomalies.append({
                "itemId": None,
                "productName": "整单 A1 综合毛利",
                "classroomType": "",
                "totalQuantity": None,
                "a1UnitPrice": None,
                "quoteUnitPrice": None,
                "quoteTotal": str(quote_total.quantize(Decimal("0.01"))),
                "grossMarginRate": float(rate.quantize(Decimal("0.0001"))),
                "codes": ["GROSS_MARGIN_ABNORMAL"],
                "reasons": [ANOMALY_LABELS["GROSS_MARGIN_ABNORMAL"]],
            })
    return anomalies


def solution_anomaly_output(solution, *, detail=False):
    rows = list(solution.items.all())
    anomalies = solution_pricing_anomalies(solution, rows)
    raw_codes = {code for anomaly in anomalies for code in anomaly["codes"]}
    revision = content_revision(solution, rows)
    review = getattr(solution, "anomaly_review", None)
    version_matches = review_matches_current_version(solution, rows, revision)
    effective = review_is_effective(solution, rows, revision)
    current = is_effective_version(solution)
    if review and review.revoked_at:
        status = "revoked"
    elif review:
        status = "confirmed_normal" if effective else ("pending" if version_matches else "invalidated")
    elif not current:
        status = "unavailable"
    else:
        status = "pending" if raw_codes else "normal"
    raw_ordered = [code for code, _ in PRICING_ANOMALIES if code in raw_codes]
    result = {
        "solutionId": solution.id,
        "solutionName": solution.name,
        "versionNo": solution.version_no,
        "projectId": solution.opportunity_id,
        "projectName": solution.opportunity.name,
        "customerName": solution.opportunity.customer_name,
        "ownerName": solution.opportunity.owner.name if solution.opportunity.owner else "",
        "crmOpportunityId": solution.opportunity.linked_crm_opportunity_id or solution.opportunity.source_opportunity_id or "",
        "isCurrent": current,
        "supportsHistoricalRoleNotes": True,
        "supportsIndependentRoleNotes": True,
        "contentRevision": revision,
        "status": status,
        "canConfirm": bool(current and raw_codes and (not review or not version_matches or bool(review.revoked_at) or not role_notes_complete(review))),
        "canEdit": bool(current and review and review_has_notes(review)),
        "canRevoke": bool(current and review and version_matches and not review.revoked_at),
        "hasPricingAnomaly": bool(raw_codes and not effective),
        "pricingAnomalyCodes": [] if effective else raw_ordered,
        "pricingAnomalyReasons": [] if effective else [ANOMALY_LABELS[code] for code in raw_ordered],
        "rawAnomalyCodes": raw_ordered,
        "rawAnomalyReasons": [ANOMALY_LABELS[code] for code in raw_ordered],
        "anomalyItemCount": sum(row["itemId"] is not None for row in anomalies),
        "review": review_output(review, effective, version_matches),
    }
    if detail:
        result["anomalies"] = anomalies
        result["history"] = review_history(solution)
    else:
        # History details are fetched on demand instead of duplicating products
        # in every row of the list response.
        if result["review"]:
            result["review"].pop("anomalies")
    return result


def inherit_role_notes(solution):
    """Continue explanations within the same scheme, independently of approval."""
    from copy import deepcopy
    from django.utils.dateparse import parse_datetime

    previous = list(SolutionAnomalyReview.objects.filter(
        solution__repository_id=solution.repository_id,
        solution__opportunity_id=solution.opportunity_id,
        solution__is_deleted=False,
    ).exclude(solution=solution).order_by("reviewed_at", "pk"))
    notes, timestamps = {}, {}
    for review in previous:
        for role, note in role_notes(review).items():
            try:
                written_at = parse_datetime(note["writtenAt"]) if note["writtenAt"] else None
            except ValueError:
                written_at = None
            if written_at and timezone.is_naive(written_at):
                written_at = timezone.make_aware(written_at)
            written_at = written_at or review.reviewed_at
            if role not in timestamps or written_at >= timestamps[role]:
                notes[role], timestamps[role] = deepcopy(note), written_at
    if not notes:
        return
    latest = previous[-1]
    record = SolutionAnomalyReview.objects.create(
        solution=solution, content_revision=content_revision(solution),
        reason=role_notes_summary(notes), role_notes=notes,
        reviewer_user_id=latest.reviewer_user_id, reviewer_name=latest.reviewer_name,
        source_service=latest.source_service,
        # Only text is continued; the old decision cannot exempt changed prices.
        invalidated_at=timezone.now(), revoked_at=latest.revoked_at,
    )
    AuditLog.objects.create(
        object_type="solution", object_id=solution.pk, action="inherit_anomaly_notes",
        operator_name="系统沿用岗位说明",
        after_json={**review_output(record, False), "sourceReviewIds": [r.pk for r in previous]},
        change_summary="沿用同一方案库各岗位最新说明，保留原填写人和时间；不沿用旧审核结论",
    )


def confirm_non_anomalous(solution_id, payload, *, reviewer, source_service="maijie-mall", actor=None):
    return change_anomaly_review(
        solution_id, payload, action="confirm", reviewer=reviewer,
        source_service=source_service, actor=actor,
    )


def change_anomaly_review(solution_id, payload, *, action, reviewer, source_service="maijie-mall", actor=None):
    if action not in REVIEW_ACTIONS:
        raise ApiError("不支持的审核操作", 422, "INVALID_ACTION")
    reason = payload.get("reason")
    if not isinstance(reason, str) or not reason.strip() or len(reason.strip()) > 2000:
        raise ApiError("请填写审核说明或撤销原因，最多 2000 字", 422, "REASON_REQUIRED")
    reason = reason.strip()
    note_role = str(payload.get("noteRole") or "").strip()
    if action != "revoke":
        if note_role not in ANOMALY_NOTE_PERMISSIONS:
            raise ApiError("请选择需要填写的异常说明岗位", 422, "NOTE_ROLE_REQUIRED")
        if not can_write_note_role(reviewer, note_role):
            raise ApiError("无权填写该岗位的异常说明", 403, "NOTE_ROLE_FORBIDDEN")
    revision = payload.get("contentRevision")
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{64}", revision):
        raise ApiError("请先读取当前版本的异常详情", 422, "CONTENT_REVISION_REQUIRED")
    request_key = payload.get("requestKey")
    if not isinstance(request_key, str) or not request_key.strip() or len(request_key) > 128:
        raise ApiError("请提供本次审核的唯一请求标识", 422, "REQUEST_KEY_REQUIRED")
    actor = actor or {}
    request_identity = {
        "action": action, "reason": reason, "contentRevision": revision,
        "requestKey": request_key, "reviewRevision": payload.get("reviewRevision", 0),
        "noteRole": note_role,
        "reviewerUserId": reviewer.auth_user_id, "sourceService": source_service,
        "actorUserId": str(actor.get("userId") or ""),
    }
    with transaction.atomic():
        solution = Solution.objects.select_for_update(of=("self",)).select_related(
            "opportunity", "opportunity__owner",
        ).prefetch_related("items__product").get(pk=solution_id)
        # Read the decision only after taking the version lock. Joining it in
        # the locking SELECT can retain a pre-lock snapshot during a race.
        existing = SolutionAnomalyReview.objects.select_for_update().filter(solution=solution).first()
        if existing:
            solution.anomaly_review = existing
        state = solution_anomaly_output(solution, detail=True)
        if not state["isCurrent"] or state["contentRevision"] != revision:
            raise ApiError("方案内容或生效版本已变化，请刷新后重新查看", 409, "SOLUTION_CHANGED")
        if existing and existing.last_request == request_identity and (
            (action == "revoke" and existing.revoked_at)
            or (action != "revoke" and not existing.revoked_at and state["review"])
        ):
            return {**state, "idempotent": True}
        expected_revision = payload.get("reviewRevision", 0)
        if type(expected_revision) is not int or expected_revision < 0:
            raise ApiError("请先读取最新审核记录", 422, "REVIEW_REVISION_REQUIRED")
        if expected_revision != (existing.revision if existing else 0):
            raise ApiError("审核记录已被其他人修改，请重新读取后再操作", 409, "REVIEW_CHANGED")
        if action == "confirm" and not state["rawAnomalyCodes"]:
            raise ApiError("当前版本没有需要审核的异常", 409, "NO_PRICING_ANOMALY")
        if action == "edit" and (
            not existing or note_role not in role_notes(existing)
        ):
            raise ApiError("该岗位尚未填写说明，请先填写", 409, "REVIEW_NOT_EFFECTIVE")
        if action == "revoke" and not state["canRevoke"]:
            raise ApiError("当前没有可撤销的审核", 409, "REVIEW_NOT_REVOCABLE")
        before = state["review"] or {"anomalies": state["anomalies"], "contentRevision": revision}
        record = existing or SolutionAnomalyReview(solution=solution)
        if existing:
            record.revision += 1
        if action == "confirm" and note_role in role_notes(record):
            raise ApiError("该岗位已填写说明，请使用修改说明", 409, "NOTE_ROLE_ALREADY_FILLED")
        if action in {"confirm", "edit"}:
            notes = role_notes(record)
            notes[note_role] = {
                "content": reason,
                "userId": reviewer.auth_user_id,
                "userName": reviewer.name,
                "writtenAt": timezone.now().isoformat(),
            }
            record.content_revision = revision
            record.role_notes = notes
            record.historical_role_notes = {}
            record.reason = role_notes_summary(notes)
            record.anomaly_snapshot = state["anomalies"]
            record.reviewer_user_id = reviewer.auth_user_id
            record.reviewer_name = reviewer.name
            record.actor_user_id = str(actor.get("userId") or "")[:128]
            record.actor_name = str(actor.get("name") or "")[:80]
            record.source_service = source_service
            record.request_key = request_key
            record.reviewed_at = timezone.now()
            record.invalidated_at = None
            record.revoked_at = None
        else:
            record.revoked_at = timezone.now()
        record.last_request = request_identity
        record.save()
        solution.anomaly_review = record
        audit_action, label = REVIEW_ACTIONS[action]
        AuditLog.objects.create(
            object_type="solution", object_id=solution.id, action=audit_action,
            operator=reviewer, operator_name=reviewer.name,
            before_json=before,
            after_json={
                **review_output(
                    record,
                    action != "revoke" and role_notes_complete(record),
                    action != "revoke",
                ), "operationReason": reason,
                "operationRole": note_role,
                "operationRoleLabel": ANOMALY_NOTE_ROLE_LABELS.get(note_role, ""),
                "operationUserId": reviewer.auth_user_id,
                "operationActorName": str(actor.get("name") or ""),
                "operationActorUserId": str(actor.get("userId") or ""),
                "operationSourceService": source_service,
            },
            change_summary=(
                f"方案 V{solution.version_no} {label}"
                f"{'（' + ANOMALY_NOTE_ROLE_LABELS[note_role] + '）' if note_role else ''}：{reason}"
            ),
        )
        return {**solution_anomaly_output(solution, detail=True), "idempotent": False}
