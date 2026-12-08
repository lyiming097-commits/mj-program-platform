"""Persist CRM board drafts and the approval required for overlapping opportunities."""

from copy import copy
from datetime import timedelta
from hashlib import blake2b
import json
import re
import unicodedata

from django.db import IntegrityError, connection, transaction
from django.db.models import Q
from django.db.models.fields.json import KeyTextTransform, KeyTransform
from django.http import JsonResponse
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from ..models import (
    CrmCustomer,
    CrmHistoryLog,
    CrmOpportunity,
    CrmOpportunityBoardDraft,
    CrmOpportunityDuplicateReview,
    DepartmentEmployee,
    Employee,
)
from . import views
from .permissions import CRM_PERMISSION_ADMIN, CRM_PERMISSION_USER, build_crm_sales_org_scope


FAILED = views.OPPORTUNITY_STATUS_FAILED
STAGES = (*views.OPPORTUNITY_SOLUTION_PRODUCT_STATS_STAGE_ORDER[:6], FAILED)
HISTORICAL_STAGE = "已签合同"
DIRECT_CONTRACT_STAGE = "待审合同"
CONTRACT_DRAFT_STAGES = (HISTORICAL_STAGE, DIRECT_CONTRACT_STAGE)
FIELD_LIMITS = {
    "name": 255, "ownerUserId": 64, "customerId": 64, "signingCustomerId": 64, "dealerCustomerId": 64,
    "leadSource": 32, "projectTime": 16, "bidTime": 16, "orderType": 64, "projectSituation": 32,
    "failureReason": 12000, "winRecord": 12000, "stageDesc": 12000,
}
AMOUNT_LABELS = {"ourAmount": "我方金额", "totalAmount": "项目总金额"}
DATE_PERIOD = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])(?:$|-)")


class BoardError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _actor_id(request):
    return views.get_request_permission_user_id(request)


def _access(request):
    denied = views._ensure_crm_access(request) or views._ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    context = views._crm_request_context(request)
    if not _actor_id(request) or (
        context["permission"] not in {CRM_PERMISSION_USER, CRM_PERMISSION_ADMIN}
        and not context.get("has_business_opportunity_access")
    ):
        return views._crm_record_forbidden()
    return None


def _require(response):
    if response is not None and response.status_code >= 400:
        raise BoardError(json.loads(response.content)["error"], response.status_code)


def _checked_stage(value):
    if value not in STAGES:
        raise BoardError("该阶段不能在商机看板直接新增")
    return value


def _draft_fields(request, stage, data, current=None, item=None):
    if not isinstance(data, dict):
        raise BoardError("商机字段格式不正确")
    fields = {**(current or {})}
    fields.update({
        key: views._normalize_contract_detail_text(data[key], key, limit, strict=True)
        for key, limit in FIELD_LIMITS.items() if key in data
    })
    enabled_departments = views._crm_request_context(request)["enabled_department_ids"]
    if "ownerUserId" not in fields:
        actor_id = _actor_id(request)
        self_can_be_assigned = views._crm_employee_has_enabled_department_user_id(actor_id, enabled_departments)
        fields["ownerUserId"] = actor_id if self_can_be_assigned and views._record_owner_is_accessible(request, "", actor_id) else ""
    for key, label in AMOUNT_LABELS.items():
        if key in data:
            fields[key] = views._normalize_contract_detail_number(
                data[key], label, strict=True, maximum=views.OPPORTUNITY_CONTRACT_DETAIL_MAX_AMOUNT,
            )
    if "contractDetails" in data:
        details = views._normalize_contract_detail_object(data["contractDetails"], "合同对象", strict=True)
        edit = {**fields.get("contractDetails", {})}
        for key in ("buyerName", "buyerType", "buyerBusinessInfo"):
            if key in details:
                edit[key] = details[key]
        if "delivery" in details:
            delivery = views._normalize_contract_detail_object(details["delivery"], "交付时间", strict=True)
            if "date" in delivery:
                edit["delivery"] = {**edit.get("delivery", {}), "date": delivery["date"]}
        fields["contractDetails"] = views._normalize_opportunity_contract_details(edit, strict=True)
    if "deliveryDate" in data:
        delivery_date = views._normalize_contract_detail_text(data["deliveryDate"], "交付时间", 16, strict=True)
        _require(views._validate_crm_date_text(delivery_date, "交付时间"))
        details = fields.get("contractDetails", {})
        fields["contractDetails"] = {**details, "delivery": {**details.get("delivery", {}), "date": delivery_date}}
    if "projectTime" in fields:
        _require(views._validate_crm_date_text(fields["projectTime"], "项目月份", month_only=True))
    if "bidTime" in fields:
        _require(views._validate_crm_date_text(fields["bidTime"], "投标时间"))
    if fields.get("orderType") and fields["orderType"] not in views.OPPORTUNITY_ORDER_TYPE_CHOICES:
        raise BoardError("请选择有效的业务属性")
    if fields.get("projectSituation") and fields["projectSituation"] not in views.OPPORTUNITY_PROJECT_SITUATION_CHOICES:
        raise BoardError("请选择有效的项目情况")
    if fields.get("ourAmount") and fields.get("totalAmount") and fields["ourAmount"] > fields["totalAmount"]:
        raise BoardError("我方金额不能大于项目总金额")

    if item and fields["ownerUserId"] != item.owner_user_id and not views._can_edit_opportunity_owner(request, item):
        _require(views._opportunity_owner_forbidden())
    previous = item
    item = views._apply_opportunity(copy(item) if item else CrmOpportunity(), _create_payload(stage, fields), request)
    if fields.get("customerId") and not item.customer_id:
        raise BoardError("请选择有效客户")
    if item.owner_user_id and not views._crm_employee_has_enabled_department_user_id(item.owner_user_id, enabled_departments):
        raise BoardError("业务员未启用CRM", 403)
    if (not previous or previous.owner_user_id != item.owner_user_id) and not views._record_owner_is_accessible(
        request, item.owner, item.owner_user_id,
    ):
        _require(views._opportunity_owner_forbidden())
    fields.update({
        "owner": item.owner,
        "customerName": item.customer_name,
        "signingCustomerName": item.signing_customer_name,
        "dealerCustomerName": item.dealer_customer_name,
        "leadSource": previous.lead_source if previous and previous.lecai_announcement_id else fields.get("leadSource", ""),
        "failureReason": item.failure_reason,
        "winRecord": item.win_record,
    })
    for key, value in (
        ("customerId", item.customer_id), ("signingCustomerId", item.signing_customer_id), ("dealerCustomerId", item.dealer_customer_id),
    ):
        if key in fields:
            fields[key] = value or ""
    if "contractDetails" in fields:
        fields["deliveryDate"] = fields["contractDetails"].get("delivery", {}).get("date", "")
    return fields


def _create_payload(stage, fields):
    data = {
        **fields,
        "stage": "在跟线索" if stage == FAILED else stage,
        "status": FAILED if stage == FAILED else views.OPPORTUNITY_STATUS_ACTIVE,
    }
    if stage in ("挂网投标", "中标待签") and not data.get("projectTime"):
        day = data.get("bidTime") if stage == "挂网投标" else data.get("contractDetails", {}).get("delivery", {}).get("date")
        if day:
            data["projectTime"] = day[:7]
    if not data.get("totalAmount") and data.get("ourAmount") and stage in ("在跟线索", "确认商机", FAILED):
        data["totalAmount"] = data["ourAmount"]
    return data


def _period(stage, fields):
    project_time = fields.get("projectTime")
    delivery_date = fields.get("contractDetails", {}).get("delivery", {}).get("date")
    dates = {
        "挂网投标": (fields.get("bidTime"), project_time),
        "中标待签": (delivery_date, project_time),
        "待审合同": (fields.get("contractSigningDate"), fields.get("orderTime"), project_time),
        "已签合同": (fields.get("contractSigningDate"), fields.get("orderTime"), project_time),
    }.get(stage, (project_time,))
    for value in (*dates, fields.get("expectedCloseDate")):
        match = DATE_PERIOD.match(value or "")
        if match:
            return match[1]
    return ""


def _latest_review(draft):
    if draft is None or draft._state.adding:
        return None
    if hasattr(draft, "active_reviews"):
        return next(iter(draft.active_reviews), None)
    return draft.duplicate_reviews.filter(superseded_at__isnull=True).first()


def _draft_expired(draft):
    if not draft.duplicate_deadline_at or draft.duplicate_deadline_at > timezone.now():
        return False
    review = _latest_review(draft)
    return not (review and review.status == "approved")


def _lock_customer(fields):
    if fields.get("customerId"):
        name = _canonical(fields.get("customerName"))
        if name and connection.vendor == "postgresql":
            key = int.from_bytes(blake2b(name.encode(), digest_size=8, person=b"crm-board").digest(), "big", signed=True)
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(%s)", [key])
        CrmCustomer.objects.select_for_update().only("pk").filter(pk=fields["customerId"]).first()


def _canonical(value):
    return "".join(unicodedata.normalize("NFKC", value or "").split()).casefold()


def _match_duplicates(request, stage, fields, *, draft=None, exclude_id=""):
    if draft and draft.source_opportunity_id:
        exclude_id = draft.source_opportunity_id
    period = _period(stage, fields)
    customer_id = fields.get("customerId")
    owner_id = fields.get("ownerUserId")
    matches = []
    visible_matches = []
    if stage != FAILED and period and customer_id and owner_id:
        delivery = KeyTextTransform("date", KeyTransform("delivery", "contract_details"))
        records = CrmOpportunity.objects.filter(deleted_at__isnull=True).exclude(status=FAILED)
        records = records.exclude(stage__in=views.OPPORTUNITY_SYSTEM_STAGES).exclude(pk=exclude_id)
        records = records.annotate(board_delivery_date=delivery).filter(
            Q(project_time__startswith=period) | Q(bid_time__startswith=period)
            | Q(board_delivery_date__startswith=period) | Q(contract_signing_date__startswith=period)
            | Q(order_time__startswith=period) | Q(expected_close_date__startswith=period)
        )
        name = _canonical(fields.get("customerName"))
        for row in records.values(
            "pk", "name", "owner", "owner_user_id", "stage", "customer_id", "customer_name", "customer__name",
            "project_time", "bid_time", "board_delivery_date", "contract_signing_date", "order_time", "expected_close_date",
        ):
            if row["customer_id"] != customer_id and (
                not name or name not in {_canonical(row["customer_name"]), _canonical(row["customer__name"])}
            ):
                continue
            other_fields = {
                "projectTime": row["project_time"], "bidTime": row["bid_time"],
                "contractDetails": {"delivery": {"date": row["board_delivery_date"]}},
                "contractSigningDate": row["contract_signing_date"], "orderTime": row["order_time"],
                "expectedCloseDate": row["expected_close_date"],
            }
            if _period(row["stage"], other_fields) == period:
                matches.append({
                    "id": row["pk"], "name": row["name"], "ownerId": row["owner_user_id"],
                    "ownerName": row["owner"], "stage": row["stage"], "period": period,
                })
        visible_ids = set(views._filter_opportunity_queryset_for_crm(
            request, CrmOpportunity.objects.filter(pk__in=[row["id"] for row in matches]),
        ).values_list("pk", flat=True))
        visible_matches = [row for row in matches if row["id"] in visible_ids]
        drafts = CrmOpportunityBoardDraft.objects.filter(
            project_year=period, promoted_at__isnull=True, deleted_at__isnull=True, source_updated_at__isnull=True,
        ).exclude(stage=FAILED)
        if draft:
            drafts = drafts.exclude(pk=draft.pk)
        for other in drafts:
            if other.customer_id != customer_id and (
                not name or name != _canonical(other.fields.get("customerName"))
            ):
                continue
            if not other.fields.get("name") or _draft_expired(other):
                continue
            match = {
                "id": other.pk, "name": other.fields.get("name"), "ownerId": other.fields.get("ownerUserId"),
                "ownerName": other.fields.get("owner"), "stage": other.stage, "period": period,
            }
            matches.append(match)
            if other.created_by == _actor_id(request):
                visible_matches.append(match)
    matches.sort(key=lambda row: row["id"])
    level = "cross" if any(row["ownerId"] != owner_id for row in matches) else "self" if matches else "none"
    signature_fields = [
        owner_id, period, customer_id, fields.get("name", ""),
        [[row[key] for key in ("id", "ownerId", "name", "period")] for row in matches],
    ]
    if stage == HISTORICAL_STAGE:
        signature_fields.append(fields)
    signed_data = json.dumps(signature_fields, ensure_ascii=False, sort_keys=stage == HISTORICAL_STAGE)
    signature = salted_hmac("crm-opportunity-duplicate", signed_data, algorithm="sha256").hexdigest()
    return {
        "level": level, "matches": visible_matches, "matchCount": len(matches), "signature": signature,
        "period": period, "periodLabel": f"{period}年" if period else "",
    }


def _review_state(draft, result):
    if result["level"] != "cross":
        return None
    review = _latest_review(draft)
    current_review = review if review and review.signature == result["signature"] else None
    expired = (
        draft and draft.duplicate_deadline_at and draft.duplicate_deadline_at <= timezone.now()
        and (not current_review or current_review.status != "approved")
    )
    status = "expired" if expired else current_review.status if current_review else "unsubmitted"
    return {
        **result,
        "status": status,
        "deadlineAt": draft.duplicate_deadline_at.isoformat() if draft and draft.duplicate_deadline_at else "",
        "requestId": current_review.pk if current_review else "",
        "revision": str(current_review.revision) if current_review else "",
        "canSubmit": status in {"unsubmitted", "rejected"},
        "canSave": status == "approved",
    }


def _track_review(draft, result):
    draft.duplicate_reviews.filter(superseded_at__isnull=True).exclude(signature=result["signature"]).update(
        superseded_at=timezone.now(),
    )
    if result["level"] == "cross" and draft.duplicate_deadline_at is None:
        draft.duplicate_deadline_at = timezone.now() + timedelta(days=7)
    elif result["level"] != "cross":
        draft.duplicate_deadline_at = None


def _missing(stage, fields, *, has_quotation=False, quoted_amount=None, has_dealer=False):
    required = [("name", "商机名称"), ("customerId", "终端用户"), ("ourAmount", "我方金额"), ("ownerUserId", "负责业务员")]
    if stage == FAILED:
        required.append(("failureReason", "失败/放弃原因"))
    if stage not in ("挂网投标", "中标待签"):
        required.append(("projectTime", "预计项目时间"))
    if stage not in ("在跟线索", FAILED):
        required.append(("orderType", "业务属性"))
    missing = [label for field, label in required if not fields.get(field)]
    if quoted_amount and "我方金额" in missing:
        missing.remove("我方金额")
    if stage in ("方案渗透", "标前准备", "挂网投标", "中标待签"):
        total = views._decimal(fields.get("totalAmount")) or 0
        amount = views._decimal(quoted_amount or fields.get("ourAmount")) or 0
        if total <= 0 or total < amount:
            missing.append("项目总金额")
        if not has_quotation:
            missing.append("方案报价")
    if stage in ("标前准备", "挂网投标", "中标待签") and not (fields.get("dealerCustomerId") or has_dealer):
        missing.append("经销商")
    if stage == "挂网投标":
        if not fields.get("bidTime"):
            missing.append("投标日期")
    if stage == "中标待签":
        if fields.get("boardOriginStage") != "中标待签":
            if not fields.get("bidTime"):
                missing.append("投标日期")
            if not views._contract_info_has_content(fields.get("winRecord") or ""):
                missing.append("中标情况")
        missing.extend(label for field, label in (("deliveryDate", "交付时间"), ("signingCustomerId", "合同对象")) if not fields.get(field))
    return missing


def _draft_view(request, draft, result=None):
    if result is None:
        result = _match_duplicates(request, draft.stage, draft.fields, draft=draft)
    return {
        "id": draft.pk,
        **({"requestId": draft.fields["requestId"]} if draft.stage == HISTORICAL_STAGE else {}),
        "stage": draft.stage,
        "status": FAILED if draft.stage == FAILED else views.OPPORTUNITY_STATUS_ACTIVE,
        "fields": draft.fields,
        "sourceOpportunityId": draft.source_opportunity_id or "",
        "canAdvance": draft.source_updated_at is None and draft.stage in STAGES[:-2],
        "revision": str(draft.revision),
        "creatorName": Employee.objects.filter(pk=draft.created_by).values_list("name", flat=True).first() or "",
        "createdAt": draft.created_at.isoformat(),
        "updatedAt": draft.updated_at.isoformat(),
        "phaseMissing": _missing(draft.stage, draft.fields, has_dealer=bool(
            draft.stage in ("标前准备", "挂网投标", "中标待签") and draft.source_opportunity_id
            and draft.source_opportunity.integrators.exclude(name="").exists()
        )),
        "duplicateReview": _review_state(draft, result),
    }


def _get_draft(request, draft_id, *, lock=False, include_contracts=False):
    rows = CrmOpportunityBoardDraft.objects.filter(
        pk=draft_id, created_by=_actor_id(request), deleted_at__isnull=True, promoted_at__isnull=True,
    )
    if not include_contracts:
        rows = rows.exclude(stage__in=CONTRACT_DRAFT_STAGES)
    draft = (rows.select_for_update() if lock else rows).first()
    if draft is None or _draft_expired(draft):
        raise BoardError("商机草稿不存在或已过期", 404)
    return draft


def _revision(row, value):
    if str(value or "") != str(row.revision):
        raise BoardError("资料已更新，请重新打开后操作", 409)


def _next_stage(stage):
    if stage not in STAGES[:-2]:
        raise BoardError("该阶段请按现有合同流程推进")
    return STAGES[STAGES.index(stage) + 1]


def _audit(request, draft, action, summary):
    views._record_crm_history(
        request, CrmHistoryLog.MODULE_OPPORTUNITY, draft.pk,
        draft.fields.get("name") or "商机草稿", action, summary,
    )


def _save_draft(request, data, action):
    if action == "createDraft":
        stage = _checked_stage(data.get("stage"))
        draft = CrmOpportunityBoardDraft(id=views._id("opp-draft"), stage=stage, created_by=_actor_id(request), fields={"boardOriginStage": stage})
    else:
        draft_id = views._str(data, "draftId") or views._str(data, "id")
        draft = _get_draft(request, draft_id, lock=True)
        _revision(draft, data.get("revision"))
    if action == "deleteDraft":
        draft.deleted_at = timezone.now()
        draft.save(update_fields=["deleted_at", "updated_at"])
        draft.duplicate_reviews.filter(superseded_at__isnull=True).update(superseded_at=timezone.now())
        _audit(request, draft, "draft_delete", "删除商机草稿")
        return JsonResponse({"id": draft.pk, "deleted": True})

    source = _draft_source(request, draft, lock=True)
    origin_stage = draft.fields.get("boardOriginStage", draft.stage)
    if action == "advanceDraft":
        if source:
            raise BoardError("关联商机确认完成后才能继续推进", 409)
        if draft.duplicate_deadline_at:
            current = _match_duplicates(request, draft.stage, draft.fields, draft=draft)
            current_review = _review_state(draft, current)
            if current_review and not current_review["canSave"]:
                raise BoardError("请先提交领导确认后再推进商机", 409)
        draft.stage = _next_stage(draft.stage)
    draft.fields = _draft_fields(request, draft.stage, data.get("fields", {}), draft.fields, item=source)
    draft.fields["boardOriginStage"] = origin_stage
    _lock_customer(draft.fields)
    checked = _match_duplicates(request, draft.stage, draft.fields, draft=draft)
    if action != "createDraft" and checked["level"] == "self" and not constant_time_compare(
        views._str(data, "duplicateConfirmation"), checked["signature"],
    ):
        return JsonResponse({**checked, "error": "同一年度已有相同终端用户的商机，请确认后保存"}, status=409)

    state = _review_state(draft, checked)
    if action == "save" and (state is None or state["canSave"]):
        if source:
            response = _write_existing(request, source, draft.stage, draft.fields)
        else:
            response = views._create_opportunity(request, _create_payload(draft.stage, draft.fields), board_create=True)
        if response.status_code in {200, 201}:
            payload = json.loads(response.content)
            draft.promoted_to_id = payload["item"]["id"]
            draft.promoted_at = timezone.now()
            draft.revision += 1
            draft.save(update_fields=["promoted_to", "promoted_at", "revision", "updated_at"])
            _audit(request, draft, "draft_promote", f"草稿已转为商机 {draft.promoted_to_id}")
            if source is None:
                payload["item"].update(
                    creatorName=Employee.objects.filter(pk=draft.created_by).values_list("name", flat=True).first() or "",
                    boardOriginStage=draft.fields.get("boardOriginStage", ""),
                )
                return JsonResponse(payload, status=response.status_code)
        return response

    draft.customer_id = draft.fields.get("customerId") or None
    draft.project_year = checked["period"]
    if action != "createDraft":
        draft.revision += 1
    if draft._state.adding:
        draft.save(force_insert=True)
    _track_review(draft, checked)
    draft.save()
    _audit(request, draft, action, {
        "createDraft": "新增商机草稿", "saveDraft": "暂存商机草稿",
        "advanceDraft": f"商机草稿推进至{draft.stage}", "save": "暂存待确认商机草稿",
    }[action])
    result = {"draft": _draft_view(request, draft, checked), "duplicatePending": checked["level"] == "cross"}
    return JsonResponse(result, status=201 if action == "createDraft" else 200)


def _approvers(owner_id, applicant_id, request):
    scope = build_crm_sales_org_scope()
    excluded = {owner_id, applicant_id}
    for user_id in dict.fromkeys((owner_id, applicant_id)):
        if scope["configured"]:
            leaders = {leader for leader, members in scope["leader_user_ids_by_user"].items() if user_id in members}
            supervisors = {
                leader for leader, members in scope["supervised_user_ids_by_user"].items() if user_id in members
            }
        else:
            leaders = set(DepartmentEmployee.objects.filter(
                employee_id=user_id,
                department_id__in=views._crm_request_context(request)["enabled_department_ids"],
            ).values_list("department__manager_user_id", flat=True))
            supervisors = set()
        for candidates in (leaders, supervisors):
            active = set(Employee.objects.filter(
                user_id__in=candidates - excluded, status=Employee.STATUS_ACTIVE, account_status=Employee.ACCOUNT_ENABLED,
            ).values_list("user_id", flat=True))
            if active:
                return sorted(active)
    return []


def _can_review(request, review):
    actor_id = _actor_id(request)
    return actor_id in review.approver_user_ids and actor_id in _approvers(
        review.owner_user_id, review.draft.created_by, request,
    )


def _request_status(review):
    if review.status != "pending":
        return review.status
    if review.superseded_at or review.draft.deleted_at:
        return "withdrawn"
    return "expired" if review.deadline_at <= timezone.now() else "pending"


def _request_view(request, review):
    snapshot = review.snapshot
    names = dict(Employee.objects.filter(
        pk__in=[review.owner_user_id, review.draft.created_by, review.reviewer_user_id],
    ).values_list("pk", "name"))
    status = _request_status(review)
    return {
        "id": review.pk,
        "requestId": review.pk,
        "draftId": review.draft_id,
        "stage": snapshot["stage"],
        "name": snapshot["name"],
        "customerName": snapshot["customerName"],
        "periodLabel": snapshot["periodLabel"],
        "matchCount": snapshot["matchCount"],
        "matches": [],
        "applicantId": review.draft.created_by,
        "applicantName": names.get(review.draft.created_by, ""),
        "ownerName": names.get(review.owner_user_id, ""),
        "reviewerName": names.get(review.reviewer_user_id, ""),
        "status": status,
        "note": review.note,
        "revision": str(review.revision),
        "createdAt": review.created_at.isoformat(),
        "decidedAt": review.decided_at.isoformat() if review.decided_at else "",
        "deadlineAt": review.deadline_at.isoformat(),
        "canReview": status == "pending" and _can_review(request, review),
    }


def _submit_review(request, data):
    draft = _get_draft(request, views._str(data, "draftId"), lock=True, include_contracts=True)
    _revision(draft, data.get("revision"))
    if draft.stage == HISTORICAL_STAGE:
        from . import workbench_historical

        _require(workbench_historical._access(request))
        request_id = workbench_historical._request_id(draft.fields["requestId"])
        fields = workbench_historical._project_fields(request, draft, request_id, {})
        if fields != draft.fields:
            raise BoardError("合同资料已更新，请核对并重新暂存", 409)
    elif draft.stage == DIRECT_CONTRACT_STAGE:
        fields = draft.fields
    else:
        source = _draft_source(request, draft, lock=True)
        fields = _draft_fields(request, draft.stage, {}, draft.fields, item=source)
    _lock_customer(fields)
    checked = _match_duplicates(request, draft.stage, fields, draft=draft)
    state = _review_state(draft, checked)
    if state is None or not state["canSubmit"]:
        raise BoardError("重复情况已变化，请重新核对", 409)
    if not fields.get("name"):
        raise BoardError("商机名称不能为空")
    owner_id = fields["ownerUserId"]
    approvers = _approvers(owner_id, draft.created_by, request)
    if not approvers:
        raise BoardError("暂无可审批的直属领导，请核对销售组织分配")
    _track_review(draft, checked)
    draft.revision += 1
    draft.save(update_fields=["duplicate_deadline_at", "revision", "updated_at"])
    review = CrmOpportunityDuplicateReview.objects.create(
        id=views._id("opp-duplicate"), draft=draft, owner_user_id=owner_id, approver_user_ids=approvers,
        signature=checked["signature"], deadline_at=draft.duplicate_deadline_at, snapshot={
            "stage": draft.stage, "name": fields["name"], "customerName": fields["customerName"],
            "periodLabel": checked["periodLabel"], "matchCount": checked["matchCount"],
        },
    )
    _audit(request, draft, "duplicate_submit", "提交商机重复确认")
    return JsonResponse({"draft": _draft_view(request, draft, checked), "item": _request_view(request, review)}, status=201)


def _decide_review(request, data):
    review_id = views._str(data, "requestId")
    draft_id = CrmOpportunityDuplicateReview.objects.filter(pk=review_id).values_list("draft_id", flat=True).first()
    draft = CrmOpportunityBoardDraft.objects.select_for_update().filter(pk=draft_id).first() if draft_id else None
    if draft is None:
        raise BoardError("重复确认申请不存在", 404)
    review = draft.duplicate_reviews.select_for_update().filter(pk=review_id).first()
    if review is None or not _can_review(request, review):
        raise BoardError("当前账号无权审核该申请", 403)
    _revision(review, data.get("revision"))
    if _request_status(review) != "pending" or draft.promoted_at:
        raise BoardError("申请已处理或已过期", 409)
    if draft.source_updated_at and not CrmOpportunity.objects.filter(
        pk=draft.source_opportunity_id, deleted_at__isnull=True, updated_at=draft.source_updated_at,
    ).exists():
        raise BoardError("申请关联的商机已更新，请由提交人重新提交", 409)
    _lock_customer(draft.fields)
    checked = _match_duplicates(request, draft.stage, draft.fields, draft=draft)
    if checked["level"] != "cross" or checked["signature"] != review.signature:
        raise BoardError("重复情况已变化，请由提交人重新提交", 409)
    decision = data.get("decision")
    if decision not in ("approve", "reject"):
        raise BoardError("请选择确认结果")
    review.status = "approved" if decision == "approve" else "rejected"
    review.note = views._normalize_contract_detail_text(data.get("note"), "审批意见", 2000, strict=True)
    review.reviewer_user_id = _actor_id(request)
    review.decided_at = timezone.now()
    review.revision += 1
    review.save(update_fields=["status", "note", "reviewer_user_id", "decided_at", "revision"])
    draft.revision += 1
    draft.save(update_fields=["revision", "updated_at"])
    _audit(request, draft, "duplicate_review", "领导确认商机重复" if decision == "approve" else "领导驳回商机重复")
    return JsonResponse({"item": _request_view(request, review)})


def _opportunity_record(request, item_id, *, lock=False):
    records = CrmOpportunity.objects.filter(pk=item_id, deleted_at__isnull=True)
    visible = views._filter_opportunity_queryset_for_crm(request, records)
    item = records.select_for_update().filter(pk__in=visible.values("pk")).first() if lock else visible.first()
    if item is None:
        raise BoardError("商机不存在", 404)
    return item


def _editable_opportunity(request, item_id, *, lock=False):
    item = _opportunity_record(request, item_id, lock=lock)
    if not views._can_edit_opportunity(request, item):
        _require(views._crm_record_forbidden())
    return item


def _draft_source(request, draft, *, lock=False):
    if draft.source_updated_at is None:
        return None
    item = _editable_opportunity(request, draft.source_opportunity_id, lock=lock)
    if item.updated_at != draft.source_updated_at:
        raise BoardError("草稿关联的商机已更新，请重新打开商机", 409)
    return item


def _display_stage(item):
    return FAILED if item.status == FAILED else views._normalize_opportunity_stage(item.stage)


def _existing_fields(item_data):
    return {
        **{key: item_data[key] for key in (*FIELD_LIMITS, *AMOUNT_LABELS, "customerName", "owner", "signingCustomerName", "dealerCustomerName", "contractDetails")},
        "deliveryDate": item_data["contractDetails"]["delivery"]["date"],
    }


def _quotation(item):
    try:
        metrics = next(iter(views.fetch_mall_opportunity_amounts([item.pk])), {})
    except views.MallOpportunityAmountError:
        return {"quotationUnavailable": True, "hasQuotation": False}
    amount = next((metrics[field] for field in ("expectedOrderTotal", "salespersonQuoteTotal") if (metrics.get(field) or 0) > 0), None)
    return {"quotationUnavailable": False, "hasQuotation": amount is not None, "quotedAmount": amount}


def _validate_quotation_changes(item, stage, fields):
    changes_amount = views._decimal(fields.get("ourAmount")) != item.our_amount
    changes_order_type = (fields.get("orderType") or views.OPPORTUNITY_ORDER_TYPE_DEFAULT) != item.order_type
    changes_customer = bool(fields.get("customerId") != (item.customer_id or ""))
    if not (changes_amount or changes_order_type or changes_customer):
        return
    quotation = _quotation(item)
    if quotation["quotationUnavailable"]:
        raise BoardError("商城报价暂无法读取，请稍后再调整关联业务字段", 503)
    if quotation["hasQuotation"]:
        if changes_amount and views._decimal(fields.get("ourAmount")) != views._decimal(quotation["quotedAmount"]):
            raise BoardError("我方金额由报价方案计算，不能手动修改", 409)
        if changes_order_type and item.order_type:
            raise BoardError("已有报价方案，不能通过此入口修改订单类型", 409)
        if changes_customer and stage in {"标前准备", "挂网投标", "中标待签"}:
            raise BoardError("终端客户已关联报价方案，请在报价中维护", 409)


def _write_existing(request, item, stage, fields):
    if stage != _display_stage(item) and _next_stage(_display_stage(item)) != stage:
        raise BoardError("商机只能推进到相邻下一阶段")
    _validate_quotation_changes(item, stage, fields)
    field_data = _create_payload(stage, fields)
    field_data["stage"] = item.stage if stage == FAILED else stage
    field_data["updatedAt"] = item.updated_at.isoformat()
    if "contractDetails" in fields:
        existing = views._normalize_opportunity_contract_details(item.contract_details)
        details = {**existing, **fields["contractDetails"]}
        if "signingCustomerId" in fields:
            details["buyerSourceId"] = fields["signingCustomerId"]
        field_data["contractDetails"] = details
    return views._update_opportunity(request, item, field_data, board_edit=True)


def _duplicate_identity(stage, fields):
    return (_period(stage, fields), fields.get("customerId"), fields.get("ownerUserId"))


def _edit_existing(request, data, action):
    item_id = views._str(data, "opportunityId") or views._str(data, "id")
    # Preserve the lock order used by draft promotion and repeat approval.
    draft = CrmOpportunityBoardDraft.objects.select_for_update().filter(
        source_opportunity_id=item_id, created_by=_actor_id(request), deleted_at__isnull=True, promoted_at__isnull=True,
    ).first()
    item = _editable_opportunity(request, item_id, lock=True)
    current_stage = _checked_stage(_display_stage(item))
    stage = _next_stage(current_stage) if action == "advance" else current_stage
    _require(views._record_revision_conflict({"updatedAt": data.get("revision")}, item, "商机"))
    if not data.get("revision"):
        raise BoardError("请重新打开商机后操作", 409)
    previous = _existing_fields(views.serialize_opportunity(item, request))
    fields = _draft_fields(request, stage, data.get("fields", {}), previous, item=item)
    if _duplicate_identity(stage, fields) == _duplicate_identity(current_stage, previous):
        return _write_existing(request, item, stage, fields)
    _lock_customer(fields)
    checked = _match_duplicates(request, stage, fields, exclude_id=item.pk)
    if checked["level"] == "self" and not constant_time_compare(
        views._str(data, "duplicateConfirmation"), checked["signature"],
    ):
        return JsonResponse({**checked, "error": "同一年度已有相同终端用户的商机，请确认后保存"}, status=409)
    if checked["level"] != "cross":
        return _write_existing(request, item, stage, fields)
    _validate_quotation_changes(item, stage, fields)
    if draft is None:
        draft = CrmOpportunityBoardDraft(id=views._id("opp-draft"), created_by=_actor_id(request), source_opportunity=item)
    elif draft.source_updated_at != item.updated_at or _draft_expired(draft):
        draft.duplicate_reviews.filter(superseded_at__isnull=True).update(superseded_at=timezone.now())
        draft.duplicate_deadline_at = None
    draft.source_updated_at = item.updated_at
    draft.stage = stage
    draft.fields = {**fields, "boardOriginStage": current_stage}
    draft.customer_id = fields.get("customerId") or None
    draft.project_year = checked["period"]
    draft.revision += 1
    try:
        with transaction.atomic():
            draft.save()
    except IntegrityError:
        if CrmOpportunityBoardDraft.objects.filter(
            source_opportunity=item, created_by=_actor_id(request), deleted_at__isnull=True, promoted_at__isnull=True,
        ).exists():
            raise BoardError("商机已有待确认草稿，请重新打开", 409) from None
        raise
    _track_review(draft, checked)
    draft.save(update_fields=["duplicate_deadline_at", "updated_at"])
    _audit(request, draft, "saveDraft", "暂存待确认商机变更")
    return JsonResponse({"draft": _draft_view(request, draft, checked), "duplicatePending": True})


@csrf_exempt
@require_http_methods(["GET", "POST", "PUT"])
def opportunity_quick_cards(request):
    denied = _access(request)
    if denied is not None:
        return denied
    try:
        if request.method == "GET":
            item_id = request.GET.get("opportunityId")
            if item_id:
                item = _opportunity_record(request, item_id)
                stage = _display_stage(item)
                serialized = views.serialize_opportunity(item, request)
                fields = _existing_fields(serialized)
                quotation = _quotation(item)
                if stage == "中标待签":
                    initial_stage = item.promoted_board_drafts.filter(source_updated_at__isnull=True).order_by("promoted_at").values_list("fields__boardOriginStage", flat=True).first()
                    fields["boardOriginStage"] = initial_stage or ""
                return JsonResponse({
                    "item": serialized, "fields": fields, "stage": stage,
                    **quotation,
                    "creatorName": Employee.objects.filter(pk=item.created_by).values_list("name", flat=True).first() or "",
                    "phaseMissing": _missing(
                        stage, fields, has_quotation=quotation["hasQuotation"], quoted_amount=quotation.get("quotedAmount"),
                        has_dealer=stage in ("标前准备", "挂网投标", "中标待签") and item.integrators.exclude(name="").exists(),
                    ),
                    "revision": item.updated_at.isoformat(),
                })
            draft_id = request.GET.get("id")
            if draft_id:
                return JsonResponse({"draft": _draft_view(request, _get_draft(request, draft_id))})
            drafts = CrmOpportunityBoardDraft.objects.filter(
                created_by=_actor_id(request), deleted_at__isnull=True, promoted_at__isnull=True,
            ).exclude(stage__in=CONTRACT_DRAFT_STAGES).order_by("-created_at", "id")
            return JsonResponse({
                "canCreate": True, "stages": STAGES,
                "drafts": [_draft_view(request, draft) for draft in drafts if not _draft_expired(draft)],
            })
        data = views._body(request)
        action = data.get("action")
        with transaction.atomic():
            if action == "advance" or (action == "save" and data.get("opportunityId")):
                return _edit_existing(request, data, action)
            if action in ("createDraft", "saveDraft", "advanceDraft", "deleteDraft", "save"):
                return _save_draft(request, data, action)
            raise BoardError("商机草稿操作不支持")
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=getattr(error, "status", 400))


@csrf_exempt
@require_http_methods(["GET", "POST", "PUT"])
def opportunity_duplicates(request):
    denied = _access(request)
    if denied is not None:
        return denied
    try:
        if request.method == "GET":
            rows = CrmOpportunityDuplicateReview.objects.select_related("draft")
            request_id = request.GET.get("id")
            actor_id = _actor_id(request)
            if request_id:
                item = rows.filter(pk=request_id).first()
                if item is None or not (item.draft.created_by == actor_id or item.reviewer_user_id == actor_id or _can_review(request, item)):
                    raise BoardError("重复确认申请不存在", 404)
                return JsonResponse({"item": _request_view(request, item)})
            view = request.GET.get("view", "submitted")
            if view == "submitted":
                matching = rows.filter(draft__created_by=actor_id)
            elif view == "pending":
                matching = [
                    item for item in rows.filter(status="pending", superseded_at__isnull=True, deadline_at__gt=timezone.now())
                    if not item.draft.deleted_at and _can_review(request, item)
                ]
            elif view == "reviewed":
                matching = rows.filter(reviewer_user_id=actor_id)
            else:
                raise BoardError("审批列表类型无效")
            return JsonResponse({"items": [_request_view(request, item) for item in matching]})

        data = views._body(request)
        action = data.get("action")
        if action == "check":
            draft_id = views._str(data, "draftId")
            draft = _get_draft(request, draft_id, include_contracts=True) if draft_id else None
            if draft and draft.stage == DIRECT_CONTRACT_STAGE:
                from .workbench_direct_contracts import duplicate_payload

                return JsonResponse(duplicate_payload(request, draft))
            if draft and draft.stage == HISTORICAL_STAGE:
                from . import workbench_historical

                _require(workbench_historical._access(request))
                request_id = workbench_historical._request_id(draft.fields["requestId"])
                fields = workbench_historical._project_fields(request, draft, request_id, data.get("fields", {}))
                checked = _match_duplicates(request, draft.stage, fields, draft=draft)
                return JsonResponse({**checked, "review": _review_state(draft, checked)})
            opportunity_id = views._str(data, "opportunityId")
            item = _draft_source(request, draft) if draft else _editable_opportunity(request, opportunity_id) if opportunity_id else None
            previous = _existing_fields(views.serialize_opportunity(item, request)) if item else None
            stage = draft.stage if draft else _checked_stage(_display_stage(item) if item else data.get("stage"))
            if (draft or item) and data.get("stage", stage) != stage:
                raise BoardError("商机阶段已更新，请重新打开", 409)
            target_stage = data.get("targetStage")
            if target_stage is not None:
                if not (draft or item) or (draft and draft.source_updated_at) or target_stage != _next_stage(stage):
                    raise BoardError("商机只能推进到相邻下一阶段")
                stage = target_stage
            fields = _draft_fields(request, stage, data.get("fields", {}), draft.fields if draft else previous, item=item)
            if previous and not draft and _duplicate_identity(stage, fields) == _duplicate_identity(_display_stage(item), previous):
                return JsonResponse({"level": "none", "matches": [], "matchCount": 0, "review": None})
            checked = _match_duplicates(request, stage, fields, draft=draft, exclude_id=item.pk if item else "")
            return JsonResponse({**checked, "review": _review_state(draft, checked)})
        with transaction.atomic():
            if action == "confirm":
                from .workbench_direct_contracts import confirm_duplicate

                draft = _get_draft(request, views._str(data, "draftId"), lock=True, include_contracts=True)
                _revision(draft, data.get("revision"))
                return JsonResponse({"duplicate": confirm_duplicate(request, draft, views._str(data, "signature"))})
            if action == "submit":
                return _submit_review(request, data)
            if action == "review":
                return _decide_review(request, data)
            raise BoardError("重复确认操作不支持")
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=getattr(error, "status", 400))
