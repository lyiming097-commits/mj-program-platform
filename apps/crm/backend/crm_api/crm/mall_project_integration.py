from __future__ import annotations

import json
import uuid
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from ..auth.service_auth import InternalServiceAuthError, validate_internal_service_request
from ..models import CrmCustomer, CrmCustomerNameKey, CrmHistoryLog, CrmOpportunity, Employee
from .views import (
    _bump_customer_list_cache_version,
    _bump_opportunity_list_cache_version,
    _find_duplicate_customer_by_name,
    _normalize_customer_name_for_dedupe,
    _replace_customer_name_key,
    _sync_customer_derived_metrics,
    _resolve_customer_category_fields,
    _validate_customer_category_required,
)
from .special_prices import active_quote


ALLOWED_SERVICES = {"maijie-mall-backend"}
MALL_STAGE_MAP = {
    "new": "在跟线索",
    "following": "在跟线索",
    "confirmed": "确认商机",
    "solution_design": "方案渗透",
    "bidding": "挂网投标",
    "bid_won": "中标待签",
    "contract_signed": "已签合同",
}
ORDER_TYPE_MAP = {
    "产品业务": "产品销售",
    "产品订单": "产品销售",
    "集成业务": "项目销售",
    "集成订单": "项目销售",
}


def _error(message, status, code):
    return JsonResponse({"ok": False, "error": message, "code": code}, status=status)


def _body(request):
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _text(payload, key, maximum=0):
    value = str(payload.get(key) or "").strip()
    return value[:maximum] if maximum else value


def _decimal(payload, key):
    value = payload.get(key)
    if value in (None, ""):
        return Decimal("0")
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0")


def _integer(payload, key, minimum=0, maximum=100):
    try:
        value = int(payload.get(key))
    except (TypeError, ValueError):
        return minimum
    return max(minimum, min(value, maximum))


def _unique_strings(values):
    result = []
    seen = set()
    for raw_value in values if isinstance(values, list) else []:
        value = str(raw_value or "").strip()
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _employee_name(user_id, fallback):
    employee = Employee.objects.filter(
        user_id=user_id,
        status=Employee.STATUS_ACTIVE,
        account_status=Employee.ACCOUNT_ENABLED,
    ).only("name").first()
    return str(getattr(employee, "name", "") or fallback or user_id).strip()


def _customer_for_project(customer_name, owner_user_id, owner_name, creator_user_id, creator_name, category_payload=None):
    duplicate = _find_duplicate_customer_by_name(customer_name)
    if duplicate is not None:
        return CrmCustomer.objects.filter(
            customer_id=duplicate.customer_id,
            deleted_at__isnull=True,
        ).first()

    normalized_name = _normalize_customer_name_for_dedupe(customer_name)
    if not normalized_name:
        raise ValueError("客户名称不能为空")
    category_payload = category_payload if isinstance(category_payload, dict) else {}
    category_fields = _resolve_customer_category_fields(
        category_payload.get("categoryLevel1Id"), category_payload.get("categoryLevel2Id"),
        category_payload.get("categoryLevel1"), category_payload.get("categoryLevel2"),
    )
    customer = CrmCustomer(
        customer_id=f"cust-mall-{uuid.uuid4().hex[:24]}",
        name=customer_name,
        owner=owner_name,
        owner_user_id=owner_user_id,
        participants=[creator_name] if creator_name else [],
        participant_user_ids=[creator_user_id] if creator_user_id else [],
        created_by=creator_user_id,
        **category_fields,
    )
    category_error = _validate_customer_category_required(customer)
    if category_error is not None:
        raise ValueError(json.loads(category_error.content)["error"] + "；请先在CRM完善客户分类或提交customerCategory")
    try:
        with transaction.atomic():
            customer.save()
            _replace_customer_name_key(customer)
    except IntegrityError:
        name_key = CrmCustomerNameKey.objects.select_related("customer").filter(
            normalized_name=normalized_name,
            customer__deleted_at__isnull=True,
        ).first()
        if name_key is None:
            raise
        customer = name_key.customer
    return customer


@csrf_exempt
@require_http_methods(["PUT"])
def mall_project_item(request, opportunity_id):
    try:
        validate_internal_service_request(request, allowed_services=ALLOWED_SERVICES)
    except InternalServiceAuthError as exc:
        return _error(str(exc), exc.status_code, exc.code)

    payload = _body(request)
    if payload is None:
        return _error("请求数据格式错误", 400, "INVALID_REQUEST")

    normalized_id = str(opportunity_id or "").strip()[:64]
    name = _text(payload, "name", 255)
    customer_name = _text(payload, "customerName", 255)
    owner_user_id = _text(payload, "ownerUserId", 64)
    owner_name = _employee_name(owner_user_id, _text(payload, "ownerName", 128)) if owner_user_id else ""
    creator_user_id = _text(payload, "creatorUserId", 64)
    creator_name = _employee_name(creator_user_id, _text(payload, "creatorName", 128)) if creator_user_id else ""
    if not normalized_id or not name or not customer_name:
        return _error("项目标识、项目名称和客户名称不能为空", 422, "VALIDATION_ERROR")
    if not owner_user_id or not owner_name:
        return _error("负责人不能为空", 422, "OWNER_REQUIRED")

    participant_user_ids = _unique_strings(payload.get("participantUserIds"))
    participants = _unique_strings(payload.get("participants"))
    if creator_user_id and creator_user_id not in participant_user_ids:
        participant_user_ids.append(creator_user_id)
    if creator_name and creator_name not in participants:
        participants.append(creator_name)

    try:
        with transaction.atomic():
            customer = _customer_for_project(
                customer_name,
                owner_user_id,
                owner_name,
                creator_user_id,
                creator_name,
                payload.get("customerCategory"),
            )
            item = CrmOpportunity.objects.select_for_update().filter(
                opportunity_id=normalized_id,
            ).first()
            created = item is None
            if item is None:
                item = CrmOpportunity(opportunity_id=normalized_id)

            previous_customer_id = item.customer_id
            previous_owner_user_id = str(item.owner_user_id or "").strip()
            raw_stage = _text(payload, "stage", 64)
            previous_stage = str(item.stage or "").strip() if not created else ""
            item.name = name
            item.customer = customer
            item.customer_name = customer.name
            item.stage = MALL_STAGE_MAP.get(raw_stage, item.stage or "在跟线索")
            stage_changed = previous_stage != str(item.stage or "").strip()
            item.status = "失败/放弃" if raw_stage == "lost" else "进行中"
            item.owner_user_id = owner_user_id
            item.owner = owner_name
            item.participant_user_ids = participant_user_ids
            item.participants = participants
            item.amount = _decimal(payload, "expectedAmount")
            item.total_amount = _decimal(payload, "expectedAmount")
            if not active_quote(item.special_price_quote, item.our_amount):
                item.special_price_quote = {}
                item.our_amount = _decimal(payload, "ourAmount")
            item.probability = _integer(payload, "successRate")
            item.expected_close_date = _text(payload, "expectedCloseDate", 32)
            item.expected_completion_start_date = _text(payload, "projectStartDate", 16)
            item.expected_completion_end_date = _text(payload, "projectEndDate", 16)
            item.key_person = _text(payload, "keyContact", 255)
            item.purchase_need = _text(payload, "requirementDescription")
            item.overview = _text(payload, "projectOverview")
            item.can_participate = _text(payload, "ourProducts")
            item.competitor = _text(payload, "competitorInfo", 255)
            raw_order_type = _text(payload, "orderType", 64)
            item.order_type = ORDER_TYPE_MAP.get(raw_order_type, raw_order_type or "产品销售")
            item.source = "迈杰商城"
            item.deleted_at = None
            if not item.created_by:
                item.created_by = creator_user_id
            item.save()

            CrmHistoryLog.objects.create(
                module=CrmHistoryLog.MODULE_OPPORTUNITY,
                target_id=item.opportunity_id,
                target_name=item.name,
                action="create" if created else "update",
                summary="\n".join(filter(None, [
                    f"商城创建项目「{item.name}」，负责人：{item.owner}"
                    if created else
                    f"商城更新项目「{item.name}」，负责人：{item.owner}",
                    f"【商机阶段】{previous_stage or '-'} > {item.stage}" if stage_changed else "",
                ])),
                actor_user_id=creator_user_id,
                actor_name=creator_name,
            )
            _sync_customer_derived_metrics({previous_customer_id, item.customer_id})
            _bump_customer_list_cache_version()
            _bump_opportunity_list_cache_version()
    except (IntegrityError, ValueError) as exc:
        return _error(str(exc) or "CRM 项目保存失败", 409, "CRM_PROJECT_SAVE_FAILED")

    return JsonResponse({
        "ok": True,
        "created": created,
        "item": {
            "id": item.opportunity_id,
            "name": item.name,
            "customerId": item.customer_id,
            "customerName": item.customer_name,
            "ownerUserId": item.owner_user_id,
            "owner": item.owner,
            "participantUserIds": item.participant_user_ids,
        },
        "ownerChanged": previous_owner_user_id != owner_user_id,
    }, status=201 if created else 200)
