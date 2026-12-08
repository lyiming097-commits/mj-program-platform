from __future__ import annotations

import json
import socket
import urllib.error
import urllib.parse
import urllib.request
import uuid

from django.conf import settings


class CrmWritebackError(RuntimeError):
    def __init__(self, message, *, status=502, code="CRM_WRITEBACK_FAILED"):
        super().__init__(message)
        self.status = status
        self.code = code


def _writeback_settings():
    return getattr(settings, "CRM_PROJECT_WRITEBACK", {}) or {}


def _writeback_url(crm_opportunity_id):
    base_url = str(_writeback_settings().get("BASE_URL") or "").strip().rstrip("/")
    if not base_url:
        raise CrmWritebackError(
            "CRM 项目同步地址未配置",
            status=503,
            code="CRM_WRITEBACK_NOT_CONFIGURED",
        )
    quoted_id = urllib.parse.quote(str(crm_opportunity_id or "").strip(), safe="")
    return f"{base_url}/{quoted_id}"


def _headers():
    service_name = str(getattr(settings, "SERVICE_NAME", "maijie-mall-backend") or "").strip()
    secret = str(getattr(settings, "AUTH_SERVICE_INTROSPECTION_SECRET", "") or "").strip()
    if not service_name or not secret:
        raise CrmWritebackError(
            "商城内部服务凭据未配置",
            status=503,
            code="CRM_WRITEBACK_AUTH_NOT_CONFIGURED",
        )
    return {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "X-Internal-Service": service_name,
        "X-Internal-Auth-Secret": secret,
        "X-Request-Id": uuid.uuid4().hex,
    }


def _timeout_seconds():
    try:
        return max(float(_writeback_settings().get("TIMEOUT_SECONDS", 8)), 0.5)
    except (TypeError, ValueError):
        return 8.0


def _decode_payload(raw_body):
    try:
        payload = json.loads(raw_body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CrmWritebackError("CRM 返回了无效的项目同步结果") from exc
    if not isinstance(payload, dict):
        raise CrmWritebackError("CRM 返回了无效的项目同步结果")
    return payload


def _date_text(value):
    return value.isoformat() if value else ""


def build_crm_project_payload(opportunity):
    creator = opportunity.created_by
    owner = opportunity.owner
    participant_user_ids = [
        str(value or "").strip()
        for value in (opportunity.participants or [])
        if str(value or "").strip()
    ]
    participant_names = [
        str(value or "").strip()
        for value in (opportunity.participant_names or [])
        if str(value or "").strip()
    ]
    creator_user_id = str(getattr(creator, "auth_user_id", "") or "").strip()
    creator_name = str(getattr(creator, "name", "") or "").strip()
    if creator_user_id and creator_user_id not in participant_user_ids:
        participant_user_ids.append(creator_user_id)
    if creator_name and creator_name not in participant_names:
        participant_names.append(creator_name)
    return {
        "mallProjectId": opportunity.id,
        "name": opportunity.name,
        "customerName": opportunity.customer_name,
        "stage": opportunity.stage,
        "status": opportunity.crm_status,
        "orderType": opportunity.order_type,
        "ownerUserId": str(getattr(owner, "auth_user_id", "") or "").strip(),
        "ownerName": str(getattr(owner, "name", "") or "").strip(),
        "creatorUserId": creator_user_id,
        "creatorName": creator_name,
        "participantUserIds": participant_user_ids,
        "participants": participant_names,
        "expectedAmount": str(opportunity.expected_amount) if opportunity.expected_amount is not None else "",
        "ourAmount": str(opportunity.our_amount) if opportunity.our_amount is not None else "",
        "successRate": opportunity.success_rate,
        "expectedCloseDate": _date_text(opportunity.expected_close_date),
        "projectStartDate": _date_text(opportunity.project_start_date),
        "projectEndDate": _date_text(opportunity.project_end_date),
        "keyContact": opportunity.key_contact,
        "requirementDescription": opportunity.requirement_description,
        "projectOverview": opportunity.project_overview,
        "ourProducts": opportunity.our_products,
        "competitorInfo": opportunity.competitor_info,
        "dealerInfo": opportunity.dealer_info,
    }


def sync_opportunity_to_crm(opportunity):
    crm_opportunity_id = str(opportunity.linked_crm_opportunity_id or "").strip()
    if not crm_opportunity_id:
        raise CrmWritebackError("商城项目缺少 CRM 关联标识", status=422, code="CRM_LINK_REQUIRED")
    payload = build_crm_project_payload(opportunity)
    source_request = urllib.request.Request(
        _writeback_url(crm_opportunity_id),
        data=json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        method="PUT",
        headers=_headers(),
    )
    try:
        with urllib.request.urlopen(source_request, timeout=_timeout_seconds()) as response:
            response_payload = _decode_payload(response.read())
    except urllib.error.HTTPError as exc:
        try:
            error_payload = _decode_payload(exc.read())
        except CrmWritebackError:
            error_payload = {}
        message = str(error_payload.get("error") or error_payload.get("message") or f"CRM 项目同步失败（{exc.code}）")
        code = str(error_payload.get("code") or "CRM_WRITEBACK_FAILED")
        raise CrmWritebackError(message, status=exc.code, code=code) from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
        raise CrmWritebackError("CRM 服务暂时不可用", status=503, code="CRM_WRITEBACK_UNAVAILABLE") from exc
    if response_payload.get("ok") is not True:
        raise CrmWritebackError(str(response_payload.get("error") or "CRM 项目同步失败"))
    return response_payload
