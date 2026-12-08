from __future__ import annotations

import http.client
import json
import os
import socket
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone

from .services.crm_customers import customer_reference_ids


class CrmProjectClientError(Exception):
    def __init__(self, message: str, status_code: int = 503, code: str = "CRM_SERVICE_ERROR"):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


class CrmProjectClientPayload(dict):
    """JSON payload that retains the upstream HTTP status for proxy views."""

    def __init__(self, payload: dict, *, status_code: int = 200):
        super().__init__(payload)
        self.status_code = status_code


def _base_url() -> str:
    return os.getenv(
        "CRM_INTERNAL_URL",
        "http://crm-backend:8000/api/crm",
    ).strip().rstrip("/")


def _timeout_seconds() -> float:
    try:
        return max(float(os.getenv("CRM_INTERNAL_TIMEOUT_SECONDS", "5").strip()), 0.5)
    except ValueError:
        return 5.0


def _error_message(raw_body: bytes) -> str:
    try:
        payload = json.loads(raw_body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return ""
    if not isinstance(payload, dict):
        return ""
    return str(payload.get("error") or payload.get("message") or "").strip()


def _error_code(raw_body: bytes) -> str:
    try:
        payload = json.loads(raw_body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return ""
    if not isinstance(payload, dict):
        return ""
    return str(payload.get("code") or "").strip()


def _internal_secret(*, required: bool = False) -> str:
    secret = os.getenv("AUTH_SERVICE_INTROSPECTION_SECRET", "").strip()
    if required and not secret:
        raise CrmProjectClientError(
            "商务管理系统内部服务凭据未配置",
            503,
            "CRM_INTERNAL_CREDENTIALS_MISSING",
        )
    return secret


def _request_raw(
    path: str,
    token: str,
    *,
    method: str = "GET",
    payload: dict | None = None,
    raw_body=None,
    content_type: str = "",
    content_length: str = "",
    require_internal_auth: bool = False,
    request_id: str = "",
    raise_http_errors: bool = True,
    allow_missing_token: bool = False,
    max_response_bytes: int | None = None,
    timeout_seconds: float | None = None,
) -> dict:
    if not token and not allow_missing_token:
        raise CrmProjectClientError("CRM项目核验缺少登录凭证", 401, "MISSING_AUTH_TOKEN")
    secret = _internal_secret(required=require_internal_auth)
    headers = {
        "Accept": "application/json",
        "X-Internal-Service": os.getenv("SERVICE_NAME", "production-order-new-backend").strip() or "production-order-new-backend",
        "X-Request-Id": str(request_id or "").strip()[:64] or uuid.uuid4().hex,
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if secret:
        headers["X-Internal-Auth-Secret"] = secret
    if payload is not None and raw_body is not None:
        raise ValueError("payload and raw_body cannot be used together")
    request_body = raw_body
    if payload is not None:
        request_body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    elif raw_body is not None and content_type:
        headers["Content-Type"] = str(content_type).strip()
    if raw_body is not None and str(content_length or "").strip():
        headers["Content-Length"] = str(content_length).strip()
    request = urllib.request.Request(
        f"{_base_url()}/{path.lstrip('/')}",
        data=request_body,
        method=method,
        headers=headers,
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds if timeout_seconds is not None else _timeout_seconds()) as response:
            if max_response_bytes is None:
                body = response.read()
            else:
                declared_length = str(response.headers.get("Content-Length") or "").strip()
                try:
                    declared_size = int(declared_length) if declared_length else 0
                except ValueError as exc:
                    raise CrmProjectClientError(
                        "CRM附件响应长度无效",
                        503,
                        "CRM_ATTACHMENT_INVALID_RESPONSE",
                    ) from exc
                if declared_size < 0 or declared_size > max_response_bytes:
                    raise CrmProjectClientError(
                        "CRM附件超过允许大小",
                        422,
                        "CRM_ATTACHMENT_TOO_LARGE",
                    )
                body = response.read(max_response_bytes + 1)
                if len(body) > max_response_bytes:
                    raise CrmProjectClientError(
                        "CRM附件超过允许大小",
                        422,
                        "CRM_ATTACHMENT_TOO_LARGE",
                    )
            return {
                "body": body,
                "contentType": str(response.headers.get("Content-Type") or "application/octet-stream"),
                "contentDisposition": str(response.headers.get("Content-Disposition") or ""),
                "contentLength": str(response.headers.get("Content-Length") or ""),
                "cacheControl": str(response.headers.get("Cache-Control") or ""),
                "xContentTypeOptions": str(response.headers.get("X-Content-Type-Options") or ""),
                "statusCode": int(getattr(response, "status", 200) or 200),
            }
    except urllib.error.HTTPError as exc:
        raw_body = exc.read()
        if not raise_http_errors:
            return {
                "body": raw_body,
                "contentType": str(exc.headers.get("Content-Type") or "application/octet-stream"),
                "contentDisposition": str(exc.headers.get("Content-Disposition") or ""),
                "contentLength": str(exc.headers.get("Content-Length") or ""),
                "cacheControl": str(exc.headers.get("Cache-Control") or ""),
                "xContentTypeOptions": str(exc.headers.get("X-Content-Type-Options") or ""),
                "statusCode": int(exc.code or 502),
            }
        message = _error_message(raw_body)
        code = _error_code(raw_body) or "CRM_SERVICE_REJECTED"
        status_code = exc.code if exc.code in {400, 401, 403, 404, 409, 422} else 503
        raise CrmProjectClientError(
            message or "CRM项目接口拒绝了请求",
            status_code,
            code,
        ) from exc
    except (
        urllib.error.URLError,
        http.client.HTTPException,
        ConnectionError,
        OSError,
        socket.timeout,
        TimeoutError,
    ) as exc:
        raise CrmProjectClientError(
            "CRM项目服务暂不可用",
            503,
            "CRM_SERVICE_UNAVAILABLE",
        ) from exc


def _request_json(
    path: str,
    token: str,
    *,
    method: str = "GET",
    payload: dict | None = None,
    require_internal_auth: bool = False,
    request_id: str = "",
    allow_missing_token: bool = False,
) -> dict:
    response = _request_raw(
        path,
        token,
        method=method,
        payload=payload,
        require_internal_auth=require_internal_auth,
        request_id=request_id,
        allow_missing_token=allow_missing_token,
    )
    try:
        parsed = json.loads(response["body"].decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CrmProjectClientError(
            "CRM项目接口返回格式错误",
            503,
            "CRM_INVALID_RESPONSE",
        ) from exc
    if not isinstance(parsed, dict):
        raise CrmProjectClientError(
            "CRM项目接口返回格式错误",
            503,
            "CRM_INVALID_RESPONSE",
        )
    return CrmProjectClientPayload(
        parsed,
        status_code=int(response.get("statusCode") or 200),
    )


def _get(path: str, token: str) -> dict:
    return _request_json(path, token)


def proxy_crm_parity_request(
    resource: str,
    token: str,
    *,
    method: str,
    query_string: str = "",
    raw_body=None,
    content_type: str = "",
    content_length: str = "",
    request_id: str = "",
    timeout_seconds: float | None = None,
) -> dict:
    suffix = f"?{query_string}" if str(query_string or "").strip() else ""
    # Excel exports read all visible opportunities; align their wait budget
    # with the read-only frontend.
    aggregate_read = method == "GET" and resource == "opportunities/export"
    return _request_raw(
        f"integrations/production-order/parity/{resource}{suffix}",
        token,
        method=method,
        raw_body=raw_body,
        content_type=content_type,
        content_length=content_length,
        require_internal_auth=True,
        request_id=request_id,
        raise_http_errors=False,
        timeout_seconds=timeout_seconds if timeout_seconds is not None else max(60.0, _timeout_seconds()) if aggregate_read else None,
    )


def list_crm_contracts(params: dict, token: str, *, request_id: str = "") -> dict:
    query = urllib.parse.urlencode({
        key: value
        for key, value in (params or {}).items()
        if value is not None and value != ""
    })
    suffix = f"?{query}" if query else ""
    return _request_json(
        f"integrations/production-order/contracts{suffix}",
        token,
        require_internal_auth=True,
        request_id=request_id,
    )


def export_crm_sales_records(*, include_fixtures: bool = False, request_id: str = "") -> dict:
    """Fetch the service-authenticated CRM handoff snapshot.

    Unlike browser-scoped CRM reads, this endpoint intentionally has no user
    bearer token. The CRM service validates the internal service identity and
    returns a complete, deterministic export for the one-time/local cutover.
    """
    query = urllib.parse.urlencode({
        "schemaVersion": "1",
        "includeFixtures": "1" if include_fixtures else "0",
    })
    return _request_json(
        f"integrations/production-order/export?{query}",
        "",
        require_internal_auth=True,
        request_id=request_id,
        allow_missing_token=True,
    )


def download_crm_sales_attachment(
    *,
    owner_type: str,
    owner_id: str,
    attachment_id: str,
    request_id: str = "",
    expected_size: int = 0,
) -> dict:
    """Download one opaque, service-authenticated CRM sales attachment."""
    query = urllib.parse.urlencode({
        "ownerType": str(owner_type or "").strip(),
        "ownerId": str(owner_id or "").strip(),
        "attachmentId": str(attachment_id or "").strip(),
    })
    maximum = 10 * 1024 * 1024
    response = _request_raw(
        f"integrations/production-order/attachments/download?{query}",
        "",
        require_internal_auth=True,
        request_id=request_id,
        allow_missing_token=True,
        max_response_bytes=maximum,
    )
    body = response.get("body")
    if not isinstance(body, bytes) or not body:
        raise CrmProjectClientError(
            "CRM附件内容为空",
            503,
            "CRM_ATTACHMENT_INVALID_RESPONSE",
        )
    try:
        declared_size = int(str(response.get("contentLength") or "0").strip() or "0")
    except ValueError as exc:
        raise CrmProjectClientError(
            "CRM附件响应长度无效",
            503,
            "CRM_ATTACHMENT_INVALID_RESPONSE",
        ) from exc
    expected = max(0, int(expected_size or 0))
    if declared_size and declared_size != len(body):
        raise CrmProjectClientError(
            "CRM附件响应长度不一致",
            503,
            "CRM_ATTACHMENT_SIZE_MISMATCH",
        )
    if expected and expected != len(body):
        raise CrmProjectClientError(
            "CRM附件大小与导出元数据不一致",
            503,
            "CRM_ATTACHMENT_SIZE_MISMATCH",
        )
    return response


def _customer_response_for_order_forms(response: dict) -> dict:
    """Adapt CRM's single name to existing order forms; CRM stores only name."""
    def adapt(item):
        if not isinstance(item, dict) or "name" not in item:
            return item
        return {**item, "fullName": item["name"], "shortName": item["name"]}

    result = CrmProjectClientPayload(response, status_code=getattr(response, "status_code", 200))
    if "item" in result:
        result["item"] = adapt(result["item"])
    if isinstance(result.get("items"), list):
        result["items"] = [adapt(row) for row in result["items"]]
    return result


def list_crm_customers(params: dict, token: str, *, request_id: str = "") -> dict:
    query = urllib.parse.urlencode({
        key: value
        for key, value in (params or {}).items()
        if value is not None and value != ""
    })
    suffix = f"?{query}" if query else ""
    return _customer_response_for_order_forms(_request_json(
        f"integrations/production-order/customers{suffix}",
        token,
        require_internal_auth=True,
        request_id=request_id,
    ))


def get_crm_customer(customer_id: str, token: str, *, request_id: str = "") -> dict:
    return _customer_response_for_order_forms(_request_json(
        f"integrations/production-order/customers/{urllib.parse.quote(str(customer_id), safe='')}",
        token,
        require_internal_auth=True,
        request_id=request_id,
    ))


def update_crm_customer(
    customer_id: str,
    payload: dict,
    token: str,
    *,
    request_id: str = "",
) -> dict:
    payload = dict(payload)
    if "fullName" in payload:
        payload["name"] = payload.pop("fullName")
    payload.pop("shortName", None)
    return _customer_response_for_order_forms(_request_json(
        f"integrations/production-order/customers/{urllib.parse.quote(str(customer_id), safe='')}",
        token,
        method="POST",
        payload=payload,
        require_internal_auth=True,
        request_id=request_id,
    ))


def _customer_snapshot(item: dict, *, snapshot_at: str = "") -> dict:
    """Keep a stable, JSON-safe subset of the CRM customer response."""
    if not isinstance(item, dict):
        return {}
    customer_id = _text(item.get("id") or item.get("customerId"))
    snapshot = {
        "source": "crm",
        "id": customer_id,
        "customerId": customer_id,
    }
    for key in (
        "name", "shortName", "fullName", "taxNumber", "bankName", "bankAccount",
        "businessAddress", "businessPhone", "industry", "categoryLevel1",
        "categoryLevel2", "province", "city", "address", "contact", "phone",
        "level", "remark", "owner", "ownerUserId", "department", "departmentId",
    ):
        value = _text(item.get(key))
        if value:
            snapshot[key] = value[:512]
    snapshot["snapshotAt"] = snapshot_at or datetime.now(timezone.utc).isoformat()
    return snapshot


def _authoritative_customer_snapshot(
    customer_id: str,
    token: str,
    *,
    request_id: str = "",
    snapshot_at: str = "",
) -> tuple[str, dict]:
    response = get_crm_customer(customer_id, token, request_id=request_id)
    item = response.get("item") if isinstance(response, dict) else None
    if not isinstance(item, dict):
        # Some older CRM deployments return the customer object directly.
        item = response if isinstance(response, dict) and response.get("id") else None
    if not isinstance(item, dict) or _text(item.get("id") or item.get("customerId")) != customer_id:
        raise CrmProjectClientError(
            "CRM客户不存在或当前账号无权查看",
            404,
            "CRM_CUSTOMER_NOT_FOUND",
        )
    name = _text(item.get("name") or item.get("fullName") or item.get("shortName"))
    if not name:
        raise CrmProjectClientError(
            "CRM客户资料缺少客户名称",
            503,
            "CRM_CUSTOMER_INVALID",
        )
    return name, _customer_snapshot(item, snapshot_at=snapshot_at)


def _install_authoritative_customer(payload: dict, name: str, snapshot: dict) -> dict:
    """Replace every persisted customer copy with the CRM-authoritative snapshot."""
    customer_id = _text(snapshot.get("id") or snapshot.get("customerId"))
    result = dict(payload or {})
    result["crmCustomerId"] = customer_id
    result["crmCustomerSnapshot"] = dict(snapshot)
    result["customer"] = name
    result["customerName"] = name
    if "crmCustomer" in result:
        result["crmCustomer"] = dict(snapshot)
    if "crm_customer_id" in result:
        result["crm_customer_id"] = customer_id
    for key in ("crm_customer_snapshot", "crm_customer"):
        if key in result:
            result[key] = dict(snapshot)

    extra = result.get("extra") if isinstance(result.get("extra"), dict) else {}
    extra = dict(extra)
    extra["crmCustomerId"] = customer_id
    extra["crmCustomerSnapshot"] = dict(snapshot)
    extra["crmCustomer"] = dict(snapshot)
    if "crm_customer_id" in extra:
        extra["crm_customer_id"] = customer_id
    for key in ("crm_customer_snapshot", "crm_customer"):
        if key in extra:
            extra[key] = dict(snapshot)
    result["extra"] = extra

    if isinstance(result.get("contractDraft"), dict):
        draft = dict(result["contractDraft"])
        draft["crmCustomerId"] = customer_id
        draft["crmCustomerSnapshot"] = dict(snapshot)
        draft["customerName"] = name
        if "crmCustomer" in draft:
            draft["crmCustomer"] = dict(snapshot)
        if "crm_customer_id" in draft:
            draft["crm_customer_id"] = customer_id
        for key in ("crm_customer_snapshot", "crm_customer"):
            if key in draft:
                draft[key] = dict(snapshot)
        result["contractDraft"] = draft
    return result


def _submitted_customer_reference(payload: dict) -> tuple[str, dict]:
    """Read customer aliases without letting an empty field hide a valid one.

    Older clients used ``crmCustomer`` while the current contract uses
    ``crmCustomerSnapshot``. During migrations both fields can be present, and
    some payloads place the block under ``extra`` or use snake_case aliases;
    conflicting IDs must be rejected instead of silently choosing one.
    """
    payload = payload if isinstance(payload, dict) else {}
    extra = payload.get("extra") if isinstance(payload.get("extra"), dict) else {}
    snapshots = [
        value
        for key in ("crmCustomerSnapshot", "crm_customer_snapshot")
        for value in (payload.get(key), extra.get(key))
        if isinstance(value, dict)
    ]
    nested_values = [
        value
        for key in ("crmCustomer", "crm_customer")
        for value in (payload.get(key), extra.get(key))
        if isinstance(value, dict)
    ]
    ids = [
        _text(value)
        for value in (
            payload.get("crmCustomerId"),
            payload.get("crm_customer_id"),
            extra.get("crmCustomerId"),
            extra.get("crm_customer_id"),
        )
        if _text(value)
    ]
    for candidate in (*snapshots, *nested_values):
        ids.extend(customer_reference_ids(candidate))
    if ids and any(value != ids[0] for value in ids[1:]):
        raise CrmProjectClientError("CRM客户引用不一致", 409, "CRM_CUSTOMER_MISMATCH")
    customer_id = ids[0] if ids else ""
    # Prefer the current snapshot when it carries the identity.  Otherwise use
    # the legacy nested object; an empty snapshot should not shadow it.
    submitted = next(
        (
            value
            for value in snapshots
            if customer_reference_ids(value)
        ),
        next(
            (
                value
                for value in nested_values
                if customer_reference_ids(value)
            ),
            next((value for value in (*snapshots, *nested_values) if value), {}),
        ),
    )
    return customer_id, submitted


def verify_crm_customer_payload(payload: dict, token: str, *, request_id: str = "") -> dict:
    """Resolve a submitted CRM customer id through CRM before persistence.

    A browser may submit a stale name or edited snapshot, so the backend must
    fetch the current CRM record and overwrite both the display name and the
    snapshot with CRM-authoritative values.
    """
    customer_id, _submitted_snapshot = _submitted_customer_reference(payload)
    if not customer_id:
        raise CrmProjectClientError("请选择CRM客户", 400, "CRM_CUSTOMER_REQUIRED")
    name, snapshot = _authoritative_customer_snapshot(
        customer_id,
        token,
        request_id=request_id,
    )
    return _install_authoritative_customer(payload, name, snapshot)


def list_crm_company_entities(params: dict | None, token: str, *, request_id: str = "") -> dict:
    query = urllib.parse.urlencode({
        key: value
        for key, value in (params or {}).items()
        if value is not None and value != ""
    })
    suffix = f"?{query}" if query else ""
    return _request_json(
        f"integrations/production-order/company-entities{suffix}",
        token,
        require_internal_auth=True,
        request_id=request_id,
    )


def get_crm_company_entity(entity_id: int | str, token: str, *, request_id: str = "") -> dict:
    return _request_json(
        "integrations/production-order/company-entities/"
        f"{urllib.parse.quote(str(entity_id), safe='')}",
        token,
        require_internal_auth=True,
        request_id=request_id,
    )


def _company_entity_snapshot(item: dict, *, snapshot_at: str = "") -> dict:
    """Keep the authoritative seller identity used by a finance record."""
    if not isinstance(item, dict):
        return {}
    entity_id = _text(item.get("id") or item.get("companyEntityId") or item.get("entityId"))
    snapshot = {
        "source": "crm",
        "id": entity_id,
        "companyEntityId": entity_id,
    }
    for key in (
        "companyName", "fullName", "category", "taxNumber", "bankName",
        "bankAccount", "address", "phone", "status", "remark",
    ):
        value = _text(item.get(key))
        if value:
            snapshot[key] = value[:512]
    if not snapshot.get("companyName") and snapshot.get("fullName"):
        snapshot["companyName"] = snapshot["fullName"]
    snapshot["snapshotAt"] = snapshot_at or datetime.now(timezone.utc).isoformat()
    return snapshot


def verify_crm_company_entity_payload(
    payload: dict,
    token: str,
    *,
    request_id: str = "",
    required: bool = False,
) -> dict:
    """Replace browser-supplied seller data with CRM's current record."""
    result = dict(payload or {})
    submitted_snapshot = result.get("companyEntitySnapshot")
    submitted_snapshot = submitted_snapshot if isinstance(submitted_snapshot, dict) else {}
    identifiers = [
        _text(value)
        for value in (
            result.get("companyEntityId"),
            result.get("company_entity_id"),
            submitted_snapshot.get("id"),
            submitted_snapshot.get("companyEntityId"),
            submitted_snapshot.get("entityId"),
        )
        if _text(value)
    ]
    if identifiers and any(value != identifiers[0] for value in identifiers[1:]):
        raise CrmProjectClientError(
            "CRM我司主体引用不一致",
            409,
            "CRM_COMPANY_ENTITY_MISMATCH",
        )
    entity_id = identifiers[0] if identifiers else ""
    if not entity_id:
        if required:
            raise CrmProjectClientError(
                "请选择CRM我司主体",
                400,
                "CRM_COMPANY_ENTITY_REQUIRED",
            )
        result.pop("companyEntitySnapshot", None)
        return result
    if not entity_id.isdigit() or int(entity_id) <= 0:
        raise CrmProjectClientError(
            "CRM我司主体编号不正确",
            400,
            "CRM_COMPANY_ENTITY_INVALID",
        )

    response = get_crm_company_entity(entity_id, token, request_id=request_id)
    entity = response.get("item") if isinstance(response, dict) else None
    if not isinstance(entity, dict) and isinstance(response, dict):
        entity = response if response.get("id") else None
    if not isinstance(entity, dict) or _text(
        entity.get("id") or entity.get("companyEntityId") or entity.get("entityId")
    ) != entity_id:
        raise CrmProjectClientError(
            "CRM我司主体不存在或当前用户无权查看",
            404,
            "CRM_COMPANY_ENTITY_NOT_FOUND",
        )
    snapshot = _company_entity_snapshot(entity)
    company_name = _text(snapshot.get("companyName") or snapshot.get("fullName"))
    if not company_name:
        raise CrmProjectClientError(
            "CRM我司主体资料缺少主体名称",
            503,
            "CRM_COMPANY_ENTITY_INVALID",
        )
    result["companyEntityId"] = entity_id
    result["companyEntitySnapshot"] = snapshot
    result["companyName"] = company_name
    return result


def _verified_crm_signing_unit_draft(payload: dict, token: str, *, snapshot_at: str) -> dict | None:
    """Replace a CRM order's submitted seller data with CRM's authoritative entity."""
    draft = payload.get("contractDraft")
    if not isinstance(draft, dict):
        return None

    contract_type = _text(draft.get("contractType") or "standard").lower()
    if contract_type in {"nonstandard", "非标", "非标合同"}:
        return dict(draft)

    entity_id = _text(draft.get("crmCompanyEntityId"))
    if not entity_id:
        raise CrmProjectClientError(
            "请选择CRM我司主体",
            400,
            "CRM_COMPANY_ENTITY_REQUIRED",
        )
    if not entity_id.isdigit() or int(entity_id) <= 0:
        raise CrmProjectClientError(
            "CRM我司主体编号不正确",
            400,
            "CRM_COMPANY_ENTITY_INVALID",
        )

    response = get_crm_company_entity(entity_id, token)
    entity = response.get("item") if isinstance(response, dict) else None
    if not isinstance(entity, dict) and isinstance(response, dict):
        entity = response if response.get("id") else None
    if not isinstance(entity, dict) or _text(entity.get("id")) != entity_id:
        raise CrmProjectClientError(
            "CRM我司主体不存在或当前用户无权查看",
            404,
            "CRM_COMPANY_ENTITY_NOT_FOUND",
        )

    fields = {
        "companyName": _text(entity.get("companyName")),
        "category": _text(entity.get("category")),
        "taxNumber": _text(entity.get("taxNumber")),
        "bankName": _text(entity.get("bankName")),
        "bankAccount": _text(entity.get("bankAccount")),
        "address": _text(entity.get("address")),
        "phone": _text(entity.get("phone")),
    }
    required = ("companyName", "taxNumber", "bankName", "bankAccount", "address", "phone")
    if any(not fields[key] for key in required):
        raise CrmProjectClientError(
            "CRM我司主体资料不完整",
            503,
            "CRM_COMPANY_ENTITY_INVALID",
        )

    submitted_name = _text(draft.get("signingUnit"))
    accepted_names = {fields["companyName"]}
    if fields["category"]:
        accepted_names.add(fields["category"])
    if submitted_name and submitted_name not in accepted_names:
        raise CrmProjectClientError(
            "CRM我司主体与签约单位不一致",
            409,
            "CRM_COMPANY_ENTITY_MISMATCH",
        )

    bank_line = "；".join((
        f"单位名称：{fields['companyName']}",
        f"账号：{fields['bankAccount']}",
        f"开户行：{fields['bankName']}",
    ))
    profile = {
        "source": "crm",
        "crmCompanyEntityId": entity_id,
        "category": fields["category"],
        "fullName": fields["companyName"],
        "title": "销售合同",
        "taxNo": fields["taxNumber"],
        "bank": fields["bankName"],
        "account": fields["bankAccount"],
        "bankLine": bank_line,
        "address": fields["address"],
        "phone": fields["phone"],
        "deliveryLeadTime": "",
        "productMode": "standard",
        "snapshotAt": snapshot_at,
    }
    return {
        **draft,
        "crmCompanyEntityId": entity_id,
        "signingUnit": fields["companyName"],
        "signingUnitProfile": profile,
    }


def verify_crm_signing_unit_payload(payload: dict, token: str) -> dict:
    """Install CRM's authoritative seller snapshot on any new contract draft."""
    verified_draft = _verified_crm_signing_unit_draft(
        payload,
        token,
        snapshot_at=datetime.now(timezone.utc).isoformat(),
    )
    if verified_draft is None:
        return dict(payload)
    return {**payload, "contractDraft": verified_draft}


def create_crm_company_entity(
    payload: dict,
    token: str,
    *,
    request_id: str = "",
) -> dict:
    return _request_json(
        "integrations/production-order/company-entities",
        token,
        method="POST",
        payload=payload,
        require_internal_auth=True,
        request_id=request_id,
    )


def update_crm_company_entity(
    entity_id: int | str,
    payload: dict,
    token: str,
    *,
    request_id: str = "",
) -> dict:
    return _request_json(
        "integrations/production-order/company-entities/"
        f"{urllib.parse.quote(str(entity_id), safe='')}",
        token,
        method="PUT",
        payload=payload,
        require_internal_auth=True,
        request_id=request_id,
    )


def delete_crm_company_entity(entity_id: int | str, token: str, *, request_id: str = "") -> dict:
    return _request_json(
        "integrations/production-order/company-entities/"
        f"{urllib.parse.quote(str(entity_id), safe='')}",
        token,
        method="DELETE",
        require_internal_auth=True,
        request_id=request_id,
    )


def get_crm_contract(contract_id: str, token: str, *, request_id: str = "") -> dict:
    return _request_json(
        f"integrations/production-order/contracts/{urllib.parse.quote(str(contract_id), safe='')}",
        token,
        require_internal_auth=True,
        request_id=request_id,
    )


def download_crm_contract_attachment(
    contract_id: str,
    attachment_id: str,
    token: str,
    *,
    request_id: str = "",
) -> dict:
    """Download a CRM contract attachment through the authorized CRM boundary.

    The CRM file endpoint is scoped by opportunity rather than contract.  Resolve
    that relationship through the integration endpoint first, then construct the
    path from validated identifiers.  A browser-supplied URL is intentionally not
    accepted here so this proxy cannot become an SSRF primitive.
    """
    contract = get_crm_contract(contract_id, token, request_id=request_id)
    item = contract.get("item") if isinstance(contract, dict) else None
    if not isinstance(item, dict):
        item = contract if isinstance(contract, dict) else {}
    opportunity_id = str(
        item.get("opportunityId")
        or item.get("opportunityID")
        or item.get("opportunity_id")
        or ""
    ).strip()
    if not opportunity_id:
        raise CrmProjectClientError(
            "CRM合同缺少关联商机，无法读取附件",
            503,
            "CRM_CONTRACT_OPPORTUNITY_MISSING",
        )
    attachment_key = str(attachment_id or "").strip()
    if not attachment_key:
        raise CrmProjectClientError("合同附件编号不能为空", 400, "CRM_ATTACHMENT_REQUIRED")
    return _request_raw(
        "opportunities/"
        f"{urllib.parse.quote(opportunity_id, safe='')}/contract-attachments/"
        f"{urllib.parse.quote(attachment_key, safe='')}",
        token,
        require_internal_auth=True,
        request_id=request_id,
    )


def review_crm_contract(
    contract_id: str,
    payload: dict,
    token: str,
    *,
    request_id: str = "",
) -> dict:
    return _request_json(
        f"integrations/production-order/contracts/{urllib.parse.quote(str(contract_id), safe='')}/review",
        token,
        method="POST",
        payload=payload,
        require_internal_auth=True,
        request_id=request_id,
    )


def preview_crm_contract(
    contract_id: str,
    token: str,
    *,
    request_id: str = "",
) -> dict:
    preview = _request_json(
        "integrations/production-order/contracts/"
        f"{urllib.parse.quote(str(contract_id), safe='')}/preview",
        token,
        method="POST",
        payload={},
        require_internal_auth=True,
        request_id=request_id,
    )
    preview_url = str(preview.get("previewUrl") or "").strip()
    preview_path = urllib.parse.urlsplit(preview_url).path
    prefix = "/api/crm/"
    if not preview_path.startswith(prefix):
        raise CrmProjectClientError(
            "CRM合同预览地址无效",
            503,
            "CRM_INVALID_PREVIEW_URL",
        )
    return _request_raw(
        preview_path[len(prefix):],
        token,
        require_internal_auth=True,
        request_id=request_id,
    )


def list_crm_opportunities(params: dict, token: str, *, request_id: str = "") -> dict:
    query = urllib.parse.urlencode({
        key: value
        for key, value in (params or {}).items()
        if value is not None and value != ""
    })
    suffix = f"?{query}" if query else ""
    return _request_json(
        f"integrations/production-order/opportunities{suffix}",
        token,
        require_internal_auth=True,
        request_id=request_id,
    )


def get_crm_opportunity(opportunity_id: str, token: str, *, request_id: str = "") -> dict:
    return _request_json(
        "integrations/production-order/opportunities/"
        f"{urllib.parse.quote(str(opportunity_id), safe='')}",
        token,
        require_internal_auth=True,
        request_id=request_id,
    )


def get_crm_opportunity_solution_products(opportunity_id: str, token: str, *, request_id: str = "") -> dict:
    return _request_json(
        "integrations/production-order/opportunities/"
        f"{urllib.parse.quote(str(opportunity_id), safe='')}/solution-products",
        token,
        require_internal_auth=True,
        request_id=request_id,
    )


def get_crm_opportunity_contracts(opportunity_id: str, token: str, *, request_id: str = "") -> dict:
    return _request_json(
        "integrations/production-order/opportunities/"
        f"{urllib.parse.quote(str(opportunity_id), safe='')}/contracts",
        token,
        require_internal_auth=True,
        request_id=request_id,
    )


def _text(value) -> str:
    return str(value or "").strip()


def _select_reference_alias(
    payload: dict,
    aliases: tuple[str, ...],
    id_fields: tuple[str, ...],
    *,
    explicit_id: str = "",
    mismatch_message: str,
    mismatch_code: str,
) -> tuple[str, dict]:
    """Select an identity-bearing alias while detecting conflicting copies."""
    candidates = [
        value for key in aliases
        if isinstance((value := payload.get(key)), dict)
    ]
    ids = [_text(explicit_id)] if _text(explicit_id) else []
    candidate_pairs = []
    for candidate in candidates:
        candidate_id = _text(next((candidate.get(field) for field in id_fields if candidate.get(field)), ""))
        if candidate_id:
            ids.append(candidate_id)
        candidate_pairs.append((candidate, candidate_id))
    if ids and any(value != ids[0] for value in ids[1:]):
        raise CrmProjectClientError(mismatch_message, 409, mismatch_code)
    selected = candidates[0] if candidates else {}
    for candidate, candidate_id in candidate_pairs:
        if candidate_id:
            selected = candidate
            break
    return (ids[0] if ids else ""), selected


def _requested_solution_product_id(item: dict) -> str:
    product_id, _snapshot = _select_reference_alias(
        item,
        ("crmSolutionProductSnapshot", "crmProductSnapshot", "crmSolutionProduct", "crmProjectProduct", "crmProduct"),
        ("itemId", "productItemId", "crmProductItemId", "id"),
        explicit_id=item.get("crmSolutionProductItemId") or item.get("crmProductItemId"),
        mismatch_message="CRM方案产品引用不一致",
        mismatch_code="CRM_PRODUCT_MISMATCH",
    )
    return product_id


def _requested_contract_id(payload: dict) -> str:
    contract_id, _snapshot = _select_reference_alias(
        payload,
        ("crmContractSnapshot", "crmContract"),
        ("contractId", "id"),
        explicit_id=payload.get("crmContractId"),
        mismatch_message="CRM合同引用不一致",
        mismatch_code="CRM_CONTRACT_MISMATCH",
    )
    return contract_id


def _project_customer_fields(project: dict, submitted_project: dict | None = None) -> tuple[str, str, str, str]:
    """Read the CRM customer identity across current and legacy response shapes.

    CRM integrations have returned both flat ``customerId``/``customerName``
    fields and a nested ``customer`` object over time.  The identifier always
    comes from CRM; the submitted snapshot is used only as a display-name
    fallback when an older CRM response omits the expanded customer name.
    """
    raw_relation = project.get("customer") or project.get("customerInfo")
    relation = raw_relation if isinstance(raw_relation, dict) else {}
    submitted = submitted_project if isinstance(submitted_project, dict) else {}
    customer_id = _text(
        project.get("customerId")
        or project.get("customer_id")
        or relation.get("id")
        or relation.get("customerId")
        or relation.get("customer_id")
    )
    customer_name = _text(
        project.get("customerName")
        or project.get("customer_name")
        or (raw_relation if isinstance(raw_relation, str) else "")
        or relation.get("name")
        or relation.get("fullName")
        or relation.get("shortName")
    )
    customer_short_name = _text(
        project.get("customerShortName")
        or project.get("customer_short_name")
        or relation.get("shortName")
        or relation.get("short_name")
    )
    customer_full_name = _text(
        project.get("customerFullName")
        or project.get("customer_full_name")
        or relation.get("fullName")
        or relation.get("full_name")
    )
    if not customer_name:
        submitted_id = _text(
            submitted.get("customerId")
            or submitted.get("customer_id")
            or submitted.get("id")
        )
        submitted_name = _text(
            submitted.get("customerName")
            or submitted.get("customer_name")
            or submitted.get("customer")
            or submitted.get("name")
        )
        # A name supplied by the browser is only accepted when its optional
        # reference agrees with the CRM-authoritative customer id.
        if submitted_name and (not submitted_id or submitted_id == customer_id):
            customer_name = submitted_name
    return customer_id, customer_name, customer_short_name, customer_full_name


def _project_customer_id(project: dict | None) -> str:
    """Extract a customer id from the supported CRM opportunity shapes."""
    if not isinstance(project, dict):
        return ""
    relation = project.get("customer") or project.get("customerInfo")
    relation = relation if isinstance(relation, dict) else {}
    return _text(
        project.get("customerId")
        or project.get("customer_id")
        or relation.get("id")
        or relation.get("customerId")
        or relation.get("customer_id")
    )


def _submitted_order_customer_id(payload: dict, submitted_project: dict | None = None) -> str:
    """Return the customer id explicitly supplied with a CRM order.

    Project snapshots and top-level customer references were introduced at
    different times.  Treat every populated alias as an assertion and reject
    conflicting values before CRM's authoritative snapshot replaces them.
    """
    customer_id, _submitted_customer = _submitted_customer_reference(payload)
    ids = [customer_id] if customer_id else []
    project_candidates = [submitted_project]
    for key in ("crmProjectSnapshot", "crmProject"):
        value = payload.get(key)
        if isinstance(value, dict) and value not in project_candidates:
            project_candidates.append(value)
    extra = payload.get("extra") if isinstance(payload.get("extra"), dict) else {}
    for key in ("crmProjectSnapshot", "crmProject"):
        value = extra.get(key)
        if isinstance(value, dict) and value not in project_candidates:
            project_candidates.append(value)
    for candidate in project_candidates:
        project_id = _project_customer_id(candidate)
        if project_id:
            ids.append(project_id)
    # A few legacy clients put the id directly on the order payload.
    direct_id = _text(payload.get("customerId") or payload.get("customer_id"))
    if direct_id:
        ids.append(direct_id)
    if ids and any(value != ids[0] for value in ids[1:]):
        raise CrmProjectClientError("CRM项目与提交客户不一致", 409, "CRM_CUSTOMER_MISMATCH")
    return ids[0] if ids else ""


def verify_crm_order_payload(payload: dict, token: str) -> dict:
    # Accept the legacy ``crmProject`` alias as well as the current immutable
    # snapshot field.  The HTTP boundary routes both shapes through CRM
    # verification so a browser cannot persist a forged project snapshot.
    opportunity_id, raw_project = _select_reference_alias(
        payload,
        ("crmProjectSnapshot", "crmProject"),
        ("opportunityId", "opportunity_id", "id"),
        explicit_id=payload.get("crmOpportunityId"),
        mismatch_message="CRM项目引用不一致",
        mismatch_code="CRM_PROJECT_MISMATCH",
    )
    if not opportunity_id:
        raise CrmProjectClientError("CRM项目编号不能为空", 400)

    detail_payload = _get(f"opportunities/{opportunity_id}", token)
    project = detail_payload.get("item")
    if not isinstance(project, dict) and isinstance(detail_payload, dict):
        # Older CRM deployments returned the opportunity object directly.
        project = detail_payload if detail_payload.get("id") or detail_payload.get("opportunityId") else None
    if not isinstance(project, dict) or _text(
        project.get("id")
        or project.get("opportunityId")
        or project.get("opportunity_id")
    ) != opportunity_id:
        raise CrmProjectClientError("CRM项目不存在或当前用户无权查看", 404)
    if project.get("deleted"):
        raise CrmProjectClientError("已删除的CRM项目不能下单", 400)

    # Compare all browser-supplied customer references with the CRM project
    # before replacing the submitted snapshots with authoritative data.  The
    # previous implementation only used the CRM response here, which silently
    # converted a mismatched customer into the project's customer.
    submitted_customer_id = _submitted_order_customer_id(payload, raw_project)
    project_customer_id = _project_customer_id(project)
    if submitted_customer_id and project_customer_id and submitted_customer_id != project_customer_id:
        raise CrmProjectClientError("CRM项目与提交客户不一致", 409, "CRM_CUSTOMER_MISMATCH")

    snapshot_at = datetime.now(timezone.utc).isoformat()
    verified_signing_unit_draft = _verified_crm_signing_unit_draft(
        payload,
        token,
        snapshot_at=snapshot_at,
    )

    products_payload = _get(f"opportunities/{opportunity_id}/solution-products", token)
    crm_products = products_payload.get("products")
    if crm_products is None:
        crm_products = products_payload.get("items")
    if not isinstance(crm_products, list):
        raise CrmProjectClientError("CRM方案产品接口返回格式错误", 503)
    product_map = {
        _text(item.get("id") or item.get("itemId") or item.get("productItemId")): item
        for item in crm_products
        if isinstance(item, dict) and _text(item.get("id") or item.get("itemId") or item.get("productItemId"))
    }
    requested_products = payload.get("products")
    if not isinstance(requested_products, list) or not requested_products:
        raise CrmProjectClientError("CRM项目下单至少选择一个产品", 400)

    contract_id, requested_contract = _select_reference_alias(
        payload,
        ("crmContractSnapshot", "crmContract"),
        ("contractId", "id"),
        explicit_id=payload.get("crmContractId"),
        mismatch_message="CRM合同引用不一致",
        mismatch_code="CRM_CONTRACT_MISMATCH",
    )
    verified_contract = None
    if requested_contract or contract_id:
        if not contract_id:
            raise CrmProjectClientError("CRM订单合同编号不能为空", 400)
        contract_payload = get_crm_opportunity_contracts(opportunity_id, token)
        crm_contracts = contract_payload.get("items")
        if not isinstance(crm_contracts, list):
            raise CrmProjectClientError("CRM项目合同接口返回格式错误", 503)
        crm_contract = next(
            (item for item in crm_contracts if isinstance(item, dict) and _text(item.get("id") or item.get("contractId")) == contract_id),
            None,
        )
        if crm_contract is None:
            raise CrmProjectClientError("所选合同不属于当前CRM项目或已被删除", 400)
        verified_contract = {
            "source": "crm",
            "contractId": contract_id,
            "opportunityId": opportunity_id,
            "contractNo": _text(crm_contract.get("contractNo")),
            "name": _text(crm_contract.get("name") or project.get("name")),
            "status": _text(crm_contract.get("status")),
            "contractType": _text(crm_contract.get("contractType")),
            "ourAmount": crm_contract.get("ourAmount") or crm_contract.get("contractAmount") or 0,
            "totalAmount": crm_contract.get("totalAmount") or crm_contract.get("projectTotalAmount") or 0,
            "signingDate": _text(crm_contract.get("signingDate") or crm_contract.get("contractSigningDate")),
            "snapshotAt": datetime.now(timezone.utc).isoformat(),
        }

    verified_products = []
    for requested in requested_products:
        if not isinstance(requested, dict):
            raise CrmProjectClientError("CRM方案产品格式不正确", 400)
        item_id = _requested_solution_product_id(requested)
        crm_product = product_map.get(item_id)
        if crm_product is None:
            raise CrmProjectClientError("所选产品不属于当前CRM方案", 400)
        if crm_product.get("isEliminated"):
            raise CrmProjectClientError("CRM方案中的淘汰产品不能下单", 400)
        label = _text(crm_product.get("label") or crm_product.get("abbr"))
        unit = _text(crm_product.get("quantityUnit") or crm_product.get("unit")) or "件"
        salesperson_price = crm_product.get("salespersonPrice")
        if salesperson_price in (None, ""):
            salesperson_price = crm_product.get("unitPrice")
        if salesperson_price in (None, ""):
            salesperson_price = 0
        product_snapshot = {
            "source": "crm",
            "itemId": item_id,
            "opportunityId": opportunity_id,
            "productId": _text(crm_product.get("productId")),
            "productKey": _text(crm_product.get("productKey")),
            "solutionId": _text(crm_product.get("solutionId")),
            "label": label,
            "brand": _text(crm_product.get("brand")),
            "model": _text(crm_product.get("model")),
            "abbr": _text(crm_product.get("abbr")),
            "kingdeeCode": _text(crm_product.get("kingdeeCode")),
            "categoryA": _text(crm_product.get("categoryA")),
            "categoryB": _text(crm_product.get("categoryB")),
            "unit": unit,
            "unitPrice": crm_product.get("unitPrice") or 0,
            "salespersonPrice": salesperson_price,
            "quantity": crm_product.get("quantity") or 0,
            "orderedQuantity": requested.get("quantity") or 0,
            "snapshotAt": snapshot_at,
        }
        verified_products.append({
            **requested,
            "name": label,
            "specification": " / ".join(filter(None, [
                _text(crm_product.get("brand")),
                _text(crm_product.get("model")),
            ])),
            "unit": unit,
            "unitPrice": salesperson_price,
            "crmSolutionProductItemId": item_id,
            "crmSolutionProductSnapshot": product_snapshot,
            "customRequirements": {
                **(requested.get("customRequirements") if isinstance(requested.get("customRequirements"), dict) else {}),
                "crmSolutionProduct": product_snapshot,
            },
        })

    customer_id, _project_customer_name, _customer_short_name, _customer_full_name = _project_customer_fields(
        project,
        raw_project,
    )
    if not customer_id:
        raise CrmProjectClientError("CRM项目未绑定客户，不能下单", 400, "CRM_CUSTOMER_REQUIRED")
    customer_name, customer_snapshot = _authoritative_customer_snapshot(
        customer_id,
        token,
        snapshot_at=snapshot_at,
    )

    project_snapshot = {
        "source": "crm",
        "opportunityId": opportunity_id,
        "opportunityName": _text(project.get("name")),
        "customerId": customer_id,
        "customerName": customer_name,
        "stage": _text(project.get("stage")),
        "status": _text(project.get("status")),
        "ownerId": _text(project.get("ownerUserId")),
        "owner": _text(project.get("owner")),
        "amount": project.get("amount") or 0,
        "totalAmount": project.get("totalAmount") or project.get("amount") or 0,
        "expectedCloseDate": _text(project.get("expectedCloseDate")),
        "contractSigningDate": _text(project.get("contractSigningDate")),
        "expectedCompletionStartDate": _text(project.get("expectedCompletionStartDate")),
        "expectedCompletionEndDate": _text(project.get("expectedCompletionEndDate")),
        "snapshotAt": snapshot_at,
    }
    result = {
        **payload,
        "orderSource": "crm_project",
        "crmOpportunityId": opportunity_id,
        "crmCustomerId": customer_id,
        "crmCustomerSnapshot": customer_snapshot,
        "crmProjectSnapshot": project_snapshot,
        "products": verified_products,
    }
    if verified_signing_unit_draft is not None:
        result["contractDraft"] = verified_signing_unit_draft
    if verified_contract is not None:
        result["crmContractSnapshot"] = verified_contract
    return _install_authoritative_customer(result, customer_name, customer_snapshot)
