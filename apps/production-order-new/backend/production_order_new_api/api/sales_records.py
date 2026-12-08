from __future__ import annotations

import copy
import hashlib
import json
import mimetypes
import re
import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Count, Exists, OuterRef, Prefetch, Q, Sum
from django.http import FileResponse, JsonResponse
from django.utils import timezone
from platform_auth.client import extract_request_auth_token

from ..crm_client import CrmProjectClientError, proxy_crm_parity_request
from ..models import (
    ContractRegister,
    SalesExpenseAllocation,
    SalesExpenseRecord,
    SalesInvoiceAllocation,
    SalesInvoiceRecord,
    SalesOrderLine,
    SalesOrderRecord,
    SalesPaymentAllocation,
    SalesPaymentRecord,
    SalesRecordAttachment,
    SalesShipmentLine,
    SalesShipmentRecord,
)
from ..permissions import APP_PERMISSION_ADMIN, get_request_app_permission
from ..org_client import AuthOrgClientError
from ..services import DomainError
from ..services.order_project_info import normalize_project_info
from ..services.money import format_chinese_amount, manual_contract_amount
from ..services.settings import (
    contract_template_snapshot,
    default_contract_template_snapshot,
    normalize_contract_template_snapshot,
)


LOCAL_SALES_RESOURCE_PATTERNS = (
    re.compile(r"^contracts$"),
    re.compile(r"^contracts/[^/]+$"),
    re.compile(r"^contracts/[^/]+/attachments$"),
    re.compile(r"^contracts/[^/]+/attachments/[^/]+$"),
    re.compile(r"^shipment-contracts$"),
    re.compile(r"^shipments$"),
    re.compile(r"^shipments/[^/]+$"),
    re.compile(r"^shipments/[^/]+/attachments$"),
    re.compile(r"^shipments/[^/]+/attachments/[^/]+$"),
    re.compile(r"^invoice-applications$"),
    re.compile(r"^invoice-applications/[^/]+$"),
    re.compile(r"^invoice-applications/[^/]+/attachment$"),
    re.compile(r"^payment-records$"),
    re.compile(r"^payment-records/[^/]+$"),
    re.compile(r"^payment-records/[^/]+/attachment$"),
    re.compile(r"^expense-records$"),
    re.compile(r"^expense-records/[^/]+$"),
    re.compile(r"^expense-records/[^/]+/attachments$"),
    re.compile(r"^expense-records/[^/]+/attachments/[^/]+$"),
    re.compile(r"^opportunities/contract-attachments/upload$"),
    re.compile(r"^opportunities/[^/]+/contract-attachments/[^/]+$"),
)

MONEY_MAX = Decimal("99999999999999.99")
QUANTITY_MAX = Decimal("99999999999.999")
ATTACHMENT_MAX_SIZE = 10 * 1024 * 1024
ATTACHMENT_MAX_FILES = 30
ATTACHMENT_MAX_TOTAL_SIZE = 100 * 1024 * 1024
ATTACHMENT_EXTENSIONS = {
    ".bmp", ".csv", ".doc", ".docx", ".gif", ".jpeg", ".jpg", ".pdf",
    ".png", ".ppt", ".pptx", ".rar", ".rtf", ".txt", ".webp", ".xls",
    ".xlsx", ".zip",
}
REFERENCE_CACHE_ATTRIBUTE = "_local_sales_reference_cache"
CUSTOMER_SNAPSHOT_NAME_KEYS = frozenset({
    "name",
    "shortName",
    "customerName",
    "customerShortName",
})
OPPORTUNITY_SNAPSHOT_CUSTOMER_NAME_KEYS = frozenset({
    "customerName",
    "customerShortName",
    "customerFullName",
    "dealerName",
    "dealerShortName",
    "dealerFullName",
    "dealerCustomerName",
    "dealerCustomerShortName",
    "dealerCustomerFullName",
})


class SalesRecordError(Exception):
    def __init__(self, message: str, *, status: int = 400, code: str = "SALES_RECORD_VALIDATION_ERROR"):
        super().__init__(message)
        self.status = status
        self.code = code


def is_local_sales_resource(resource: str) -> bool:
    return any(pattern.fullmatch(resource) for pattern in LOCAL_SALES_RESOURCE_PATTERNS)


def _error(exc: Exception, *, status: int = 400, code: str = "SALES_RECORD_VALIDATION_ERROR") -> JsonResponse:
    if isinstance(exc, SalesRecordError):
        status = exc.status
        code = exc.code
    return JsonResponse({"ok": False, "error": str(exc), "code": code}, status=status)


def _body(request) -> dict:
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SalesRecordError("请求 JSON 格式错误", code="INVALID_JSON") from exc
    if not isinstance(payload, dict):
        raise SalesRecordError("请求体必须是 JSON 对象", code="INVALID_JSON")
    return payload


def _crm_reference_json(request, resource: str) -> dict:
    cache = getattr(request, REFERENCE_CACHE_ATTRIBUTE, None)
    if cache is None:
        cache = {}
        setattr(request, REFERENCE_CACHE_ATTRIBUTE, cache)
    if resource in cache:
        return cache[resource]
    try:
        upstream = proxy_crm_parity_request(
            resource,
            extract_request_auth_token(request) or "",
            method="GET",
            request_id=str(request.headers.get("X-Request-Id") or "").strip()[:64],
        )
    except CrmProjectClientError as exc:
        raise SalesRecordError(
            str(exc),
            status=exc.status_code,
            code=exc.code,
        ) from exc
    status = int(upstream.get("statusCode") or 503)
    try:
        payload = json.loads((upstream.get("body") or b"").decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SalesRecordError(
            "CRM主数据返回格式错误",
            status=503,
            code="CRM_REFERENCE_INVALID_RESPONSE",
        ) from exc
    if not isinstance(payload, dict):
        raise SalesRecordError(
            "CRM主数据返回格式错误",
            status=503,
            code="CRM_REFERENCE_INVALID_RESPONSE",
        )
    if status < 200 or status >= 300:
        raise SalesRecordError(
            str(payload.get("error") or payload.get("message") or "CRM主数据查询失败"),
            status=status if status in {400, 401, 403, 404, 409, 422} else 503,
            code=str(payload.get("code") or "CRM_REFERENCE_LOOKUP_FAILED"),
        )
    cache[resource] = payload
    return payload


def _reference_item(payload: dict) -> dict:
    item = payload.get("item") if isinstance(payload, dict) else None
    return dict(item) if isinstance(item, dict) else {}


def _without_snapshot_name_keys(value, keys) -> dict:
    sanitized = copy.deepcopy(value) if isinstance(value, dict) else {}
    for key in keys:
        sanitized.pop(key, None)
    return sanitized


def _sanitize_customer_snapshot(value) -> dict:
    sanitized = _without_snapshot_name_keys(value, CUSTOMER_SNAPSHOT_NAME_KEYS)
    business_info = sanitized.get("businessInfo")
    if isinstance(business_info, dict):
        sanitized["businessInfo"] = _without_snapshot_name_keys(
            business_info,
            CUSTOMER_SNAPSHOT_NAME_KEYS,
        )
    return sanitized


def _sanitize_opportunity_snapshot(value) -> dict:
    sanitized = _without_snapshot_name_keys(
        value,
        OPPORTUNITY_SNAPSHOT_CUSTOMER_NAME_KEYS,
    )
    for key in ("customerBusinessInfo", "dealerCustomerBusinessInfo"):
        business_info = sanitized.get(key)
        if isinstance(business_info, dict):
            sanitized[key] = _without_snapshot_name_keys(
                business_info,
                CUSTOMER_SNAPSHOT_NAME_KEYS,
            )
    return sanitized


def _company_reference(request, company_id: str, company_name: str, snapshot) -> tuple[str, str, dict]:
    normalized_id = str(company_id or "").strip()[:128]
    normalized_name = str(company_name or "").strip()[:255]
    normalized_snapshot = dict(snapshot) if isinstance(snapshot, dict) else {}
    if normalized_id:
        normalized_snapshot.setdefault("id", normalized_id)
    if normalized_name:
        normalized_snapshot.setdefault("companyName", normalized_name)
    if normalized_id and normalized_name:
        return normalized_id, normalized_name, normalized_snapshot
    if not normalized_id and not normalized_name:
        return "", "", normalized_snapshot
    payload = _crm_reference_json(request, "company-entities")
    items = payload.get("items") if isinstance(payload.get("items"), list) else []
    matched = next((
        item for item in items
        if isinstance(item, dict) and (
            normalized_id and str(item.get("id") or "").strip() == normalized_id
            or normalized_name and str(item.get("companyName") or "").strip() == normalized_name
        )
    ), None)
    if matched is None:
        raise SalesRecordError("我司主体不存在或当前账号无权查看", status=404, code="COMPANY_ENTITY_NOT_FOUND")
    resolved = dict(matched)
    return (
        str(resolved.get("id") or normalized_id).strip()[:128],
        str(resolved.get("companyName") or normalized_name).strip()[:255],
        resolved,
    )


def _order_bank_snapshot(request, order, company_id, company_name, snapshot, submitted):
    """Validate a new selection, retaining the exact account on historical orders."""
    result = dict(snapshot)
    result.pop("bankAccounts", None)
    previous = order.crm_company_entity_snapshot or {}
    same_company = (not order._state.adding and company_id == order.crm_company_entity_id
                    and company_name == order.seller_name)

    def pair(row):
        return tuple(str(row.get(key) or "").strip() for key in ("bankName", "bankAccount"))

    selected = pair(submitted or {})
    if not any(selected):
        selected = pair(previous if same_company else result)
    if same_company and selected == pair(previous):
        row = previous
    elif any(selected):
        companies = _crm_reference_json(request, "company-entities").get("items") or []
        company = next((item for item in companies if str(item.get("id")) == company_id), {})
        accounts = company.get("bankAccounts", [company])
        row = next((item for item in accounts if isinstance(item, dict) and pair(item) == selected), None)
        if row is None or company.get("companyName") != company_name:
            raise SalesRecordError("该银行账户不在所选我方公司的账户列表中，请刷新后重新选择", code="ORDER_BANK_ACCOUNT_INVALID")
    else:
        row = {}
    for key in ("bankName", "bankAccount", "bankCode"):
        if key in row:
            result[key] = row[key]
        else:
            result.pop(key, None)
    return result


def _customer_reference(request, customer_id: str) -> dict:
    normalized_id = str(customer_id or "").strip()[:128]
    payload = _crm_reference_json(request, f"customers/{normalized_id}")
    item = _reference_item(payload)
    item_id = str(item.get("id") or item.get("customerId") or "").strip()
    if not item or item_id != normalized_id:
        raise SalesRecordError("客户不存在或当前账号无权查看", status=404, code="CUSTOMER_NOT_FOUND")
    return item


def _employee_reference(request, user_id: str) -> dict:
    normalized_id = str(user_id or "").strip()[:64]
    payload = _crm_reference_json(request, "directory/employees")
    items = payload.get("items") if isinstance(payload.get("items"), list) else []
    item = next((
        row for row in items
        if isinstance(row, dict)
        and str(row.get("userId") or row.get("id") or "").strip() == normalized_id
    ), None)
    if item is None:
        raise SalesRecordError("业务员不存在或当前账号无权查看", status=404, code="SALESPERSON_NOT_FOUND")
    return dict(item)


def _actor(request) -> tuple[str, str]:
    user_id = str(
        getattr(request, "auth_actor_user_id", "")
        or getattr(request, "auth_user_id", "")
        or ""
    ).strip()[:64]
    name = str(
        getattr(request, "auth_actor_name", "")
        or getattr(request, "auth_user_name", "")
        or user_id
    ).strip()[:128]
    return user_id, name


def _owner(request) -> tuple[str, str]:
    user_id = _permission_user_id(request)
    name = str(
        getattr(request, "auth_user_name", "")
        or user_id
    ).strip()[:128]
    return user_id, name


def _is_admin(request) -> bool:
    return get_request_app_permission(request) == APP_PERMISSION_ADMIN


def _permission_user_id(request) -> str:
    return str(getattr(request, "auth_user_id", "") or "").strip()[:64]


def _can_edit_order(request, order: SalesOrderRecord) -> bool:
    user_id = _permission_user_id(request)
    return bool(
        _is_admin(request)
        or user_id
        and user_id in {
            str(order.owner_user_id or ""),
            str(order.business_user_id or ""),
            str(order.created_by_id or ""),
        }
    )


def _can_edit_record(request, item) -> bool:
    if _is_admin(request):
        return True
    user_id = _permission_user_id(request)
    if not user_id:
        return False
    if isinstance(item, SalesOrderRecord):
        return _can_edit_order(request, item)
    if isinstance(item, SalesShipmentRecord):
        if item.order_id:
            return _can_edit_order(request, item.order)
        owner_user_id = str(item.owner_user_id or item.created_by_id or "").strip()
        return user_id == owner_user_id
    if isinstance(item, SalesExpenseRecord):
        owner_user_id = str(item.owner_user_id or item.created_by_id or "").strip()
        if user_id == owner_user_id:
            return True
        allocations = getattr(item, "_serialized_expense_allocations", None)
        if allocations is None:
            allocations = item.allocations.only("salesperson_user_id")
        return any(
            user_id == str(row.salesperson_user_id or "").strip()
            for row in allocations
        )
    return user_id == str(getattr(item, "created_by_id", "") or "")


def _shipment_visible_queryset(request, queryset=None):
    queryset = queryset if queryset is not None else SalesShipmentRecord.objects.all()
    if _is_admin(request):
        return queryset
    user_id = _permission_user_id(request)
    if not user_id:
        return queryset.none()
    return queryset.filter(
        Q(
            order__isnull=False,
            order__deleted_at__isnull=True,
            order__owner_user_id=user_id,
        )
        | Q(
            order__isnull=False,
            order__deleted_at__isnull=True,
            order__business_user_id=user_id,
        )
        | Q(
            order__isnull=False,
            order__deleted_at__isnull=True,
            order__created_by_id=user_id,
        )
        | Q(order__isnull=True, owner_user_id=user_id)
        | Q(order__isnull=True, owner_user_id="", created_by_id=user_id)
    ).distinct()


def _can_view_shipment(request, item: SalesShipmentRecord) -> bool:
    return _shipment_visible_queryset(
        request,
        SalesShipmentRecord.objects.filter(pk=item.pk),
    ).exists()


def _shipment_contract_visible_queryset(request, queryset=None):
    queryset = queryset if queryset is not None else SalesOrderRecord.objects.all()
    if _is_admin(request):
        return queryset
    user_id = _permission_user_id(request)
    if not user_id:
        return queryset.none()
    return queryset.filter(
        Q(owner_user_id=user_id)
        | Q(business_user_id=user_id)
        | Q(created_by_id=user_id)
    ).distinct()


def _require_expense_access(request) -> None:
    if not _permission_user_id(request):
        raise SalesRecordError(
            "当前账号没有费用模块访问权限",
            status=403,
            code="EXPENSE_ACCESS_FORBIDDEN",
        )


def _expense_visible_queryset(request, queryset=None):
    queryset = queryset if queryset is not None else SalesExpenseRecord.objects.all()
    queryset = queryset.filter(deleted_at__isnull=True)
    if _is_admin(request):
        return queryset
    user_id = _permission_user_id(request)
    if not user_id:
        return queryset.none()
    return queryset.filter(
        Q(owner_user_id=user_id)
        | Q(owner_user_id="", created_by_id=user_id)
        | Q(allocations__salesperson_user_id=user_id)
    ).distinct()


def _can_view_expense(request, item: SalesExpenseRecord) -> bool:
    if item.deleted_at:
        return False
    return bool(
        _expense_visible_queryset(request, SalesExpenseRecord.objects.filter(pk=item.pk)).exists()
    )


def _money(value, label: str, *, positive: bool = False) -> Decimal:
    if value in (None, ""):
        value = 0
    try:
        amount = Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise SalesRecordError(f"{label}格式不正确") from exc
    if not amount.is_finite() or amount < 0 or (positive and amount <= 0):
        raise SalesRecordError(f"{label}必须{'大于0' if positive else '是非负数'}")
    if amount.as_tuple().exponent < -2:
        raise SalesRecordError(f"{label}最多保留两位小数")
    if amount > MONEY_MAX:
        raise SalesRecordError(f"{label}超出允许范围")
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _quantity(value, label: str, *, positive: bool = False) -> Decimal:
    if value in (None, ""):
        value = 0
    try:
        amount = Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise SalesRecordError(f"{label}格式不正确") from exc
    if not amount.is_finite() or amount < 0 or (positive and amount <= 0):
        raise SalesRecordError(f"{label}必须{'大于0' if positive else '是非负数'}")
    if amount.as_tuple().exponent < -3:
        raise SalesRecordError(f"{label}最多保留三位小数")
    if amount > QUANTITY_MAX:
        raise SalesRecordError(f"{label}超出允许范围")
    return amount.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


def _nonnegative_int(value, label: str) -> int:
    try:
        normalized = int(value or 0)
    except (TypeError, ValueError) as exc:
        raise SalesRecordError(f"{label}格式不正确") from exc
    if normalized < 0:
        raise SalesRecordError(f"{label}不能小于0")
    return normalized


def _date(value, label: str, *, required: bool = False):
    normalized = str(value or "").strip()
    if not normalized:
        if required:
            raise SalesRecordError(f"请选择{label}")
        return None
    try:
        return datetime.strptime(normalized, "%Y-%m-%d").date()
    except ValueError as exc:
        raise SalesRecordError(f"{label}格式不正确") from exc


def _date_text(value) -> str:
    return value.isoformat() if value else ""


def _page(request) -> tuple[int, int]:
    try:
        page = max(1, int(request.GET.get("page") or 1))
    except (TypeError, ValueError):
        page = 1
    try:
        page_size = min(100, max(1, int(request.GET.get("pageSize") or 20)))
    except (TypeError, ValueError):
        page_size = 20
    return page, page_size


def _paged(queryset, request, serializer, *, extra: dict | None = None) -> JsonResponse:
    page, page_size = _page(request)
    total = queryset.count()
    total_pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, total_pages)
    rows = list(queryset[(page - 1) * page_size:page * page_size])
    payload = {
        "items": [serializer(row) for row in rows],
        "total": total,
        "page": page,
        "pageSize": page_size,
        "totalPages": total_pages,
    }
    if extra:
        payload.update(extra)
    return JsonResponse(payload)


def _paged_values(rows: list[dict], request, *, extra: dict | None = None) -> JsonResponse:
    page, page_size = _page(request)
    total = len(rows)
    total_pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, total_pages)
    start = (page - 1) * page_size
    payload = {
        "items": rows[start:start + page_size],
        "total": total,
        "page": page,
        "pageSize": page_size,
        "totalPages": total_pages,
    }
    if extra:
        payload.update(extra)
    return JsonResponse(payload)


def _uuid(value: str):
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        return None


def _order_id(order: SalesOrderRecord) -> str:
    return str(order.id)


def _shipment_id(item: SalesShipmentRecord) -> str:
    return str(item.id)


def _invoice_id(item: SalesInvoiceRecord) -> str:
    return str(item.id)


def _payment_id(item: SalesPaymentRecord) -> str:
    return str(item.id)


def _expense_id(item: SalesExpenseRecord) -> str:
    return str(item.id)


def _find_order(value: str, *, for_update: bool = False) -> SalesOrderRecord | None:
    queryset = SalesOrderRecord.objects
    if for_update:
        queryset = queryset.select_for_update()
    parsed = _uuid(value)
    if parsed is None:
        return None
    return queryset.filter(id=parsed, deleted_at__isnull=True).first()


def _find_order_by_opportunity(value: str, *, for_update: bool = False) -> SalesOrderRecord | None:
    queryset = SalesOrderRecord.objects
    if for_update:
        queryset = queryset.select_for_update()
    return queryset.filter(crm_opportunity_id=str(value), deleted_at__isnull=True).first()


def _find_attachment_order(value: str) -> SalesOrderRecord | None:
    return _find_order(value) or _find_order_by_opportunity(value)


def _find_record(model, value: str, *, for_update: bool = False):
    """Resolve a locally owned business record by its stable UUID."""
    queryset = model.objects
    if for_update:
        queryset = queryset.select_for_update()
    parsed = _uuid(value)
    return queryset.filter(id=parsed).first() if parsed else None


def _revision(item) -> str:
    return item.updated_at.isoformat() if item.updated_at else ""


def _check_revision(data: dict, item, label: str) -> None:
    supplied = str(data.get("updatedAt") or "").strip()
    if supplied and supplied != _revision(item):
        raise SalesRecordError(
            f"{label}已被其他人修改，请刷新后重试",
            status=409,
            code="SALES_RECORD_REVISION_CONFLICT",
        )


def _stored_details(order: SalesOrderRecord) -> dict:
    return dict(order.details) if isinstance(order.details, dict) else {}


def _serialize_order_line(line: SalesOrderLine) -> dict:
    return {
        "id": line.crm_product_line_id or str(line.id),
        "productId": line.crm_product_id or "",
        "kingdeeCode": line.kingdee_code or "",
        "productName": line.product_name or "",
        "specModel": line.specification or "",
        "brandModel": line.brand_model or "",
        "customizationType": line.customization_type,
        "unit": line.unit or "",
        "quantity": float(line.quantity or 0),
        "salePrice": float(line.unit_price or 0),
        "unitPrice": float(line.unit_price or 0),
        "taxRate": float(line.tax_rate or 0),
        "amount": float(line.amount or 0),
        "remark": line.other_note or "",
        "otherNote": line.other_note or "",
    }


def _normalize_warranty_details(source: dict, *, strict: bool) -> tuple[str, str | int]:
    """Return a consistent warranty switch and year value for storage or display."""
    has_explicit_status = "warrantyStatus" in source
    status = str(source.get("warrantyStatus") or "").strip() if has_explicit_status else ""
    years_value = source.get("warrantyYears")
    years_empty = years_value is None or (
        isinstance(years_value, str) and not years_value.strip()
    )

    if has_explicit_status and status not in {"有", "无"}:
        if strict:
            raise SalesRecordError(
                "是否质保只能选择“有”或“无”",
                code="WARRANTY_STATUS_INVALID",
            )
        return "无", ""
    if status == "无" or (not has_explicit_status and years_empty):
        return "无", ""

    try:
        if isinstance(years_value, bool) or years_empty:
            raise InvalidOperation
        years = Decimal(str(years_value).strip())
        if not years.is_finite() or years != years.to_integral_value() or not 1 <= years <= 100:
            raise InvalidOperation
    except (InvalidOperation, TypeError, ValueError):
        if strict:
            raise SalesRecordError(
                "有质保时质保年限必须是1至100的整数",
                code="WARRANTY_YEARS_INVALID",
            )
        return "无", ""
    return "有", int(years)


def _details(order: SalesOrderRecord, request=None) -> dict:
    """Build the frontend document from canonical columns and relations."""
    details = _stored_details(order)
    template_snapshot = normalize_contract_template_snapshot(details.get("templateSnapshot"))
    if template_snapshot:
        details["templateSnapshot"] = template_snapshot
    elif not order._state.adding:
        # Rows created before template snapshots used the code baseline.  Keep
        # them stable instead of silently applying a later administrator edit.
        details["templateSnapshot"] = default_contract_template_snapshot()
    warranty_status, warranty_years = _normalize_warranty_details(details, strict=False)
    details["warrantyStatus"] = warranty_status
    details["warrantyYears"] = warranty_years
    details["contractNo"] = order.order_no or ""
    details["buyerName"] = order.buyer_name or ""
    customer = order.crm_customer_snapshot if isinstance(order.crm_customer_snapshot, dict) else {}
    customer_business = customer.get("businessInfo") if isinstance(customer.get("businessInfo"), dict) else {}
    if not isinstance(details.get("buyerBusinessInfo"), dict):
        details["buyerBusinessInfo"] = copy.deepcopy(customer_business)
    if not str(details.get("buyerType") or "").strip():
        details["buyerType"] = "终端用户"
    if "buyerSourceId" not in details:
        details["buyerSourceId"] = order.crm_customer_id or ""
    details["sellerBusinessInfo"] = copy.deepcopy(
        order.crm_company_entity_snapshot
        if isinstance(order.crm_company_entity_snapshot, dict)
        else {}
    )
    if order._state.adding:
        details["productLines"] = []
        details["attachments"] = []
    else:
        details["productLines"] = [_serialize_order_line(line) for line in order.lines.all()]
        active_attachments = getattr(order, "_active_order_attachments", None)
        if active_attachments is None:
            active_attachments = order.stored_attachments.filter(deleted_at__isnull=True)
        details["attachments"] = [
            _serialize_attachment(
                row,
                _order_id(order),
                f"contracts/{_order_id(order)}/attachments",
            )
            for row in active_attachments
        ]
    details["splitProductLines"] = copy.deepcopy(
        order.split_product_lines if isinstance(order.split_product_lines, list) else []
    )
    return details


def _canonical_details(value: dict) -> dict:
    """Persist only confirmed fields which have no dedicated relational owner."""
    source = copy.deepcopy(value) if isinstance(value, dict) else {}
    result = {}
    if "projectInfo" in source:
        try:
            result["projectInfo"] = normalize_project_info(source["projectInfo"])
        except ValueError as exc:
            raise SalesRecordError(str(exc), code="ORDER_PROJECT_INFO_INVALID") from exc
    buyer_type = str(source.get("buyerType") or "").strip()
    if buyer_type:
        result["buyerType"] = buyer_type
    if "buyerSourceId" in source:
        result["buyerSourceId"] = str(source.get("buyerSourceId") or "").strip()[:128]
    if isinstance(source.get("buyerBusinessInfo"), dict):
        result["buyerBusinessInfo"] = copy.deepcopy(source["buyerBusinessInfo"])
    warranty_status, warranty_years = _normalize_warranty_details(source, strict=True)
    result["warrantyStatus"] = warranty_status
    result["warrantyYears"] = warranty_years
    if "contractAmountOverride" in source:
        result["contractAmountOverride"] = source["contractAmountOverride"]
    if "amountUppercase" in source:
        result["amountUppercase"] = str(source.get("amountUppercase") or "")
    template_snapshot = normalize_contract_template_snapshot(source.get("templateSnapshot"))
    if template_snapshot:
        result["templateSnapshot"] = template_snapshot
    overrides = source.get("sectionOverrides")
    if isinstance(overrides, dict):
        result["sectionOverrides"] = {
            str(key): str(text or "")
            for key, text in overrides.items()
            if str(key) in {"section2", "section3", "section4", "section5", "section6", "section7"}
        }
    payment = source.get("payment")
    if isinstance(payment, dict):
        result["payment"] = {
            key: copy.deepcopy(payment[key])
            for key in ("mode", "advancePercent", "manualTerm")
            if key in payment
        }
    delivery = source.get("delivery")
    if isinstance(delivery, dict):
        result["delivery"] = {
            key: copy.deepcopy(delivery[key])
            for key in (
                "date",
                "standardLeadDays",
                "leadTimeText",
                "address",
                "packageRequirement",
                "transportRequirement",
            )
            if key in delivery
        }
    internal = source.get("internal")
    if isinstance(internal, dict):
        result["internal"] = {
            key: str(internal.get(key) or "")
            for key in ("reviewNote", "otherNote")
            if key in internal
        }
    return result


def _product_lines_from_details(details: dict) -> list[dict]:
    rows = details.get("productLines")
    return [dict(row) for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def _stored_split_product_lines(order: SalesOrderRecord, details: dict | None = None) -> list[dict]:
    rows = getattr(order, "split_product_lines", None)
    return copy.deepcopy(rows) if isinstance(rows, list) else []


def _contract_product_lines_by_id(details: dict) -> dict[str, dict]:
    return {
        str(line.get("id") or "").strip(): line
        for line in _product_lines_from_details(details)
        if str(line.get("id") or "").strip()
    }


def _validate_split_product_quantities(rows: list[dict]) -> None:
    for index, row in enumerate(rows, start=1):
        _quantity(row.get("quantity"), f"第{index}项拆单产品数量")
        if "perUnitQuantity" in row:
            _quantity(row["perUnitQuantity"], f"第{index}项拆单产品每套数量")


def _normalize_split_product_lines(
    value,
    details: dict,
    *,
    previous_details: dict | None = None,
    strict: bool,
) -> list[dict]:
    if not isinstance(value, list):
        if strict:
            raise SalesRecordError("拆单产品格式不正确")
        return []
    contract_lines = _contract_product_lines_by_id(details)
    previous_contract_lines = _contract_product_lines_by_id(
        previous_details if isinstance(previous_details, dict) else {},
    )
    normalized = []
    seen_ids = set()
    for index, raw_row in enumerate(value, start=1):
        if not isinstance(raw_row, dict):
            if strict:
                raise SalesRecordError(f"第{index}条拆单产品格式不正确")
            continue
        row = copy.deepcopy(raw_row)
        row_id = str(row.get("id") or "").strip()[:128]
        if not row_id:
            row_id = f"split-line-{uuid.uuid4().hex[:16]}"
        if row_id in seen_ids:
            if strict:
                raise SalesRecordError("拆单产品ID不能重复")
            continue
        seen_ids.add(row_id)
        if strict:
            row.pop("isContractFallback", None)
        source_id = str(row.get("sourceContractLineId") or "").strip()[:128]
        source_line = contract_lines.get(source_id)
        existing_snapshot = row.get("sourceContractLineSnapshot")
        if source_line is not None:
            source_group = "contract"
            source_snapshot = copy.deepcopy(source_line)
        else:
            source_group = "other"
            if isinstance(existing_snapshot, dict):
                source_snapshot = copy.deepcopy(existing_snapshot)
            elif source_id in previous_contract_lines:
                source_snapshot = copy.deepcopy(previous_contract_lines[source_id])
            else:
                source_snapshot = {"id": source_id} if source_id else {}
        row.update({
            "id": row_id,
            "sourceContractLineId": source_id,
            "sourceGroup": source_group,
            "sourceContractLineSnapshot": source_snapshot,
        })
        normalized.append(row)
    if strict:
        _validate_split_product_quantities(normalized)
    return normalized


def _contract_fallback_source_id(line: dict, index: int) -> str:
    source_id = str(line.get("id") or "").strip()[:128]
    if source_id:
        return source_id
    identity = json.dumps(line, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))
    digest = hashlib.sha256(f"{index}:{identity}".encode("utf-8")).hexdigest()[:24]
    return f"contract-line-{digest}"


def _contract_fallback_row_id(source_id: str, index: int, existing_ids: set[str]) -> str:
    readable = f"contract-fallback-{source_id}"
    if len(readable) <= 128 and readable not in existing_ids:
        return readable
    digest = hashlib.sha256(f"{source_id}:{index}".encode("utf-8")).hexdigest()[:32]
    candidate = f"contract-fallback-{digest}"
    sequence = 1
    while candidate in existing_ids:
        candidate = f"contract-fallback-{digest}-{sequence}"
        sequence += 1
    return candidate


def _materialize_contract_fallback_rows(split_rows: list[dict], details: dict) -> list[dict]:
    materialized = copy.deepcopy(split_rows)
    covered_source_ids = {
        str(row.get("sourceContractLineId") or "").strip()
        for row in materialized
        if isinstance(row, dict) and str(row.get("sourceContractLineId") or "").strip()
    }
    existing_ids = {
        str(row.get("id") or "").strip()
        for row in materialized
        if isinstance(row, dict) and str(row.get("id") or "").strip()
    }
    for index, contract_line in enumerate(_product_lines_from_details(details)):
        source_id = _contract_fallback_source_id(contract_line, index)
        if source_id in covered_source_ids:
            continue
        source_snapshot = copy.deepcopy(contract_line)
        source_snapshot.setdefault("id", source_id)
        fallback = copy.deepcopy(contract_line)
        fallback.update({
            "id": _contract_fallback_row_id(source_id, index, existing_ids),
            "sourceContractLineId": source_id,
            "sourceGroup": "contract",
            "sourceContractLineSnapshot": source_snapshot,
            "isContractFallback": True,
            "productId": contract_line.get("productId") or "",
            "kingdeeCode": contract_line.get("kingdeeCode") or contract_line.get("productCode") or "",
            "productName": contract_line.get("productName") or contract_line.get("label") or "",
            "specModel": contract_line.get("specModel") or contract_line.get("specification") or "",
            "brandModel": contract_line.get("brandModel") or "",
            "unit": contract_line.get("unit") or "",
            "perUnitQuantity": 1,
            "quantity": contract_line.get("quantity", 0),
            "remark": contract_line.get("remark") or "",
        })
        materialized.append(fallback)
        covered_source_ids.add(source_id)
        existing_ids.add(fallback["id"])
    return materialized


def _split_confirmation_rows(order: SalesOrderRecord, details: dict) -> list[dict]:
    rows = _normalize_split_product_lines(_stored_split_product_lines(order), details, strict=False)
    return _materialize_contract_fallback_rows(rows, details)


def _dematerialize_contract_fallback_rows(split_rows: list[dict], details: dict) -> list[dict]:
    current_source_ids = set(_contract_product_lines_by_id(details))
    remaining = []
    for raw_row in split_rows:
        if not isinstance(raw_row, dict):
            continue
        row = copy.deepcopy(raw_row)
        if row.get("isContractFallback") is True:
            source_id = str(row.get("sourceContractLineId") or "").strip()
            if source_id in current_source_ids:
                continue
            row.pop("isContractFallback", None)
            row["sourceGroup"] = "other"
        remaining.append(row)
    return _normalize_split_product_lines(
        remaining,
        details,
        previous_details=details,
        strict=False,
    )


def _details_with_split_product_lines(details: dict, rows: list[dict]) -> dict:
    synchronized = dict(details) if isinstance(details, dict) else {}
    synchronized["splitProductLines"] = copy.deepcopy(rows)
    return synchronized


def _product_customization_type(value, index: int) -> str:
    if not isinstance(value, str) or value not in {"custom", "standard"}:
        raise SalesRecordError(f"第{index + 1}条产品定制类型请选择定制或标准", code="PRODUCT_CUSTOMIZATION_INVALID")
    return value


def _replace_order_lines(order: SalesOrderRecord, rows: list[dict]) -> None:
    # Older clients omit this new field. Keep the saved selection for a matching
    # line, while newly added and historical lines default to standard.
    previous_types = {
        line.crm_product_line_id or str(line.id): line.customization_type
        for line in order.lines.all()
    }
    lines = []
    for index, row in enumerate(rows):
        line_id = str(row.get("id") or f"order-line-{uuid.uuid4().hex[:12]}").strip()[:128]
        product_id = str(row.get("productId") or "").strip()[:128]
        quantity = _quantity(row.get("quantity"), f"第{index + 1}条产品数量")
        unit_price = _money(
            row.get("unitPrice", row.get("salePrice", row.get("price"))),
            f"第{index + 1}条产品单价",
        )
        amount = _money(
            (quantity * unit_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
            f"第{index + 1}条产品金额",
        )
        lines.append(SalesOrderLine(
            order=order,
            sort_order=index,
            crm_product_line_id=line_id,
            crm_product_id=product_id,
            kingdee_code=str(row.get("kingdeeCode") or row.get("productCode") or "").strip()[:128],
            product_name=str(row.get("productName") or row.get("label") or "").strip()[:255],
            specification=str(row.get("specModel") or row.get("specification") or "").strip()[:255],
            brand_model=str(row.get("brandModel") or "").strip()[:255],
            customization_type=_product_customization_type(
                row.get("customizationType", previous_types.get(line_id, "standard")), index,
            ),
            unit=str(row.get("unit") or "").strip()[:32],
            quantity=quantity,
            unit_price=unit_price,
            tax_rate=_money(row.get("taxRate"), f"第{index + 1}条产品税率"),
            amount=amount,
            other_note=str(row.get("otherNote") or row.get("remark") or ""),
        ))
    # Keep persisted UUIDs for existing stable external line identities.
    previous = {line.crm_product_line_id or str(line.pk): line for line in order.lines.all()}
    retained = []
    for line in lines:
        old = previous.get(line.crm_product_line_id)
        if old:
            line.id = old.id
        # UUID defaults make a newly constructed model prefer INSERT even when
        # its PK is assigned. Existing source lines must be updated in place.
        line.save(force_update=old is not None)
        retained.append(line.pk)
    order.lines.exclude(pk__in=retained).delete()


def _product_lines_total(rows: list[dict]) -> Decimal:
    total = Decimal("0")
    for index, row in enumerate(rows):
        quantity = _quantity(row.get("quantity"), f"第{index + 1}条产品数量")
        unit_price = _money(
            row.get("unitPrice", row.get("salePrice", row.get("price"))),
            f"第{index + 1}条产品单价",
        )
        line_amount = _money(
            (quantity * unit_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
            f"第{index + 1}条产品金额",
        )
        total = _money(total + line_amount, "合同金额")
    return total


def _sync_order_attachment_metadata(order: SalesOrderRecord, raw_items, request=None) -> None:
    raw_items = raw_items if isinstance(raw_items, list) else []
    if len(raw_items) > ATTACHMENT_MAX_FILES:
        raise SalesRecordError(f"合同附件最多保留{ATTACHMENT_MAX_FILES}个")
    active_row_ids = set()
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        parsed_id = _uuid(str(raw.get("id") or "").strip())
        if parsed_id is None:
            raise SalesRecordError("合同附件编号无效", code="ATTACHMENT_ID_INVALID")
        row = order.stored_attachments.filter(id=parsed_id).first() if parsed_id else None
        if row is None and parsed_id:
            conflicting = SalesRecordAttachment.objects.filter(id=parsed_id).first()
            if conflicting is not None:
                raise SalesRecordError("合同附件已绑定到其他订单", status=409, code="ATTACHMENT_OWNER_CONFLICT")
            row = _adopt_pending_order_attachment(order, parsed_id, request)
        if row is None:
            raise SalesRecordError(
                "合同附件不存在或已失效",
                status=404,
                code="ATTACHMENT_NOT_FOUND",
            )
        row.name = Path(str(raw.get("name") or raw.get("fileName") or row.name or "合同附件")).name[:255]
        uploaded_by_name = str(raw.get("uploadedBy") or "").strip()[:128]
        if uploaded_by_name:
            row.uploaded_by_name = uploaded_by_name
        row.deleted_at = None
        row.deleted_by_id = ""
        row.deleted_by_name = ""
        row.save()
        active_row_ids.add(row.id)
    active_rows = order.stored_attachments.filter(id__in=active_row_ids, deleted_at__isnull=True)
    total_size = active_rows.aggregate(total=Sum("size"))["total"] or 0
    if total_size > ATTACHMENT_MAX_TOTAL_SIZE:
        raise SalesRecordError("合同附件总容量不能超过100MB")
    order.stored_attachments.filter(deleted_at__isnull=True).exclude(id__in=active_row_ids).update(
        deleted_at=timezone.now(),
    )


def _serialize_order(
    order: SalesOrderRecord,
    request=None,
    *,
    include_legacy_customer_labels: bool = True,
) -> dict:
    details = _details(order)
    opportunity = _sanitize_opportunity_snapshot(order.crm_opportunity_snapshot)
    customer = _sanitize_customer_snapshot(order.crm_customer_snapshot)
    stored_split_rows = _stored_split_product_lines(order, details)
    split_rows = (
        stored_split_rows
        if order.split_locked_at
        else _normalize_split_product_lines(
            stored_split_rows,
            details,
            previous_details=details,
            strict=False,
        )
    )
    details = _details_with_split_product_lines(details, split_rows)
    contract_attachments = details.get("attachments") if isinstance(details.get("attachments"), list) else []
    customer_info = customer.get("businessInfo") if isinstance(customer.get("businessInfo"), dict) else {}
    if not customer_info:
        customer_info = customer
    contract_source = "绑定商机" if order.crm_opportunity_id else "直接新增"
    workflow_stage = "归档" if order.archived_at else "拆单" if split_rows else "合同"
    project_info = details.get("projectInfo")
    if not isinstance(project_info, dict):
        # Historical orders display their captured CRM project fields until the
        # user completes and saves the final snapshot. No backfill write here.
        source_project = {**opportunity}
        source_project.setdefault("totalAmount", opportunity.get("amount", ""))
        source_project.setdefault("customerId", order.crm_customer_id or "")
        source_project.setdefault("customerName", order.customer_name or "")
        source_project["projectTime"] = str(source_project.get("projectTime") or source_project.get("expectedCloseDate") or "")[:7]
        project_info = normalize_project_info(source_project, strict=False)
        details["projectInfo"] = project_info
    project_total_amount = project_info.get("totalAmount", 0)
    try:
        project_total_amount = float(project_total_amount or 0)
    except (TypeError, ValueError):
        project_total_amount = 0.0
    from ..services.order_stage_access import application_form_data, application_snapshot, can_edit_application, can_enter_order
    entry_authorized = bool(request is not None and can_enter_order(request, order))
    active = not order.archived_at and order.lifecycle not in {"completed", "cancelled"}
    payload = {
        "capabilities": {"orderReviewVerification": True, "productCustomization": True, "orderStageRestart": True, "independentStageEntry": True},
        "application": application_snapshot(order),
        "canEditApplication": bool(request is not None and can_edit_application(request, order)),
        "canEnterOrder": bool(entry_authorized and active and not order.locked_at),
        "orderReviewVerified": bool(order.locked_at),
        "canVerifyOrderReview": bool(entry_authorized and active and not order.locked_at),
        "canEditOrderContracts": bool(entry_authorized and active),
        "canManageSplit": bool(request is not None and active and _can_edit_order(request, order)),
        "id": _order_id(order),
        "orderNumber": order.business_no,
        "orderLifecycle": order.lifecycle,
        "productionStatus": order.production_status,
        "contractRegisterMode": order.contract_register_mode,
        "contractId": _order_id(order),
        "opportunityId": order.crm_opportunity_id or "",
        "opportunityName": opportunity.get("name") or opportunity.get("opportunityName") or "",
        "contractSource": contract_source,
        "name": order.project_name or "",
        "customerId": order.crm_customer_id or "",
        "customerName": order.customer_name or "",
        "customerFullName": customer_info.get("fullName") or customer.get("fullName") or "",
        "customerBusinessInfo": customer_info,
        "customerProvince": customer.get("province") or details.get("customerProvince") or "",
        "customerCity": customer.get("city") or details.get("customerCity") or "",
        "dealerCustomerId": opportunity.get("dealerCustomerId") or "",
        "dealerCustomerName": "",
        "dealerCustomerProvince": opportunity.get("dealerCustomerProvince") or "",
        "dealerCustomerCity": opportunity.get("dealerCustomerCity") or "",
        "stage": opportunity.get("stage") or "",
        "contractStage": workflow_stage,
        "contractWorkflowStage": workflow_stage,
        "contractLocked": bool(order.locked_at),
        "contractLockedAt": order.locked_at.isoformat() if order.locked_at else "",
        "contractLockedBy": order.locked_by_id or "",
        "contractLockedByName": order.locked_by_name or "",
        "splitLocked": bool(order.split_locked_at),
        "splitLockedAt": order.split_locked_at.isoformat() if order.split_locked_at else "",
        "splitLockedBy": order.split_locked_by_id or "",
        "splitLockedByName": order.split_locked_by_name or "",
        "canUnlockSplit": bool(request is not None and _is_admin(request)),
        "archived": bool(order.archived_at),
        "archivedAt": order.archived_at.isoformat() if order.archived_at else "",
        "archivedBy": order.archived_by_id or "",
        "archivedByName": order.archived_by_name or "",
        "canArchive": bool(request is not None and _can_edit_order(request, order) and not order.archived_at),
        "canUnarchive": bool(request is not None and _can_edit_order(request, order) and order.archived_at),
        "splitProductLines": split_rows,
        "department": opportunity.get("department") or "",
        "owner": order.owner_name or "",
        "ownerUserId": order.owner_user_id or "",
        "businessUserId": order.business_user_id or "",
        "businessUserName": order.business_user_name or "",
        "contractNo": order.order_no or "",
        "contractType": order.contract_type or "标准合同",
        "signingCompany": order.seller_name or "",
        "companyEntityId": order.crm_company_entity_id or "",
        "companyBusinessInfo": (
            order.crm_company_entity_snapshot
            if isinstance(order.crm_company_entity_snapshot, dict)
            else {}
        ),
        "signingDate": _date_text(order.signing_date),
        "contractSigningDate": _date_text(order.signing_date),
        "buyerName": order.buyer_name or "",
        "sellerName": order.seller_name or "",
        "contractAmount": float(order.contract_amount or 0),
        "ourAmount": float(order.contract_amount or 0),
        "projectTotalAmount": project_total_amount,
        "totalAmount": project_total_amount,
        "productCount": order.lines.count(),
        "contractAttachment": contract_attachments,
        "contractDetails": details,
        "auxiliaryExpenses": order.auxiliary_expenses if isinstance(order.auxiliary_expenses, list) else [],
        "details": details,
        "createdAt": order.created_at.isoformat() if order.created_at else "",
        "updatedAt": _revision(order),
        "canEdit": bool(request is not None and _can_edit_order(request, order)),
    }
    draft = application_form_data(order)
    if draft is not None:
        # Unreviewed applications are intentionally incomplete. Expose the same
        # document to both stage forms without creating usable fulfillment rows.
        draft_details = draft.pop("contractDetails", {})
        payload.update(draft)
        payload["contractDetails"] = {**details, **draft_details}
        payload["details"] = payload["contractDetails"]
        payload["buyerName"] = draft.get("buyerName", draft_details.get("buyerName", ""))
        payload["companyBusinessInfo"] = draft.get("companyBusinessInfo", draft_details.get("sellerBusinessInfo", {}))
        payload["productCount"] = len(payload["contractDetails"].get("productLines", []))
        if order.contract_register_mode:
            # Contracts can be registered before review. Their authoritative
            # total must not be hidden by the original application estimate.
            payload["contractAmount"] = float(order.contract_amount or 0)
            payload["contractDetails"].pop("contractAmountOverride", None)
    if not include_legacy_customer_labels:
        payload.pop("customerName", None)
        payload.pop("dealerCustomerName", None)
    return payload


def _apply_order_payload(order: SalesOrderRecord, data: dict, request) -> None:
    actor_id, actor_name = _actor(request)
    from ..services.order_role_candidates import validate_order_people
    from ..services.order_stage_access import application_form_data
    previous_people = application_form_data(order) or {
        "ownerUserId": order.owner_user_id, "owner": order.owner_name,
        "businessUserId": order.business_user_id, "businessUserName": order.business_user_name,
    }
    data = {**data, **validate_order_people(data, previous_people)}
    previous_details = _details(order) if not order._state.adding else {}
    previous_split_rows = _stored_split_product_lines(order, previous_details)
    incoming_details = data.get("contractDetails", data.get("details"))
    if incoming_details is not None and not isinstance(incoming_details, dict):
        raise SalesRecordError("合同明细格式不正确")
    # Contract metadata belongs to its own stage. Review saves may round-trip
    # it, but cannot overwrite independently recorded contract information.
    if not order.locked_at:
        incoming_contract_no = data.get("contractNo", (incoming_details or {}).get("contractNo", order.order_no))
        if order.order_no and not str(incoming_contract_no or "").strip():
            raise SalesRecordError("已录入的合同编号不能为空", code="ORDER_NUMBER_REQUIRED")
        incoming_contract_type = data.get("contractType", order.contract_type or "标准合同")
        incoming_attachments = data.get("contractAttachment", data.get("attachments"))
        if incoming_attachments is None and isinstance(incoming_details, dict):
            incoming_attachments = incoming_details.get("attachments")
        previous_attachments = previous_details.get("attachments", [])
        new_split_rows = data.get("splitProductLines", (incoming_details or {}).get("splitProductLines"))
        if (
            str(incoming_contract_no or "").strip() != str(order.order_no or "").strip()
            or str(incoming_contract_type or "标准合同").strip() != str(order.contract_type or "标准合同").strip()
            or incoming_attachments is not None and incoming_attachments != previous_attachments
            or order._state.adding and new_split_rows
        ):
            raise SalesRecordError("合同信息请在合同录入阶段保存", code="CONTRACT_STAGE_FIELDS_REQUIRED")
    stored_details = _stored_details(order)
    trusted_template_snapshot = normalize_contract_template_snapshot(
        stored_details.get("templateSnapshot")
    )
    details = stored_details
    if isinstance(incoming_details, dict):
        details.update(copy.deepcopy(incoming_details))
    product_rows = data.get("productLines")
    if product_rows is None:
        product_rows = details.get("productLines", previous_details.get("productLines", []))
    if not isinstance(product_rows, list) or any(not isinstance(row, dict) for row in product_rows):
        raise SalesRecordError("合同产品明细格式不正确")
    product_rows = copy.deepcopy(product_rows)
    product_total = _product_lines_total(product_rows)
    if order.contract_register_mode:
        if isinstance(incoming_details, dict) and "contractAmountOverride" in incoming_details:
            raise SalesRecordError("该订单金额由关联合同汇总，请在关联合同中修改", status=409, code="CONTRACT_AMOUNT_MANAGED")
        details.pop("contractAmountOverride", None)
        contract_amount = order.contract_amount
    else:
        try:
            override = manual_contract_amount(details)
        except ValueError as exc:
            raise SalesRecordError(str(exc), code="CONTRACT_AMOUNT_INVALID") from exc
        contract_amount = product_total if override is None else override
        if override is not None:
            details["contractAmountOverride"] = str(override)
    if not order._state.adding and contract_amount < order.contract_amount:
        invoiced = SalesInvoiceAllocation.objects.filter(order=order).exclude(invoice__status="已作废").aggregate(value=Sum("amount"))["value"] or Decimal("0")
        received = SalesPaymentAllocation.objects.filter(order=order, payment__status="已收款").aggregate(value=Sum("amount"))["value"] or Decimal("0")
        if contract_amount < max(invoiced, received):
            raise SalesRecordError("合同金额不能低于已申请/已开票金额或已收款金额", status=409, code="CONTRACT_AMOUNT_IN_USE")
    details["productLines"] = product_rows
    details["amountUppercase"] = format_chinese_amount(contract_amount)
    attachment_rows = data.get("contractAttachment", data.get("attachments"))
    if attachment_rows is None:
        attachment_rows = details.get("attachments", previous_details.get("attachments", []))
    if not isinstance(attachment_rows, list):
        raise SalesRecordError("合同附件格式不正确")
    opportunity_id = str(
        (
            data.get("opportunityId")
            if "opportunityId" in data
            else order.crm_opportunity_id
        )
        or ""
    ).strip()[:128]
    if order.pk and not order._state.adding and hasattr(order, "opportunity_workflow") and opportunity_id != order.crm_opportunity_id:
        raise SalesRecordError("商机已与主订单绑定，不能在订单表单中更换来源", status=409, code="ORDER_SOURCE_LOCKED")
    if opportunity_id and SalesOrderRecord.objects.filter(crm_opportunity_id=opportunity_id, deleted_at__isnull=True).exclude(pk=order.pk).exists():
        raise SalesRecordError("该商机已有关联订单，请打开原订单", status=409, code="OPPORTUNITY_ALREADY_ORDERED")
    opportunity_snapshot = _sanitize_opportunity_snapshot(order.crm_opportunity_snapshot)
    opportunity_reference = {}
    snapshot_id = str(opportunity_snapshot.get("id") or opportunity_snapshot.get("opportunityId") or "").strip()
    if opportunity_id and snapshot_id != opportunity_id:
        opportunity_payload = _crm_reference_json(request, f"opportunities/{opportunity_id}")
        opportunity_item = _reference_item(opportunity_payload)
        resolved_id = str(opportunity_item.get("id") or opportunity_item.get("opportunityId") or "").strip()
        if not opportunity_item or resolved_id != opportunity_id:
            raise SalesRecordError("商机不存在或当前账号无权查看", status=404, code="OPPORTUNITY_NOT_FOUND")
        opportunity_reference = opportunity_item
        opportunity_snapshot = _sanitize_opportunity_snapshot(opportunity_item)
    elif not opportunity_id:
        opportunity_snapshot = {}
    project_name = str(
        data.get("projectName")
        or data.get("name")
        or opportunity_snapshot.get("name")
        or opportunity_snapshot.get("opportunityName")
        or order.project_name
        or ""
    ).strip()
    if not project_name:
        raise SalesRecordError("请填写项目名称")
    customer_id = str(
        data.get("customerId")
        or opportunity_snapshot.get("customerId")
        or order.crm_customer_id
        or ""
    ).strip()[:128]
    if not customer_id:
        raise SalesRecordError("请选择客户")
    customer_info = data.get("customerBusinessInfo") if isinstance(data.get("customerBusinessInfo"), dict) else {}
    existing_customer_info = (
        order.crm_customer_snapshot.get("businessInfo")
        if isinstance(order.crm_customer_snapshot, dict)
        and isinstance(order.crm_customer_snapshot.get("businessInfo"), dict)
        else {}
    )
    if not customer_info:
        customer_info = existing_customer_info
    if not customer_info and isinstance(opportunity_snapshot.get("customerBusinessInfo"), dict):
        customer_info = opportunity_snapshot["customerBusinessInfo"]
    customer_snapshot = _sanitize_customer_snapshot(order.crm_customer_snapshot)
    customer_snapshot.update({
        "id": customer_id,
        "province": str(data.get("customerProvince") or opportunity_snapshot.get("customerProvince") or "").strip(),
        "city": str(data.get("customerCity") or opportunity_snapshot.get("customerCity") or "").strip(),
        "businessInfo": customer_info,
    })
    if opportunity_id:
        opportunity_snapshot.update({
            "id": opportunity_id,
            "name": str(data.get("opportunityName") or opportunity_snapshot.get("name") or project_name).strip(),
            "stage": str(data.get("stage") or opportunity_snapshot.get("stage") or "").strip(),
        })
    order.project_name = project_name[:255]
    order.crm_opportunity_id = opportunity_id
    order.crm_opportunity_snapshot = opportunity_snapshot
    order.crm_customer_id = customer_id
    order.customer_name = str(
        data.get("customerName")
        or opportunity_reference.get("customerName")
        or opportunity_reference.get("customerShortName")
        or order.customer_name
        or ""
    ).strip()[:255]
    order.crm_customer_snapshot = _sanitize_customer_snapshot(customer_snapshot)
    effective_id, effective_name = _owner(request)
    order.owner_user_id = str(data.get("ownerUserId") or order.owner_user_id or effective_id).strip()[:64]
    order.owner_name = str(data.get("owner") or order.owner_name or effective_name).strip()[:255]
    order.business_user_id = str(data.get("businessUserId") or order.business_user_id or effective_id).strip()[:64]
    order.business_user_name = str(data.get("businessUserName") or order.business_user_name or effective_name).strip()[:255]
    if "contractNo" in data:
        contract_no = data.get("contractNo")
    elif isinstance(incoming_details, dict) and "contractNo" in incoming_details:
        contract_no = incoming_details.get("contractNo")
    else:
        contract_no = order.order_no
    if order.order_no and not str(contract_no or "").strip():
        raise SalesRecordError("已录入的合同编号不能为空", code="ORDER_NUMBER_REQUIRED")
    order.order_no = str(contract_no or "").strip()[:128]
    order.contract_type = str(data.get("contractType") or order.contract_type or "标准合同").strip()[:32]
    seller_name = str(data.get("sellerName") or data.get("signingCompany") or order.seller_name or "").strip()[:255]
    company_snapshot = data.get("companyBusinessInfo")
    if not isinstance(company_snapshot, dict):
        company_snapshot = details.get("sellerBusinessInfo") if isinstance(details.get("sellerBusinessInfo"), dict) else None
    company_id = str(
        data.get("companyEntityId")
        or (company_snapshot or {}).get("id")
        or order.crm_company_entity_id
        or ""
    ).strip()[:128]
    company_id, company_name, resolved_snapshot = _company_reference(
        request,
        company_id,
        seller_name,
        company_snapshot if company_snapshot is not None else order.crm_company_entity_snapshot,
    )
    order.crm_company_entity_snapshot = _order_bank_snapshot(
        request, order, company_id, company_name, resolved_snapshot, company_snapshot,
    )
    order.crm_company_entity_id = company_id
    order.seller_name = company_name or seller_name
    order.buyer_name = str(data.get("buyerName") or details.get("buyerName") or order.buyer_name or "").strip()[:255]
    order.signing_date = _date(data.get("signingDate", data.get("contractSigningDate", _date_text(order.signing_date))), "签订日期")
    order.contract_amount = contract_amount
    split_rows = previous_split_rows
    if order._state.adding:
        candidate_rows = data.get("splitProductLines", details.get("splitProductLines", []))
        split_rows = candidate_rows if isinstance(candidate_rows, list) else []
    if not order.split_locked_at:
        split_rows = _normalize_split_product_lines(
            split_rows,
            details,
            previous_details=previous_details,
            strict=False,
        )
    if not order._state.adding:
        _assert_split_products_cover_active_shipments(order, _materialize_contract_fallback_rows(split_rows, details))
    order.split_product_lines = split_rows
    if order._state.adding:
        details["templateSnapshot"] = contract_template_snapshot()
    elif trusted_template_snapshot:
        details["templateSnapshot"] = trusted_template_snapshot
    else:
        details["templateSnapshot"] = default_contract_template_snapshot()
    order.details = _canonical_details(details)
    order._pending_product_lines = product_rows
    order._pending_attachment_rows = copy.deepcopy(attachment_rows)
    auxiliary = data.get("auxiliaryExpenses", order.auxiliary_expenses)
    if not isinstance(auxiliary, list):
        raise SalesRecordError("辅助费用格式不正确")
    order.auxiliary_expenses = auxiliary
    order.updated_by_id = actor_id
    order.updated_by_name = actor_name


def _contract_collection(request):
    if request.method == "GET":
        queryset = SalesOrderRecord.objects.filter(deleted_at__isnull=True).order_by("-updated_at", "id")
        keyword = str(request.GET.get("q") or "").strip()
        project_name = str(request.GET.get("projectName") or "").strip()
        buyer_name = str(request.GET.get("buyerName") or "").strip()
        contract_no = str(request.GET.get("contractNo") or "").strip()
        contract_type = str(request.GET.get("contractType") or "").strip()
        seller_name = str(request.GET.get("sellerName") or "").strip()
        signing_date = str(request.GET.get("signingDate") or "").strip()
        contract_amount_raw = str(request.GET.get("contractAmount") or "").strip()
        product_count_raw = str(request.GET.get("productCount") or "").strip()
        owner = str(request.GET.get("owner") or "").strip()
        business_user = str(request.GET.get("businessUser") or "").strip()
        numeric_filters = {}
        for parameter, raw_value, label in (("contractAmount", contract_amount_raw, "合同金额"),):
            if not raw_value:
                continue
            try:
                normalized_value = Decimal(raw_value)
            except (InvalidOperation, TypeError, ValueError):
                return _error(SalesRecordError(f"{label}筛选值格式不正确", code="INVALID_FILTER"))
            if not normalized_value.is_finite() or normalized_value < 0 or normalized_value > MONEY_MAX:
                return _error(SalesRecordError(f"{label}筛选值格式不正确", code="INVALID_FILTER"))
            numeric_filters[parameter] = normalized_value
        product_count = None
        if product_count_raw:
            if not re.fullmatch(r"\d+", product_count_raw):
                return _error(SalesRecordError("产品数量筛选值必须是非负整数", code="INVALID_FILTER"))
            product_count = int(product_count_raw)
        if keyword:
            queryset = queryset.filter(
                Q(business_no__icontains=keyword)
                | Q(order_no__icontains=keyword)
                | Q(project_name__icontains=keyword)
                | Q(buyer_name__icontains=keyword)
                | Q(owner_name__icontains=keyword)
            )
        if project_name:
            queryset = queryset.filter(project_name__icontains=project_name)
        if buyer_name:
            queryset = queryset.filter(buyer_name__icontains=buyer_name)
        if contract_no:
            queryset = queryset.filter(Q(business_no__icontains=contract_no) | Q(order_no__icontains=contract_no))
        if contract_type:
            contract_type_filter = Q(contract_type__icontains=contract_type)
            if contract_type.casefold() in "标准合同".casefold():
                contract_type_filter |= Q(contract_type="")
            queryset = queryset.filter(contract_type_filter)
        if seller_name:
            queryset = queryset.filter(seller_name__icontains=seller_name)
        if signing_date:
            queryset = queryset.filter(signing_date__icontains=signing_date)
        if "contractAmount" in numeric_filters:
            queryset = queryset.filter(contract_amount=numeric_filters["contractAmount"])
        if product_count is not None:
            queryset = queryset.annotate(filter_product_count=Count("lines")).filter(
                filter_product_count=product_count,
            )
        if owner:
            queryset = queryset.filter(
                Q(owner_name__icontains=owner) | Q(owner_user_id__icontains=owner),
            )
        if business_user:
            queryset = queryset.filter(
                Q(business_user_name__icontains=business_user)
                | Q(business_user_id__icontains=business_user),
            )
        try:
            progress_filters = _order_progress_filters(request)
        except SalesRecordError as exc:
            return _error(exc)
        workflow_in_progress_stage = str(
            request.GET.get("workflowInProgressStage") or ""
        ).strip()
        if (
            workflow_in_progress_stage
            and workflow_in_progress_stage not in WORKFLOW_IN_PROGRESS_STAGE_KEYS
        ):
            return _error(SalesRecordError(
                "workflowInProgressStage筛选值无效",
                code="INVALID_FILTER",
            ))
        include_workflow_overview = str(
            request.GET.get("includeWorkflowOverview") or ""
        ).strip().casefold() in {"1", "true", "yes", "on"}
        workflow_order_ids = (
            _workflow_in_progress_order_ids(request)
            if include_workflow_overview or workflow_in_progress_stage
            else None
        )
        if workflow_in_progress_stage:
            queryset = queryset.filter(
                pk__in=workflow_order_ids[workflow_in_progress_stage],
            )
        response_extra = (
            {"workflowInProgressCounts": _workflow_in_progress_counts(
                request,
                order_ids_by_stage=workflow_order_ids,
            )}
            if include_workflow_overview
            else None
        )
        response_extra = {**(response_extra or {}), "capabilities": {"manualContractAmount": True, "orderProjectInfo": True, "orderReviewVerification": True, "productCustomization": True}}
        queryset = _with_order_summary_prefetch(queryset)
        if progress_filters:
            summaries = [
                _shipment_contract_summary(
                    row,
                    request,
                    include_legacy_customer_labels=False,
                )
                for row in queryset
            ]
            return _paged_values(
                [row for row in summaries if _matches_order_progress_filters(row, progress_filters)],
                request,
                extra=response_extra,
            )
        return _paged(
            queryset,
            request,
            lambda row: _shipment_contract_summary(
                row,
                request,
                include_legacy_customer_labels=False,
            ),
            extra=response_extra,
        )
    from ..services.order_stage_access import can_enter_order
    if not can_enter_order(request):
        return _error(SalesRecordError("订单录入由商务办理，业务员请先提交订单申请", status=403, code="ORDER_ENTRY_FORBIDDEN"))
    data = _body(request)
    # Older clients keep their creation URL, but every new order starts as an
    # application and must later pass the normal commercial confirmation.
    from .order_applications import _save_application
    try:
        return _save_application(request, data)
    except IntegrityError as exc:
        if data.get("opportunityId") and SalesOrderRecord.objects.filter(crm_opportunity_id=data["opportunityId"], deleted_at__isnull=True).exists():
            return _error(SalesRecordError("该商机已有关联订单，请打开原订单", status=409, code="OPPORTUNITY_ALREADY_ORDERED"))
        return _error(SalesRecordError("合同编号已存在", status=409, code="ORDER_NUMBER_CONFLICT"))


def _contract_item(request, public_id: str):
    from ..procurement_bridge.protocol import BridgeError
    from ..procurement_bridge.split_return import confirm_return, visible_split_return_summary

    order = _find_order(public_id)
    if order is None:
        return _error(SalesRecordError("订单不存在", status=404, code="ORDER_NOT_FOUND"))
    if request.method == "GET":
        if request.GET.get("checkSplitProcurementDates") == "1":
            from ..services.order_stage_restart import can_manage_stage
            if not (_can_edit_order(request, order) or can_manage_stage(request, order, "split")):
                return _error(SalesRecordError("当前账号无权办理此订单拆单", status=403, code="ORDER_FORBIDDEN"))
            from ..procurement_bridge.split_confirmation import date_issues
            details = _details(order)
            rows = _split_confirmation_rows(order, details)
            response = JsonResponse({
                "splitConfirmationIssues": date_issues(order, rows, details),
                "splitProcurementReturn": visible_split_return_summary(order, request),
            })
            response["Cache-Control"] = "private, no-store"
            return response
        return JsonResponse({
            "item": {**_shipment_contract_summary(order, request), "splitProcurementReturn": visible_split_return_summary(order, request)},
            "capabilities": {"orderReviewVerification": True},
        })
    from ..services.order_stage_access import can_enter_order
    data = _body(request) if request.method != "DELETE" else {}
    action = str(data.get("action") or "").strip()
    entry_actions = {"", "verify_order_review", "lock_contract", "unlock_contract", "save_contract_info", "save_contract_number", "save_contract_attachments"}
    entry_request = request.method != "DELETE" and action in entry_actions
    from ..services.order_stage_restart import CONFIRMATION_ACTIONS, can_manage_stage, is_restarted, record_stage_action
    stage_request = action in CONFIRMATION_ACTIONS
    stage = str(data.get("stage") or "")
    if not (_can_edit_order(request, order) or (entry_request and can_enter_order(request, order)) or (stage_request and can_manage_stage(request, order, stage))):
        return _error(SalesRecordError("当前账号无权修改该订单", status=403, code="ORDER_FORBIDDEN"))
    if request.method == "DELETE":
        try:
            with transaction.atomic():
                locked = _find_order(public_id, for_update=True)
                if locked is None:
                    raise SalesRecordError("订单不存在", status=404, code="ORDER_NOT_FOUND")
                if not _can_edit_order(request, locked):
                    raise SalesRecordError(
                        "当前账号无权修改该订单",
                        status=403,
                        code="ORDER_FORBIDDEN",
                    )
                if hasattr(locked, "opportunity_workflow") or locked.registered_contracts.filter(deleted_at__isnull=True).exists():
                    raise SalesRecordError("已关联商机或合同的主订单不能删除，请使用取消或结单", status=409, code="ORDER_HAS_RELATIONS")
                if locked.locked_at:
                    raise SalesRecordError("已锁单订单不能删除", status=409, code="ORDER_LOCKED")
                if locked.shipments.filter(status=SalesShipmentRecord.STATUS_ACTIVE).exists():
                    raise SalesRecordError("已有发货记录的订单不能删除", status=409, code="ORDER_HAS_SHIPMENTS")
                actor_id, actor_name = _actor(request)
                locked.deleted_at = timezone.now()
                locked.deleted_by_id = actor_id
                locked.deleted_by_name = actor_name
                locked.save(update_fields=["deleted_at", "deleted_by_id", "deleted_by_name", "updated_at"])
        except SalesRecordError as exc:
            return _error(exc)
        return JsonResponse({"deleted": True, "id": public_id})
    try:
        with transaction.atomic():
            locked = _find_order(public_id, for_update=True)
            if locked is None:
                raise SalesRecordError("订单不存在", status=404, code="ORDER_NOT_FOUND")
            if not (_can_edit_order(request, locked) or (entry_request and can_enter_order(request, locked)) or (stage_request and can_manage_stage(request, locked, stage))):
                raise SalesRecordError(
                    "当前账号无权修改该订单",
                    status=403,
                    code="ORDER_FORBIDDEN",
                )
            if not stage_request and action not in entry_actions | {"save_split_products", "lock_split_products", "unlock_split_products", "archive_contract", "unarchive_contract"}:
                raise SalesRecordError("不支持的订单操作", code="ORDER_ACTION_INVALID")
            if entry_request and not can_enter_order(request, locked):
                raise SalesRecordError("订单和合同录入由负责商务办理", status=403, code="ORDER_ENTRY_FORBIDDEN")
            if locked.lifecycle in {"completed", "cancelled"} and not stage_request and action not in {"archive_contract", "unarchive_contract"}:
                raise SalesRecordError("请先重新打开订单后修改", status=409, code="ORDER_CLOSED")
            from ..services.order_stage_access import application_reviewed, application_snapshot, validate_application_review
            verification_request = action in {"verify_order_review", "lock_contract"}
            reviewing_application = entry_request and (not action or verification_request) and bool(application_snapshot(locked)) and not application_reviewed(locked)
            if (action in {"archive_contract", "unarchive_contract", "save_contract_info", "save_contract_number", "save_contract_attachments"} or stage_request or verification_request or reviewing_application) and not str(
                data.get("updatedAt") or ""
            ).strip():
                raise SalesRecordError(
                    "缺少订单版本，请刷新后重试",
                    code="SALES_RECORD_REVISION_REQUIRED",
                )
            _check_revision(data, locked, "订单")
            actor_id, actor_name = _actor(request)
            return_resolution = None
            if action == "lock_split_products" or (action == "confirm_stage" and stage == "split"):
                return_resolution = confirm_return(locked, request, data)
            if stage_request:
                if action == "confirm_stage" and stage == "split":
                    details = _details(locked)
                    split_rows = _split_confirmation_rows(locked, details)
                    if not split_rows:
                        raise SalesRecordError("暂无合同产品或拆单结果，不能确认", code="SPLIT_PRODUCTS_EMPTY")
                    _validate_split_product_quantities(split_rows)
                    _assert_split_products_cover_active_shipments(locked, split_rows)
                    locked.split_product_lines = split_rows
                    from ..procurement_bridge.split_confirmation import validate_dates
                    validate_dates(locked, split_rows, details)
                record_stage_action(locked, request, action, stage, _shipment_contract_summary(locked, request),
                                    data.get("disposition"), return_resolution=return_resolution)
            elif action == "unlock_contract":
                raise SalesRecordError("订单核验通过后不能解除确认锁定", status=409, code="ORDER_REVIEW_LOCKED")
            elif action == "unlock_split_products":
                if not _is_admin(request):
                    raise SalesRecordError(
                        "只有系统管理员或应用管理员可以解除拆单锁定",
                        status=403,
                        code="SPLIT_PRODUCTS_UNLOCK_FORBIDDEN",
                    )
                if not locked.split_locked_at:
                    raise SalesRecordError(
                        "拆单结果当前未锁定",
                        status=409,
                        code="SPLIT_PRODUCTS_NOT_LOCKED",
                    )
                details = _details(locked)
                split_rows = _dematerialize_contract_fallback_rows(
                    _stored_split_product_lines(locked, details),
                    details,
                )
                _assert_split_products_cover_active_shipments(
                    locked,
                    _materialize_contract_fallback_rows(split_rows, details),
                )
                locked.split_product_lines = split_rows
                locked.split_locked_at = None
                locked.split_locked_by_id = ""
                locked.split_locked_by_name = ""
            elif action == "lock_split_products":
                if locked.split_locked_at and not is_restarted(locked, "split"):
                    raise SalesRecordError(
                        "拆单结果已经锁定",
                        status=409,
                        code="SPLIT_PRODUCTS_LOCKED",
                    )
                details = _details(locked)
                split_rows = _split_confirmation_rows(locked, details)
                if not split_rows:
                    raise SalesRecordError(
                        "暂无合同产品或拆单结果，不能锁定",
                        status=400,
                        code="SPLIT_PRODUCTS_EMPTY",
                    )
                _validate_split_product_quantities(split_rows)
                _assert_split_products_cover_active_shipments(locked, split_rows)
                locked.split_product_lines = split_rows
                from ..procurement_bridge.split_confirmation import validate_dates
                validate_dates(locked, split_rows, details)
                lock_time = timezone.now()
                locked.split_locked_at = lock_time
                locked.split_locked_by_id = actor_id
                locked.split_locked_by_name = actor_name
                from ..services.order_execution import execution_history
                confirmation = {"stage": "split", "stageLabel": "拆单", "confirmed": True}
                if return_resolution:
                    confirmation["procurementReturnResolution"] = return_resolution
                execution_history(locked, request, "confirm_stage", {}, confirmation)
            elif action == "save_split_products":
                if locked.split_locked_at and not is_restarted(locked, "split"):
                    raise SalesRecordError(
                        "拆单结果已锁定，请先解除锁定",
                        status=409,
                        code="SPLIT_PRODUCTS_LOCKED",
                    )
                rows = data.get("splitProductLines")
                details = _details(locked)
                normalized_rows = _normalize_split_product_lines(
                    rows,
                    details,
                    previous_details=details,
                    strict=True,
                )
                _assert_split_products_cover_active_shipments(
                    locked,
                    _materialize_contract_fallback_rows(normalized_rows, details),
                )
                locked.split_product_lines = normalized_rows
            elif action == "save_contract_info":
                contract_no = str(data.get("contractNo") or "").strip()
                contract_type = str(data.get("contractType") or "").strip()
                if not contract_no or len(contract_no) > 128:
                    raise SalesRecordError("请填写128字以内的合同编号", code="ORDER_NUMBER_REQUIRED")
                if contract_type not in {"标准合同", "非标合同", "标准微调合同", "标准合同（改）"}:
                    raise SalesRecordError("请选择合同种类", code="CONTRACT_TYPE_REQUIRED")
                attachments = data.get("attachments")
                if not isinstance(attachments, list):
                    raise SalesRecordError("合同附件格式不正确")
                from ..services.order_execution import execution_history
                execution_history(locked, request, "save_contract_info",
                                  {"contractNo": locked.order_no, "contractType": locked.contract_type},
                                  {"contractNo": contract_no, "contractType": contract_type})
                locked.order_no = contract_no
                locked.contract_type = contract_type
                locked._pending_attachment_rows = copy.deepcopy(attachments)
            elif action == "save_contract_attachments":
                attachments = data.get("attachments")
                if not isinstance(attachments, list):
                    raise SalesRecordError("合同附件格式不正确")
                locked._pending_attachment_rows = copy.deepcopy(attachments)
            elif action == "save_contract_number":
                contract_no = str(data.get("contractNo") or "").strip()
                if not contract_no:
                    raise SalesRecordError(
                        "合同编号不能为空",
                        code="ORDER_NUMBER_REQUIRED",
                    )
                if len(contract_no) > 128:
                    raise SalesRecordError(
                        "合同编号不能超过128个字符",
                        code="ORDER_NUMBER_TOO_LONG",
                    )
                locked.order_no = contract_no
            elif action == "archive_contract":
                if locked.archived_at:
                    raise SalesRecordError(
                        "订单已经归档",
                        status=409,
                        code="ORDER_ALREADY_ARCHIVED",
                    )
                locked.archived_at = timezone.now()
                locked.archived_by_id = actor_id
                locked.archived_by_name = actor_name
                from ..services.order_execution import execution_history
                execution_history(locked, request, "confirm_stage", {}, {"stage": "archive", "stageLabel": "归档", "confirmed": True})
            elif action == "unarchive_contract":
                if not locked.archived_at:
                    raise SalesRecordError(
                        "订单当前未归档",
                        status=409,
                        code="ORDER_NOT_ARCHIVED",
                    )
                locked.archived_at = None
                locked.archived_by_id = ""
                locked.archived_by_name = ""
            else:
                if locked.locked_at:
                    raise SalesRecordError("订单核验通过，确认资料不可再修改", status=409, code="ORDER_REVIEW_LOCKED")
                if reviewing_application or verification_request:
                    validate_application_review(data)
                _apply_order_payload(locked, data, request)
                if reviewing_application:
                    from ..services.order_execution import execution_history
                    execution_history(locked, request, "review_order", {}, {"applicationSubmittedAt": application_snapshot(locked).get("submittedAt", "")})
                if verification_request:
                    locked.locked_at = timezone.now()
                    locked.locked_by_id = actor_id
                    locked.locked_by_name = actor_name
                    from ..services.order_execution import execution_history
                    execution_history(locked, request, "verify_order_review", {"verified": False}, {"verified": True})
            locked.updated_by_id = actor_id
            locked.updated_by_name = actor_name
            locked.save()
            if not action or action in {"verify_order_review", "lock_contract"}:
                _replace_order_lines(locked, locked._pending_product_lines)
            if hasattr(locked, "_pending_attachment_rows"):
                _sync_order_attachment_metadata(locked, locked._pending_attachment_rows, request)
            from ..procurement_bridge.automatic import enqueue
            from ..procurement_bridge.preparation import actor as procurement_actor
            if action == "lock_split_products" or action == "confirm_stage" and stage == "split":
                enqueue(locked, procurement_actor(request), reason='confirmation')
            order = locked
    except IntegrityError:
        return _error(SalesRecordError("合同编号已存在", status=409, code="ORDER_NUMBER_CONFLICT"))
    except SalesRecordError as exc:
        return _error(exc)
    except BridgeError as exc:
        return _error(exc, status=exc.status, code=exc.code)
    return JsonResponse({
        "item": {**_shipment_contract_summary(order, request), "splitProcurementReturn": visible_split_return_summary(order, request)},
        "capabilities": {"orderReviewVerification": True},
    })


def _active_shipment_rows(order: SalesOrderRecord):
    prefetched = getattr(order, "_active_shipments", None)
    if prefetched is not None:
        return list(prefetched)
    return list(
        order.shipments.filter(status=SalesShipmentRecord.STATUS_ACTIVE).prefetch_related("lines")
    )


def _active_shipped(order: SalesOrderRecord, *, excluding=None) -> dict[str, Decimal]:
    prefetched = getattr(order, "_active_shipments", None)
    if prefetched is not None:
        excluded_id = getattr(excluding, "pk", None)
        totals: dict[str, Decimal] = {}
        for shipment in prefetched:
            if excluded_id is not None and shipment.pk == excluded_id:
                continue
            for row in shipment.lines.all():
                line_id = str(row.crm_product_line_id or "").strip()
                if line_id:
                    totals[line_id] = totals.get(line_id, Decimal("0")) + Decimal(
                        row.shipped_quantity or 0
                    )
        return totals
    queryset = SalesShipmentLine.objects.filter(
        shipment__order=order,
        shipment__status=SalesShipmentRecord.STATUS_ACTIVE,
    )
    if excluding is not None:
        queryset = queryset.exclude(shipment=excluding)
    totals: dict[str, Decimal] = {}
    for row in queryset.values("crm_product_line_id").annotate(total=Sum("shipped_quantity")):
        line_id = str(row["crm_product_line_id"] or "").strip()
        if line_id:
            totals[line_id] = totals.get(line_id, Decimal("0")) + Decimal(row["total"] or 0)
    return totals


def _shipment_split_products(order: SalesOrderRecord) -> list[dict]:
    """Return the same persisted and fallback rows shown in the split result."""
    details = _details(order)
    rows = _normalize_split_product_lines(
        _stored_split_product_lines(order, details),
        details,
        previous_details=details,
        strict=False,
    )
    materialized = _materialize_contract_fallback_rows(rows, details)
    return [
        row
        for row in materialized
        if isinstance(row, dict) and str(row.get("id") or "").strip()
    ]


def _shipment_split_quantity(row: dict, index: int, *, strict: bool) -> Decimal:
    try:
        return _quantity(row.get("quantity"), f"第{index + 1}项拆单产品数量")
    except SalesRecordError:
        if strict:
            raise
        return Decimal("0")


def _legacy_shipment_mapping_is_identity(row: dict, index: int) -> bool:
    if row.get("isContractFallback") is True:
        return True
    source = row.get("sourceContractLineSnapshot")
    if not isinstance(source, dict):
        return False
    required_values = (row.get("perUnitQuantity"), row.get("quantity"), source.get("quantity"))
    if any(value in (None, "") for value in required_values):
        return False
    try:
        per_unit = _quantity(row.get("perUnitQuantity"), f"第{index + 1}项每套数量")
        split_quantity = _shipment_split_quantity(row, index, strict=True)
        source_quantity = _quantity(source.get("quantity"), "来源合同产品数量")
    except SalesRecordError:
        return False
    return per_unit == Decimal("1.000") and split_quantity == source_quantity


def _active_shipped_for_split_products(
    order: SalesOrderRecord,
    rows: list[dict],
    *,
    excluding=None,
) -> tuple[dict[str, Decimal], set[str]]:
    """Map old contract-line shipment references only when the mapping is unambiguous."""
    return _map_shipped_totals_to_split_products(
        rows,
        _active_shipped(order, excluding=excluding),
    )


def _map_shipped_totals_to_split_products(
    rows: list[dict],
    raw_totals: dict[str, Decimal],
) -> tuple[dict[str, Decimal], set[str]]:
    """Apply the canonical legacy-reference mapping to pre-aggregated quantities."""
    row_ids = {
        str(row.get("id") or "").strip()
        for row in rows
        if isinstance(row, dict) and str(row.get("id") or "").strip()
    }
    rows_by_source: dict[str, list[tuple[dict, int]]] = {}
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        row_id = str(row.get("id") or "").strip()
        source_id = str(row.get("sourceContractLineId") or "").strip()
        if row_id and source_id:
            rows_by_source.setdefault(source_id, []).append((row, index))

    mapped: dict[str, Decimal] = {}
    ambiguous_sources: set[str] = set()
    for stored_line_id, shipped_quantity in raw_totals.items():
        if stored_line_id in row_ids:
            mapped[stored_line_id] = mapped.get(stored_line_id, Decimal("0")) + shipped_quantity
            continue
        candidates = rows_by_source.get(stored_line_id, [])
        if len(candidates) == 1 and _legacy_shipment_mapping_is_identity(*candidates[0]):
            candidate_id = str(candidates[0][0].get("id") or "").strip()
            mapped[candidate_id] = mapped.get(candidate_id, Decimal("0")) + shipped_quantity
        else:
            ambiguous_sources.add(stored_line_id)
    return mapped, ambiguous_sources


def _assert_split_products_cover_active_shipments(order: SalesOrderRecord, rows: list[dict]) -> None:
    shipped = _active_shipped(order)
    if not shipped:
        return
    normalized = {
        str(row.get("id") or "").strip(): (row, index)
        for index, row in enumerate(rows)
        if isinstance(row, dict) and str(row.get("id") or "").strip()
    }
    by_source: dict[str, list[tuple[dict, int]]] = {}
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        source_id = str(row.get("sourceContractLineId") or "").strip()
        if source_id:
            by_source.setdefault(source_id, []).append((row, index))
    for split_line_id, shipped_quantity in shipped.items():
        if shipped_quantity <= 0:
            continue
        entry = normalized.get(split_line_id)
        if entry is None:
            legacy_candidates = by_source.get(split_line_id, [])
            if len(legacy_candidates) > 1 or (
                len(legacy_candidates) == 1
                and not _legacy_shipment_mapping_is_identity(*legacy_candidates[0])
            ):
                raise SalesRecordError(
                    "该合同产品存在历史发货，拆成多个产品前需先完成发货对账",
                    status=409,
                    code="LEGACY_SHIPMENT_MAPPING_REQUIRED",
                )
            if len(legacy_candidates) == 1:
                entry = legacy_candidates[0]
        if entry is None:
            raise SalesRecordError(
                "已有发货记录的拆单产品不能删除",
                status=409,
                code="SPLIT_PRODUCT_HAS_SHIPMENTS",
            )
        row, index = entry
        available = _shipment_split_quantity(row, index, strict=True)
        if available < shipped_quantity:
            name = str(row.get("productName") or "拆单产品").strip()
            raise SalesRecordError(
                f"{name}的数量不能小于已发数量{shipped_quantity:g}",
                status=409,
                code="SPLIT_PRODUCT_QUANTITY_BELOW_SHIPPED",
            )


def _shipment_contract_summary(
    order: SalesOrderRecord,
    request,
    *,
    include_legacy_customer_labels: bool = True,
) -> dict:
    base = _serialize_order(
        order,
        request,
        include_legacy_customer_labels=include_legacy_customer_labels,
    )
    finance_summary = _order_finance_summary(order)
    split_products = _shipment_split_products(order)
    shipped, ambiguous_sources = _active_shipped_for_split_products(order, split_products)
    products = []
    total = Decimal("0")
    sent = Decimal("0")
    for index, line in enumerate(split_products):
        line_id = str(line.get("id") or "").strip()
        quantity = _shipment_split_quantity(line, index, strict=False)
        source_snapshot = (
            line.get("sourceContractLineSnapshot")
            if isinstance(line.get("sourceContractLineSnapshot"), dict)
            else {}
        )
        line_sent = max(Decimal("0"), shipped.get(line_id, Decimal("0")))
        remaining = max(Decimal("0"), quantity - line_sent)
        total += quantity
        products.append({
            "productLineId": line_id,
            "splitProductLineId": line_id,
            "sourceContractLineId": str(line.get("sourceContractLineId") or ""),
            "sourceContractProductName": str(
                source_snapshot.get("productName") or source_snapshot.get("name") or ""
            ),
            "sourceGroup": str(line.get("sourceGroup") or ""),
            "productId": line.get("productId") or None,
            "kingdeeCode": str(line.get("kingdeeCode") or ""),
            "productName": str(line.get("productName") or ""),
            "specModel": str(line.get("specModel") or ""),
            "brandModel": str(line.get("brandModel") or ""),
            "unit": str(line.get("unit") or ""),
            "contractQuantity": float(quantity),
            "splitQuantity": float(quantity),
            "shippedQuantity": float(line_sent),
            "remainingQuantity": float(remaining),
            "fullyShipped": bool(quantity > 0 and remaining <= 0),
        })
    sent = sum(shipped.values(), Decimal("0"))
    remaining = max(Decimal("0"), total - sent)
    active_shipments = _active_shipment_rows(order)
    last_date = max(
        (shipment.shipment_date for shipment in active_shipments if shipment.shipment_date),
        default=None,
    )
    fully = bool(products and total > 0 and remaining <= 0)
    payload = {
        **base,
        **finance_summary,
        "hasRegisteredContract": _has_registered_contract(order),
        "shipmentStatus": "已发完" if fully else "待发货" if products else "未配置产品",
        "hasProducts": bool(products),
        "fullyShipped": fully,
        "canShip": bool(order.lifecycle not in {"completed", "cancelled"} and base["canEdit"] and products and remaining > 0 and not ambiguous_sources),
        "shipmentDisabledReason": (
            "该订单存在无法自动归属到拆单产品的历史发货，请先完成发货对账"
            if ambiguous_sources else ""
        ),
        "requiresShipmentReconciliation": bool(ambiguous_sources),
        "totalProductQuantity": float(total),
        "shippedProductQuantity": float(sent),
        "remainingProductQuantity": float(remaining),
        "shipmentProgressPercent": _progress_percent(sent, total),
        "shipmentCount": len(active_shipments),
        "lastShipmentDate": _date_text(last_date),
        "shipmentProducts": products,
    }
    from ..services.order_stage_restart import workflow_state
    payload["stageWorkflow"] = workflow_state(order, request, payload)
    return payload


def _order_finance_summary(order: SalesOrderRecord) -> dict:
    invoice_allocations = getattr(order, "_active_invoice_allocations", None)
    if invoice_allocations is None:
        invoice_allocations = SalesInvoiceAllocation.objects.select_related("invoice").filter(
            order=order,
            invoice__status__in=(
                SalesInvoiceRecord.STATUS_APPLICATION,
                SalesInvoiceRecord.STATUS_ISSUED,
            ),
        )
    invoice_completed = Decimal("0")
    invoice_pending = Decimal("0")
    for allocation in invoice_allocations:
        amount = Decimal(allocation.amount or 0)
        if allocation.invoice.status == SalesInvoiceRecord.STATUS_ISSUED:
            invoice_completed += amount
        elif allocation.invoice.status == SalesInvoiceRecord.STATUS_APPLICATION:
            invoice_pending += amount

    payment_allocations = getattr(order, "_received_payment_allocations", None)
    if payment_allocations is None:
        payment_allocations = SalesPaymentAllocation.objects.filter(
            order=order,
            payment__status=SalesPaymentRecord.STATUS_RECEIVED,
        )
    payment_completed = sum(
        (Decimal(allocation.amount or 0) for allocation in payment_allocations),
        Decimal("0"),
    )

    expense_allocations = getattr(order, "_active_expense_allocations", None)
    if expense_allocations is None:
        expense_allocations = SalesExpenseAllocation.objects.filter(
            order=order,
            target_level=SalesExpenseAllocation.TARGET_ORDER,
            expense__deleted_at__isnull=True,
            amount__gt=0,
        )
    expense_completed = sum(
        (Decimal(allocation.amount or 0) for allocation in expense_allocations),
        Decimal("0"),
    )
    contract_amount = Decimal(order.contract_amount or 0)
    return {
        "invoiceCompletedAmount": float(invoice_completed),
        "invoicePendingAmount": float(invoice_pending),
        "invoiceProgressPercent": _progress_percent(invoice_completed, contract_amount),
        "paymentCompletedAmount": float(payment_completed),
        "paymentProgressPercent": _progress_percent(payment_completed, contract_amount),
        "expenseCompletedAmount": float(expense_completed),
        "expenseProgressPercent": _progress_percent(expense_completed, contract_amount),
    }


def _serialize_attachment(row: SalesRecordAttachment, owner_id: str, route: str) -> dict:
    payload = {
        "id": str(row.id),
        "name": row.name or "",
        "size": int(row.size or 0),
        "contentType": row.content_type or "application/octet-stream",
        "uploadedAt": row.uploaded_at.isoformat() if row.uploaded_at else "",
        "uploadedBy": row.uploaded_by_name or row.uploaded_by_id or "",
    }
    if row.storage_key:
        suffix = route if route.endswith("/attachment") else f"{route}/{str(row.id)}"
        payload["url"] = f"/api/production-order-new/crm-parity/{suffix}"
    return payload


def _shipment_attachments(item: SalesShipmentRecord) -> list[dict]:
    return [
        _serialize_attachment(row, _shipment_id(item), "shipments/{}/attachments".format(_shipment_id(item)))
        for row in item.stored_attachments.filter(deleted_at__isnull=True)
    ]


def _order_customer_business_info(order: SalesOrderRecord | None) -> dict:
    if order is None or not isinstance(order.crm_customer_snapshot, dict):
        return {}
    nested = order.crm_customer_snapshot.get("businessInfo")
    return copy.deepcopy(nested if isinstance(nested, dict) else order.crm_customer_snapshot)


def _serialize_shipment(item: SalesShipmentRecord, request=None) -> dict:
    order = item.order
    contract_line_ids = {
        str(line.crm_product_line_id or line.id)
        for line in order.lines.all()
    } if order is not None else set()
    customer = (
        copy.deepcopy(item.crm_customer_snapshot)
        if isinstance(item.crm_customer_snapshot, dict) and item.crm_customer_snapshot
        else _order_customer_business_info(order)
    )
    company = (
        copy.deepcopy(item.crm_company_entity_snapshot)
        if isinstance(item.crm_company_entity_snapshot, dict) and item.crm_company_entity_snapshot
        else copy.deepcopy(order.crm_company_entity_snapshot)
        if order is not None and isinstance(order.crm_company_entity_snapshot, dict)
        else {}
    )
    customer_id = item.crm_customer_id or (order.crm_customer_id if order is not None else "")
    customer_name = item.customer_name or (order.customer_name if order is not None else "")
    company_id = item.crm_company_entity_id or (
        order.crm_company_entity_id if order is not None else ""
    )
    company_name = item.company_name or (order.seller_name if order is not None else "")
    items = [{
        "id": str(row.id),
        "itemId": str(row.id),
        "productLineId": row.crm_product_line_id or "",
        "splitProductLineId": row.crm_product_line_id or "",
        "sourceContractLineId": row.source_contract_line_id or "",
        "sourceGroup": (
            "contract"
            if order is not None and row.source_contract_line_id in contract_line_ids
            else "other"
        ),
        "productId": row.crm_product_id or None,
        "kingdeeCode": row.kingdee_code or "",
        "productName": row.product_name or "",
        "specModel": row.specification or "",
        "brandModel": row.brand_model or "",
        "unit": row.unit or "",
        "contractQuantity": float(row.order_quantity_snapshot or 0),
        "splitQuantity": float(row.order_quantity_snapshot or 0),
        "quantity": float(row.shipped_quantity or 0),
        "shippedQuantity": float(row.shipped_quantity or 0),
    } for row in item.lines.all()]
    is_contract_shipment = order is not None
    return {
        "id": _shipment_id(item),
        "shipmentId": _shipment_id(item),
        "contractId": _order_id(order) if order is not None else "",
        "contractNo": order.order_no if order is not None else "",
        "projectName": order.project_name if order is not None else "",
        "hasContract": is_contract_shipment,
        "isContractShipment": is_contract_shipment,
        "customerId": customer_id or "",
        "customerName": customer_name or "",
        "customerShortName": customer_name or "",
        "customerFullName": str(customer.get("fullName") or ""),
        "customerBusinessInfo": customer,
        "companyEntityId": company_id or "",
        "companyName": company_name or "",
        "companyBusinessInfo": company,
        "ourCompanyId": company_id or "",
        "ourCompanyName": company_name or "",
        "ourCompanyBusinessInfo": company,
        "shipmentDate": _date_text(item.shipment_date),
        "logisticsCompany": item.logistics_company or "",
        "trackingNo": item.tracking_no or "",
        "actualFreight": float(item.actual_freight or 0),
        "registrar": item.registrar or "",
        "deliveryAddress": item.delivery_address or "",
        "note": item.note or "",
        "attachments": _shipment_attachments(item),
        "status": item.status,
        "items": items,
        "products": items,
        "totalQuantity": float(sum((Decimal(row.shipped_quantity or 0) for row in item.lines.all()), Decimal("0"))),
        "ownerUserId": item.owner_user_id or item.created_by_id or "",
        "ownerName": item.owner_name or item.created_by_name or item.created_by_id or "",
        "createdBy": item.created_by_id or "",
        "createdByName": item.created_by_name or item.created_by_id or "",
        "updatedBy": item.updated_by_id or "",
        "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedAt": _revision(item),
        "canEdit": bool(request is not None and _can_edit_record(request, item)),
    }


def _shipment_party_values(data: dict, order: SalesOrderRecord | None, current=None) -> dict:
    current_customer_id = str(getattr(current, "crm_customer_id", "") or "").strip()
    current_customer_name = str(getattr(current, "customer_name", "") or "").strip()
    current_customer_snapshot = (
        copy.deepcopy(current.crm_customer_snapshot)
        if current is not None and isinstance(current.crm_customer_snapshot, dict)
        else {}
    )
    current_company_id = str(getattr(current, "crm_company_entity_id", "") or "").strip()
    current_company_name = str(getattr(current, "company_name", "") or "").strip()
    current_company_snapshot = (
        copy.deepcopy(current.crm_company_entity_snapshot)
        if current is not None and isinstance(current.crm_company_entity_snapshot, dict)
        else {}
    )

    if order is not None:
        customer_id = str(order.crm_customer_id or "").strip()[:128]
        customer_name = str(order.customer_name or "").strip()[:255]
        company_id = str(order.crm_company_entity_id or "").strip()[:128]
        company_name = str(order.seller_name or "").strip()[:255]

        submitted_customer_id = str(
            data.get("customerId", data.get("crmCustomerId", "")) or ""
        ).strip()[:128]
        submitted_company_id = str(
            data.get("companyEntityId", data.get("ourCompanyId", "")) or ""
        ).strip()[:128]
        if submitted_customer_id and submitted_customer_id != customer_id:
            raise SalesRecordError(
                "所选客户与订单客户不一致",
                status=409,
                code="SHIPMENT_CUSTOMER_MISMATCH",
            )
        if submitted_company_id and submitted_company_id != company_id:
            raise SalesRecordError(
                "所选我司主体与订单我司主体不一致",
                status=409,
                code="SHIPMENT_COMPANY_MISMATCH",
            )
        return {
            "customer_id": customer_id,
            "customer_name": customer_name,
            "customer_snapshot": _order_customer_business_info(order),
            "company_id": company_id,
            "company_name": company_name,
            "company_snapshot": (
                copy.deepcopy(order.crm_company_entity_snapshot)
                if isinstance(order.crm_company_entity_snapshot, dict)
                else {}
            ),
        }

    order_customer_id = str(getattr(order, "crm_customer_id", "") or "").strip()
    submitted_customer_id = str(
        data.get("customerId", data.get("crmCustomerId", current_customer_id)) or ""
    ).strip()[:128]
    if order is not None and submitted_customer_id and order_customer_id and submitted_customer_id != order_customer_id:
        raise SalesRecordError(
            "所选客户与订单客户不一致",
            status=409,
            code="SHIPMENT_CUSTOMER_MISMATCH",
        )
    customer_id = submitted_customer_id or order_customer_id
    customer_name = str(
        data.get("customerName", data.get("customer", current_customer_name))
        or (order.customer_name if order is not None else "")
        or ""
    ).strip()[:255]
    if "customerBusinessInfo" in data and not isinstance(data.get("customerBusinessInfo"), dict):
        raise SalesRecordError("客户工商信息格式不正确")
    customer_snapshot = (
        copy.deepcopy(data["customerBusinessInfo"])
        if isinstance(data.get("customerBusinessInfo"), dict)
        else current_customer_snapshot
        or _order_customer_business_info(order)
    )

    company_id = str(
        data.get(
            "companyEntityId",
            data.get("ourCompanyId", current_company_id),
        )
        or (order.crm_company_entity_id if order is not None else "")
        or ""
    ).strip()[:128]
    company_name = str(
        data.get(
            "companyName",
            data.get("ourCompanyName", current_company_name),
        )
        or (order.seller_name if order is not None else "")
        or ""
    ).strip()[:255]
    submitted_company_snapshot = data.get(
        "companyBusinessInfo",
        data.get("ourCompanyBusinessInfo"),
    )
    if submitted_company_snapshot is not None and not isinstance(submitted_company_snapshot, dict):
        raise SalesRecordError("我司主体工商信息格式不正确")
    if isinstance(submitted_company_snapshot, dict):
        company_snapshot = copy.deepcopy(submitted_company_snapshot)
    elif current_company_snapshot:
        company_snapshot = current_company_snapshot
    elif order is not None and isinstance(order.crm_company_entity_snapshot, dict):
        company_snapshot = copy.deepcopy(order.crm_company_entity_snapshot)
    else:
        company_snapshot = {}

    if order is None:
        if not customer_id:
            raise SalesRecordError("请选择客户", code="SHIPMENT_CUSTOMER_REQUIRED")
        if not customer_name:
            raise SalesRecordError("客户名称不能为空", code="SHIPMENT_CUSTOMER_NAME_REQUIRED")
        if not company_id:
            raise SalesRecordError("请选择我司主体", code="SHIPMENT_COMPANY_REQUIRED")
        if not company_name:
            raise SalesRecordError("我司主体名称不能为空", code="SHIPMENT_COMPANY_NAME_REQUIRED")
    if customer_id:
        customer_snapshot.setdefault("id", customer_id)
    if customer_name:
        customer_snapshot.setdefault("shortName", customer_name)
    if company_id:
        company_snapshot.setdefault("id", company_id)
    if company_name:
        company_snapshot.setdefault("companyName", company_name)
    return {
        "customer_id": customer_id,
        "customer_name": customer_name,
        "customer_snapshot": customer_snapshot,
        "company_id": company_id,
        "company_name": company_name,
        "company_snapshot": company_snapshot,
    }


def _contractless_shipment_lines(
    raw_items: list[dict],
    *,
    current=None,
) -> list[tuple[dict, Decimal, Decimal, int]]:
    current_line_ids = {
        str(row.id): str(row.crm_product_line_id or "").strip()
        for row in current.lines.all()
    } if current is not None else {}
    seen_line_ids = set()
    normalized = []
    for index, raw in enumerate(raw_items):
        if not isinstance(raw, dict):
            raise SalesRecordError("发货产品格式不正确")
        product_name = str(raw.get("productName") or raw.get("name") or "").strip()
        if not product_name:
            raise SalesRecordError(
                f"请填写第{index + 1}项产品名称",
                code="SHIPMENT_PRODUCT_NAME_REQUIRED",
            )
        quantity = _quantity(
            raw.get("quantity", raw.get("shippedQuantity")),
            f"第{index + 1}项发货数量",
            positive=True,
        )
        item_id = str(raw.get("itemId") or raw.get("id") or "").strip()
        line_id = str(
            raw.get("productLineId")
            or raw.get("splitProductLineId")
            or current_line_ids.get(item_id)
            or f"non-contract-{uuid.uuid4().hex}"
        ).strip()[:128]
        if line_id in seen_line_ids:
            raise SalesRecordError(
                "同一无合同发货产品不能重复添加",
                code="SHIPMENT_PRODUCT_LINE_DUPLICATE",
            )
        seen_line_ids.add(line_id)
        normalized.append(({
            "id": line_id,
            "productId": str(raw.get("productId") or "").strip()[:128],
            "sourceContractLineId": "",
            "kingdeeCode": str(raw.get("kingdeeCode") or raw.get("productCode") or "").strip()[:128],
            "productName": product_name[:255],
            "specModel": str(raw.get("specModel") or raw.get("specification") or "").strip()[:255],
            "brandModel": str(raw.get("brandModel") or raw.get("brand") or "").strip()[:255],
            "unit": str(raw.get("unit") or "").strip()[:32],
        }, Decimal("0"), quantity, index))
    return normalized


def _shipment_values(
    data: dict,
    order: SalesOrderRecord | None,
    *,
    current=None,
    default_registrar: str = "",
):
    shipment_date = _date(data.get("shipmentDate", _date_text(getattr(current, "shipment_date", None))), "发货日期", required=True)
    raw_items = data.get("items", data.get("products"))
    if raw_items is None and current is not None:
        raw_items = [{
            "splitProductLineId": row.crm_product_line_id,
            "productId": row.crm_product_id,
            "kingdeeCode": row.kingdee_code,
            "productName": row.product_name,
            "specModel": row.specification,
            "brandModel": row.brand_model,
            "unit": row.unit,
            "quantity": row.shipped_quantity,
        } for row in current.lines.all()]
    if not isinstance(raw_items, list) or not raw_items:
        raise SalesRecordError("请至少选择一个发货产品")
    if len(raw_items) > 100:
        raise SalesRecordError("单次发货最多选择100项产品")
    if order is None:
        normalized = _contractless_shipment_lines(raw_items, current=current)
    else:
        split_rows = _shipment_split_products(order)
        lines = {str(row.get("id") or "").strip(): (row, index) for index, row in enumerate(split_rows)}
        already, ambiguous_sources = _active_shipped_for_split_products(
            order,
            split_rows,
            excluding=current,
        )
        if ambiguous_sources:
            raise SalesRecordError(
                "该订单存在无法自动归属到拆单产品的历史发货，请先完成发货对账",
                status=409,
                code="LEGACY_SHIPMENT_MAPPING_REQUIRED",
            )
        seen = set()
        normalized = []
        for index, raw in enumerate(raw_items):
            if not isinstance(raw, dict):
                raise SalesRecordError("发货产品格式不正确")
            line_id = str(raw.get("splitProductLineId") or raw.get("productLineId") or "").strip()
            entry = lines.get(line_id)
            if entry is None:
                raise SalesRecordError(f"第{index + 1}项发货产品不存在或已被拆单结果移除")
            if line_id in seen:
                raise SalesRecordError("同一拆单产品不能重复发货")
            seen.add(line_id)
            line, split_index = entry
            available = _shipment_split_quantity(line, split_index, strict=True)
            quantity = _quantity(
                raw.get("quantity", raw.get("shippedQuantity")),
                f"第{index + 1}项发货数量",
                positive=True,
            )
            remaining = max(Decimal("0"), available - already.get(line_id, Decimal("0")))
            if quantity > remaining:
                raise SalesRecordError(
                    f"{line.get('productName') or '产品'}本次发货数量超过待发数量{remaining:g}",
                    status=409,
                    code="SHIPMENT_QUANTITY_EXCEEDED",
                )
            normalized.append((line, available, quantity, index))
    registrar_fallback = getattr(current, "registrar", "") if current is not None else default_registrar
    registrar = str(data.get("registrar", registrar_fallback) or "").strip()[:128]
    if current is None and not registrar:
        registrar = str(default_registrar or "").strip()[:128]
    parties = _shipment_party_values(data, order, current=current)
    return {
        "shipment_date": shipment_date,
        "logistics_company": str(data.get("logisticsCompany", getattr(current, "logistics_company", "")) or "").strip()[:128],
        "tracking_no": str(data.get("trackingNo", getattr(current, "tracking_no", "")) or "").strip()[:128],
        "actual_freight": _money(
            data.get("actualFreight", getattr(current, "actual_freight", 0)),
            "实际运费",
        ),
        "registrar": registrar,
        "delivery_address": str(data.get("deliveryAddress", getattr(current, "delivery_address", "")) or "").strip()[:2000],
        "note": str(data.get("note", getattr(current, "note", "")) or "").strip()[:5000],
        "lines": normalized,
        **parties,
    }


def _replace_shipment_lines(item: SalesShipmentRecord, rows) -> None:
    item.lines.all().delete()
    SalesShipmentLine.objects.bulk_create([
        SalesShipmentLine(
            shipment=item,
            crm_product_line_id=str(line.get("id") or "").strip()[:128],
            crm_product_id=str(line.get("productId") or "").strip()[:128],
            source_contract_line_id=str(line.get("sourceContractLineId") or "").strip()[:128],
            kingdee_code=str(line.get("kingdeeCode") or "").strip()[:128],
            product_name=str(line.get("productName") or "").strip()[:255],
            specification=str(line.get("specModel") or "").strip()[:255],
            brand_model=str(line.get("brandModel") or "").strip()[:255],
            unit=str(line.get("unit") or "").strip()[:32],
            order_quantity_snapshot=available,
            shipped_quantity=quantity,
            sort_order=index,
        ) for line, available, quantity, index in rows
    ])


def _progress_percent(numerator: Decimal, denominator: Decimal) -> float:
    numerator = max(Decimal("0"), Decimal(numerator or 0))
    denominator = Decimal(denominator or 0)
    if denominator <= 0:
        return 0.0
    value = (numerator * Decimal("100") / denominator).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )
    return float(value)


def _has_registered_contract(order):
    if hasattr(order, "_stage_has_registered_contract"):
        return order._stage_has_registered_contract
    return order.registered_contracts.filter(deleted_at__isnull=True).exists()


def _annotate_registered_contract(queryset):
    return queryset.annotate(_stage_has_registered_contract=Exists(
        ContractRegister.objects.filter(order_id=OuterRef("pk"), deleted_at__isnull=True),
    ))


def _with_order_summary_prefetch(queryset):
    return _annotate_registered_contract(queryset).prefetch_related(
        "lines",
        Prefetch(
            "stored_attachments",
            queryset=SalesRecordAttachment.objects.filter(deleted_at__isnull=True),
            to_attr="_active_order_attachments",
        ),
        Prefetch(
            "shipments",
            queryset=SalesShipmentRecord.objects.filter(
                status=SalesShipmentRecord.STATUS_ACTIVE,
            ).prefetch_related("lines"),
            to_attr="_active_shipments",
        ),
        Prefetch(
            "invoice_allocations",
            queryset=SalesInvoiceAllocation.objects.select_related("invoice").filter(
                invoice__status__in=(
                    SalesInvoiceRecord.STATUS_APPLICATION,
                    SalesInvoiceRecord.STATUS_ISSUED,
                ),
            ),
            to_attr="_active_invoice_allocations",
        ),
        Prefetch(
            "payment_record_allocations",
            queryset=SalesPaymentAllocation.objects.filter(
                payment__status=SalesPaymentRecord.STATUS_RECEIVED,
            ),
            to_attr="_received_payment_allocations",
        ),
        Prefetch(
            "sales_expense_allocations",
            queryset=SalesExpenseAllocation.objects.filter(
                target_level=SalesExpenseAllocation.TARGET_ORDER,
                expense__deleted_at__isnull=True,
                amount__gt=0,
            ),
            to_attr="_active_expense_allocations",
        ),
    )


def _order_progress_filters(request) -> dict[str, str]:
    parameters = {
        "shipmentProgress": {"not_started", "in_progress", "completed"},
        "invoiceProgress": {"not_started", "in_progress", "completed"},
        "paymentProgress": {"not_started", "in_progress", "completed"},
        "expensePresence": {"none", "present"},
    }
    filters = {}
    for parameter, allowed in parameters.items():
        value = str(request.GET.get(parameter) or "").strip()
        if not value:
            continue
        if value not in allowed:
            raise SalesRecordError(
                f"{parameter}筛选值无效",
                code="INVALID_FILTER",
            )
        filters[parameter] = value
    return filters


def _completion_progress_state(completed, total, *, pending=0) -> str:
    completed = Decimal(str(completed or 0))
    total = Decimal(str(total or 0))
    if total > 0 and completed >= total:
        return "completed"
    if completed > 0 or Decimal(str(pending or 0)) > 0:
        return "in_progress"
    return "not_started"


def _matches_order_progress_filters(summary: dict, filters: dict[str, str]) -> bool:
    states = {
        "shipmentProgress": _completion_progress_state(
            summary.get("shippedProductQuantity"),
            summary.get("totalProductQuantity"),
        ),
        "invoiceProgress": _completion_progress_state(
            summary.get("invoiceCompletedAmount"),
            summary.get("contractAmount"),
            pending=summary.get("invoicePendingAmount"),
        ),
        "paymentProgress": _completion_progress_state(
            summary.get("paymentCompletedAmount"),
            summary.get("contractAmount"),
        ),
        "expensePresence": (
            "present" if Decimal(str(summary.get("expenseCompletedAmount") or 0)) > 0 else "none"
        ),
    }
    return all(states[parameter] == value for parameter, value in filters.items())


WORKFLOW_IN_PROGRESS_STAGE_KEYS = (
    "contract",
    "split",
    "production",
    "shipping",
    "invoice",
    "payment",
    "expense",
    "archive",
)


def _workflow_in_progress_order_ids(request) -> dict[str, set[object]]:
    from ..services.order_stage_restart import stage_progress

    order_ids_by_stage = {key: set() for key in WORKFLOW_IN_PROGRESS_STAGE_KEYS}
    orders = _annotate_registered_contract(
        SalesOrderRecord.objects.filter(deleted_at__isnull=True).exclude(lifecycle="cancelled")
    ).only(
        "id", "contract_amount", "locked_at", "split_locked_at", "split_product_lines",
        "archived_at", "production_status", "execution_history", "details", "order_no",
        "crm_company_entity_id", "lifecycle",
    ).annotate(
        stage_has_shipment=Exists(SalesShipmentRecord.objects.filter(
            order_id=OuterRef("pk"), status=SalesShipmentRecord.STATUS_ACTIVE,
        )),
        stage_has_invoice=Exists(SalesInvoiceAllocation.objects.filter(
            order_id=OuterRef("pk"), amount__gt=0,
            invoice__status__in=(SalesInvoiceRecord.STATUS_APPLICATION, SalesInvoiceRecord.STATUS_ISSUED),
        )),
        stage_has_payment=Exists(SalesPaymentAllocation.objects.filter(
            order_id=OuterRef("pk"), amount__gt=0, payment__status=SalesPaymentRecord.STATUS_RECEIVED,
        )),
        stage_has_expense=Exists(SalesExpenseAllocation.objects.filter(
            order_id=OuterRef("pk"), amount__gt=0, target_level=SalesExpenseAllocation.TARGET_ORDER,
            expense__deleted_at__isnull=True,
        )),
    )
    for order in orders:
        stages = stage_progress(order, {
            "contractAttachment": (order.details or {}).get("attachments"),
            "hasRegisteredContract": _has_registered_contract(order),
            "shipmentCount": order.stage_has_shipment,
            "invoiceCompletedAmount": order.stage_has_invoice,
            "paymentCompletedAmount": order.stage_has_payment,
            "expenseCompletedAmount": order.stage_has_expense,
        })
        for stage, ids in order_ids_by_stage.items():
            if stages[stage]["state"] == "current" and (order.lifecycle != "completed" or stages[stage]["restarted"]):
                ids.add(order.pk)
    return order_ids_by_stage


def _workflow_in_progress_counts(
    request,
    *,
    order_ids_by_stage: dict[str, set[object]] | None = None,
) -> dict[str, int]:
    resolved = order_ids_by_stage or _workflow_in_progress_order_ids(request)
    return {
        key: len(resolved.get(key, set()))
        for key in WORKFLOW_IN_PROGRESS_STAGE_KEYS
    }


def _shipment_contracts(request):
    queryset = _with_order_summary_prefetch(_shipment_contract_visible_queryset(
        request,
        SalesOrderRecord.objects.filter(deleted_at__isnull=True),
    )).order_by("-updated_at")
    keyword = str(request.GET.get("q") or "").strip()
    contract_id = str(request.GET.get("contractId") or "").strip()
    order_no = str(request.GET.get("orderNo") or "").strip()
    customer_id = str(
        request.GET.get("customerId")
        or request.GET.get("crmCustomerId")
        or ""
    ).strip()
    if keyword:
        queryset = queryset.filter(
            Q(order_no__icontains=keyword) | Q(project_name__icontains=keyword) | Q(customer_name__icontains=keyword)
        )
    if contract_id:
        order = _find_order(contract_id)
        queryset = queryset.filter(pk=order.pk) if order else queryset.none()
    if order_no:
        queryset = queryset.filter(order_no=order_no)
    if customer_id:
        queryset = queryset.filter(crm_customer_id=customer_id)
    return _paged(queryset, request, lambda row: _shipment_contract_summary(row, request))


def _shipments_collection(request):
    if request.method == "GET":
        queryset = _shipment_visible_queryset(
            request,
            SalesShipmentRecord.objects.select_related("order").prefetch_related(
                "lines",
                "stored_attachments",
            ),
        ).order_by("-shipment_date", "-created_at")
        keyword = str(request.GET.get("q") or "").strip()
        status = str(request.GET.get("status") or "").strip()
        contract_id = str(request.GET.get("contractId") or "").strip()
        order_no = str(request.GET.get("orderNo") or "").strip()
        customer_id = str(
            request.GET.get("customerId")
            or request.GET.get("crmCustomerId")
            or ""
        ).strip()
        if keyword:
            queryset = queryset.filter(
                Q(tracking_no__icontains=keyword)
                | Q(registrar__icontains=keyword)
                | Q(customer_name__icontains=keyword)
                | Q(company_name__icontains=keyword)
                | Q(order__order_no__icontains=keyword)
                | Q(order__project_name__icontains=keyword)
                | Q(order__customer_name__icontains=keyword)
                | Q(lines__product_name__icontains=keyword)
            ).distinct()
        if status:
            queryset = queryset.filter(status=status)
        if contract_id:
            order = _find_order(contract_id)
            queryset = queryset.filter(order=order) if order else queryset.none()
        if order_no:
            queryset = queryset.filter(order__order_no=order_no)
        if customer_id:
            queryset = queryset.filter(
                Q(crm_customer_id=customer_id)
                | Q(crm_customer_id="", order__crm_customer_id=customer_id)
            )
        return _paged(queryset, request, lambda row: _serialize_shipment(row, request))
    if not _permission_user_id(request):
        return _error(SalesRecordError(
            "当前账号没有发货登记权限",
            status=403,
            code="SHIPMENT_ACCESS_FORBIDDEN",
        ))
    data = _body(request)
    contract_id = str(data.get("contractId") or "").strip()
    order = _find_order(contract_id) if contract_id else None
    if contract_id and order is None:
        return _error(SalesRecordError("订单不存在", status=404, code="ORDER_NOT_FOUND"))
    if order is not None and not _can_edit_order(request, order):
        return _error(SalesRecordError("当前账号无权登记该订单发货", status=403, code="ORDER_FORBIDDEN"))
    actor_id, actor_name = _actor(request)
    owner_user_id, owner_name = _owner(request)
    try:
        with transaction.atomic():
            locked_order = _find_order(_order_id(order), for_update=True) if order is not None else None
            if order is not None and locked_order is None:
                raise SalesRecordError("订单不存在", status=404, code="ORDER_NOT_FOUND")
            _require_open_order(locked_order)
            values = _shipment_values(data, locked_order, default_registrar=actor_name or actor_id)
            item = SalesShipmentRecord.objects.create(
                order=locked_order,
                owner_user_id=owner_user_id,
                owner_name=owner_name,
                crm_customer_id=values["customer_id"],
                crm_customer_snapshot=values["customer_snapshot"],
                customer_name=values["customer_name"],
                crm_company_entity_id=values["company_id"],
                crm_company_entity_snapshot=values["company_snapshot"],
                company_name=values["company_name"],
                shipment_date=values["shipment_date"],
                logistics_company=values["logistics_company"],
                tracking_no=values["tracking_no"],
                actual_freight=values["actual_freight"],
                registrar=values["registrar"],
                delivery_address=values["delivery_address"],
                note=values["note"],
                created_by_id=actor_id,
                created_by_name=actor_name,
                updated_by_id=actor_id,
                updated_by_name=actor_name,
            )
            _replace_shipment_lines(item, values["lines"])
    except SalesRecordError as exc:
        return _error(exc)
    return JsonResponse({"item": _serialize_shipment(item, request)}, status=201)


def _shipment_item(request, public_id: str):
    item = _find_record(SalesShipmentRecord, public_id)
    if item is None:
        return _error(SalesRecordError("发货记录不存在", status=404, code="SHIPMENT_NOT_FOUND"))
    if request.method == "GET":
        if not _can_view_shipment(request, item):
            return _error(SalesRecordError("发货记录不存在", status=404, code="SHIPMENT_NOT_FOUND"))
        return JsonResponse({"item": _serialize_shipment(item, request)})
    if not _can_edit_record(request, item):
        return _error(SalesRecordError("当前账号无权修改该发货记录", status=403, code="SHIPMENT_FORBIDDEN"))
    data = {} if request.method == "DELETE" else _body(request)
    try:
        with transaction.atomic():
            locked_order = (
                _find_order(_order_id(item.order), for_update=True)
                if item.order_id
                else None
            )
            if item.order_id and locked_order is None:
                raise SalesRecordError("订单不存在", status=404, code="ORDER_NOT_FOUND")
            _require_open_order(locked_order)
            locked = _find_record(SalesShipmentRecord, public_id, for_update=True)
            if locked is None:
                raise SalesRecordError("发货记录不存在", status=404, code="SHIPMENT_NOT_FOUND")
            if not _can_edit_record(request, locked):
                raise SalesRecordError(
                    "当前账号无权修改该发货记录",
                    status=403,
                    code="SHIPMENT_FORBIDDEN",
                )
            if locked.status != SalesShipmentRecord.STATUS_ACTIVE:
                raise SalesRecordError("发货记录已作废", status=409, code="SHIPMENT_VOID")
            actor_id, actor_name = _actor(request)
            if request.method == "DELETE":
                locked.status = SalesShipmentRecord.STATUS_VOID
                locked.voided_at = timezone.now()
                locked.voided_by_id = actor_id
                locked.voided_by_name = actor_name
            else:
                _check_revision(data, locked, "发货记录")
                current_contract_id = _order_id(locked.order) if locked.order_id else ""
                if "contractId" in data and str(data.get("contractId") or "").strip() != current_contract_id:
                    raise SalesRecordError("已保存的发货记录不能更换订单")
                values = _shipment_values(data, locked_order, current=locked)
                for key in (
                    "shipment_date",
                    "logistics_company",
                    "tracking_no",
                    "actual_freight",
                    "registrar",
                    "delivery_address",
                    "note",
                ):
                    setattr(locked, key, values[key])
                locked.crm_customer_id = values["customer_id"]
                locked.crm_customer_snapshot = values["customer_snapshot"]
                locked.customer_name = values["customer_name"]
                locked.crm_company_entity_id = values["company_id"]
                locked.crm_company_entity_snapshot = values["company_snapshot"]
                locked.company_name = values["company_name"]
                _replace_shipment_lines(locked, values["lines"])
            locked.updated_by_id = actor_id
            locked.updated_by_name = actor_name
            locked.save()
            item = locked
    except SalesRecordError as exc:
        return _error(exc)
    return JsonResponse({"item": _serialize_shipment(item, request), "voided": item.status == SalesShipmentRecord.STATUS_VOID})


def _attachment_root() -> Path:
    root = Path(getattr(settings, "FINANCE_ATTACHMENT_ROOT", settings.BASE_DIR / "finance_attachments")) / "sales-records"
    root.mkdir(parents=True, exist_ok=True)
    return root.resolve()


def _attachment_path(row: SalesRecordAttachment) -> Path | None:
    if not row.storage_key:
        return None
    root = _attachment_root()
    candidate = (root / row.storage_key).resolve()
    return candidate if candidate == root or root in candidate.parents else None


def _pending_order_attachment_directory(pending_id: uuid.UUID) -> Path:
    return _attachment_root() / "_pending-order" / str(pending_id)


def _pending_order_attachment_metadata(pending_id: uuid.UUID) -> tuple[dict, Path] | tuple[None, None]:
    metadata_path = _pending_order_attachment_directory(pending_id) / "metadata.json"
    try:
        payload = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None, None
    return (payload, metadata_path) if isinstance(payload, dict) else (None, None)


def _store_pending_order_upload(uploaded, request, opportunity_id: str) -> dict:
    name, declared_size, content_type = _validate_upload(uploaded)
    actor_id, actor_name = _actor(request)
    pending_id = uuid.uuid4()
    extension = re.sub(r"[^A-Za-z0-9.]", "", Path(name).suffix)[:16]
    directory = _pending_order_attachment_directory(pending_id)
    directory.mkdir(parents=True, exist_ok=False)
    target = directory / f"content{extension}"
    metadata_path = directory / "metadata.json"
    digest = hashlib.sha256()
    actual_size = 0
    try:
        with target.open("xb") as output:
            for chunk in uploaded.chunks():
                actual_size += len(chunk)
                if actual_size > ATTACHMENT_MAX_SIZE:
                    raise SalesRecordError(f"附件「{name}」不能超过10MB")
                digest.update(chunk)
                output.write(chunk)
        if actual_size <= 0:
            raise SalesRecordError(f"附件「{name}」内容为空")
        metadata = {
            "id": str(pending_id),
            "name": name[:255],
            "storageKey": str(target.relative_to(_attachment_root())).replace("\\", "/"),
            "contentType": content_type[:128],
            "size": actual_size,
            "declaredSize": declared_size,
            "sha256": digest.hexdigest(),
            "uploadedById": actor_id,
            "uploadedBy": actor_name,
            "uploadedAt": timezone.now().isoformat(),
            "opportunityId": str(opportunity_id or "").strip()[:128],
        }
        with metadata_path.open("x", encoding="utf-8") as output:
            json.dump(metadata, output, ensure_ascii=False, separators=(",", ":"))
        return {
            "id": metadata["id"],
            "name": metadata["name"],
            "size": metadata["size"],
            "contentType": metadata["contentType"],
            "uploadedAt": metadata["uploadedAt"],
            "uploadedBy": metadata["uploadedBy"],
        }
    except Exception:
        metadata_path.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
        try:
            directory.rmdir()
        except OSError:
            pass
        raise


def _pending_order_attachment_endpoint(request, opportunity_id: str):
    from ..services.order_stage_access import can_enter_order
    if not can_enter_order(request):
        return _error(SalesRecordError("合同附件由商务录入", status=403, code="ORDER_ENTRY_FORBIDDEN"))
    uploads = request.FILES.getlist("files") or request.FILES.getlist("file")
    if not uploads:
        return _error(SalesRecordError("请选择要上传的附件"))
    if len(uploads) > ATTACHMENT_MAX_FILES:
        return _error(SalesRecordError(f"合同附件最多上传{ATTACHMENT_MAX_FILES}个"))
    try:
        for upload in uploads:
            _validate_upload(upload)
    except SalesRecordError as exc:
        return _error(exc)
    incoming = sum(int(getattr(upload, "size", 0) or 0) for upload in uploads)
    if incoming > ATTACHMENT_MAX_TOTAL_SIZE:
        return _error(SalesRecordError("合同附件总容量不能超过100MB"))
    created = []
    try:
        for upload in uploads:
            created.append(_store_pending_order_upload(upload, request, opportunity_id))
    except (OSError, SalesRecordError) as exc:
        for payload in created:
            parsed = _uuid(payload.get("id"))
            if not parsed:
                continue
            directory = _pending_order_attachment_directory(parsed)
            for path in directory.iterdir() if directory.is_dir() else []:
                path.unlink(missing_ok=True)
            try:
                directory.rmdir()
            except OSError:
                pass
        if isinstance(exc, SalesRecordError):
            return _error(exc)
        return _error(SalesRecordError("附件保存失败，请稍后重试", status=500, code="ATTACHMENT_STORE_FAILED"))
    return JsonResponse({"items": created}, status=201)


def _adopt_pending_order_attachment(order: SalesOrderRecord, pending_id: uuid.UUID, request=None):
    metadata, metadata_path = _pending_order_attachment_metadata(pending_id)
    if not metadata:
        return None
    expected_opportunity = str(metadata.get("opportunityId") or "").strip()
    if expected_opportunity and expected_opportunity != str(order.crm_opportunity_id or "").strip():
        raise SalesRecordError("待绑定附件不属于当前订单", status=409, code="ATTACHMENT_OWNER_CONFLICT")
    actor_id, _ = _actor(request) if request is not None else ("", "")
    uploaded_by_id = str(metadata.get("uploadedById") or "").strip()[:64]
    if uploaded_by_id and actor_id and uploaded_by_id != actor_id and not _is_admin(request):
        raise SalesRecordError("无权绑定该待上传附件", status=403, code="ATTACHMENT_FORBIDDEN")
    storage_key = str(metadata.get("storageKey") or "").strip()[:500]
    root = _attachment_root()
    target = (root / storage_key).resolve()
    if not storage_key or root not in target.parents or not target.is_file():
        raise SalesRecordError("待绑定附件文件不存在", status=404, code="ATTACHMENT_FILE_NOT_FOUND")
    size = int(target.stat().st_size)
    if size <= 0 or size > ATTACHMENT_MAX_SIZE:
        raise SalesRecordError("待绑定附件大小不合法")
    digest = hashlib.sha256()
    with target.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    expected_digest = str(metadata.get("sha256") or "").strip()
    if expected_digest and digest.hexdigest() != expected_digest:
        raise SalesRecordError("待绑定附件内容校验失败", status=409, code="ATTACHMENT_DIGEST_MISMATCH")
    row = SalesRecordAttachment.objects.create(
        id=pending_id,
        owner_type=SalesRecordAttachment.OWNER_ORDER,
        order=order,
        name=Path(str(metadata.get("name") or "合同附件")).name[:255],
        storage_key=storage_key,
        content_type=str(metadata.get("contentType") or "").strip()[:128],
        size=size,
        sha256=digest.hexdigest(),
        uploaded_by_id=uploaded_by_id,
        uploaded_by_name=str(metadata.get("uploadedBy") or "").strip()[:128],
    )
    transaction.on_commit(lambda: metadata_path.unlink(missing_ok=True))
    return row


def _validate_upload(uploaded) -> tuple[str, int, str]:
    name = Path(str(getattr(uploaded, "name", "") or "附件")).name or "附件"
    size = int(getattr(uploaded, "size", 0) or 0)
    extension = Path(name).suffix.lower()
    if extension not in ATTACHMENT_EXTENSIONS:
        raise SalesRecordError(f"附件「{name}」的文件类型不支持")
    if size <= 0:
        raise SalesRecordError(f"附件「{name}」内容为空")
    if size > ATTACHMENT_MAX_SIZE:
        raise SalesRecordError(f"附件「{name}」不能超过10MB")
    content_type = str(getattr(uploaded, "content_type", "") or "").split(";", 1)[0].strip()
    return name, size, content_type or mimetypes.guess_type(name)[0] or "application/octet-stream"


def _store_upload(owner, owner_type: str, uploaded, request) -> SalesRecordAttachment:
    name, size, content_type = _validate_upload(uploaded)
    actor_id, actor_name = _actor(request)
    extension = re.sub(r"[^A-Za-z0-9.]", "", Path(name).suffix)[:16]
    stored_name = f"{uuid.uuid4().hex}{extension}"
    owner_id = str(owner.pk)
    relative = Path(owner_type) / owner_id / stored_name
    target = _attachment_root() / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    try:
        with target.open("xb") as output:
            for chunk in uploaded.chunks():
                digest.update(chunk)
                output.write(chunk)
        values = {
            "owner_type": owner_type,
            "name": name[:255],
            "storage_key": str(relative).replace("\\", "/"),
            "content_type": content_type[:128],
            "size": size,
            "sha256": digest.hexdigest(),
            "uploaded_by_id": actor_id,
            "uploaded_by_name": actor_name,
            owner_type: owner,
        }
        return SalesRecordAttachment.objects.create(**values)
    except Exception:
        target.unlink(missing_ok=True)
        raise


def _attachment_endpoint(request, owner, owner_type: str, route: str, attachment_id: str = "", *, single: bool = False, _order_locked: bool = False):
    if owner_type == SalesRecordAttachment.OWNER_ORDER and request.method != "GET":
        from ..services.order_stage_access import can_enter_order
        if not can_enter_order(request, owner):
            return _error(SalesRecordError("合同附件由负责商务录入", status=403, code="ORDER_ENTRY_FORBIDDEN"))
        if not _order_locked:
            with transaction.atomic():
                locked = _find_order(str(owner.pk), for_update=True)
                if locked is None:
                    raise SalesRecordError("订单不存在", status=404, code="ORDER_NOT_FOUND")
                if locked.lifecycle in {"completed", "cancelled"} or locked.archived_at:
                    raise SalesRecordError("请先重新打开订单后修改", status=409, code="ORDER_CLOSED")
                revision_data = request.POST if request.method == "POST" else _body(request)
                _check_revision(revision_data, locked, "订单")
                return _attachment_endpoint(
                    request, locked, owner_type, route, attachment_id,
                    single=single, _order_locked=True,
                )
    queryset = owner.stored_attachments.filter(deleted_at__isnull=True)
    if request.method == "GET" and not attachment_id and not single:
        return JsonResponse({"items": [_serialize_attachment(row, str(owner.pk), route) for row in queryset]})
    row = None
    if attachment_id:
        parsed = _uuid(attachment_id)
        row = queryset.filter(id=parsed).first() if parsed else None
    elif single:
        row = queryset.order_by("-uploaded_at").first()
    if request.method == "GET":
        if row is None:
            return _error(SalesRecordError("附件不存在", status=404, code="ATTACHMENT_NOT_FOUND"))
        path = _attachment_path(row)
        if path is None or not path.is_file():
            return _error(SalesRecordError("附件文件不存在", status=404, code="ATTACHMENT_FILE_NOT_FOUND"))
        return FileResponse(path.open("rb"), as_attachment=True, filename=row.name, content_type=row.content_type or None)
    if not (_can_edit_record(request, owner) or (owner_type == SalesRecordAttachment.OWNER_ORDER and can_enter_order(request, owner))):
        return _error(SalesRecordError("当前账号无权修改附件", status=403, code="ATTACHMENT_FORBIDDEN"))
    if isinstance(owner, SalesShipmentRecord) and owner.status != SalesShipmentRecord.STATUS_ACTIVE:
        return _error(SalesRecordError("已作废发货记录不能修改附件", status=409, code="SHIPMENT_VOID"))
    if request.method == "DELETE":
        if row is None:
            return _error(SalesRecordError("附件不存在", status=404, code="ATTACHMENT_NOT_FOUND"))
        actor_id, actor_name = _actor(request)
        row.deleted_at = timezone.now()
        row.deleted_by_id = actor_id
        row.deleted_by_name = actor_name
        row.save(update_fields=["deleted_at", "deleted_by_id", "deleted_by_name"])
        return JsonResponse({"deleted": True, "id": str(row.id)})
    uploads = request.FILES.getlist("files") or request.FILES.getlist("file")
    if not uploads:
        return _error(SalesRecordError("请选择要上传的附件"))
    if single and len(uploads) != 1:
        return _error(SalesRecordError("每次只能上传一个附件"))
    try:
        for upload in uploads:
            _validate_upload(upload)
    except SalesRecordError as exc:
        return _error(exc)
    if (0 if single else queryset.count()) + len(uploads) > (1 if single else ATTACHMENT_MAX_FILES):
        return _error(SalesRecordError("附件数量超出限制"))
    incoming = sum(int(getattr(upload, "size", 0) or 0) for upload in uploads)
    existing = queryset.aggregate(total=Sum("size"))["total"] or 0
    if existing + incoming > ATTACHMENT_MAX_TOTAL_SIZE:
        return _error(SalesRecordError("附件总容量不能超过100MB"))
    created = []
    try:
        with transaction.atomic():
            if single:
                actor_id, actor_name = _actor(request)
                queryset.update(deleted_at=timezone.now(), deleted_by_id=actor_id, deleted_by_name=actor_name)
            for upload in uploads:
                created.append(_store_upload(owner, owner_type, upload, request))
    except SalesRecordError as exc:
        return _error(exc)
    except (IntegrityError, OSError):
        for row in created:
            path = _attachment_path(row)
            if path is not None:
                path.unlink(missing_ok=True)
        return _error(
            SalesRecordError(
                "附件保存失败，请稍后重试",
                status=500,
                code="ATTACHMENT_STORE_FAILED",
            )
        )
    payloads = [_serialize_attachment(row, str(owner.pk), route) for row in created]
    return JsonResponse({
        "items": payloads,
        "attachment": payloads[0] if single else None,
        "attachments": [_serialize_attachment(row, str(owner.pk), route) for row in owner.stored_attachments.filter(deleted_at__isnull=True)],
    }, status=201)


def _finance_allocated(model, order: SalesOrderRecord, *, excluding=None) -> Decimal:
    queryset = model.objects.filter(order=order)
    record_field = "invoice" if model is SalesInvoiceAllocation else "payment"
    queryset = queryset.exclude(**{f"{record_field}__status": "已作废"})
    if excluding is not None:
        queryset = queryset.exclude(**{record_field: excluding})
    return Decimal(queryset.aggregate(total=Sum("amount"))["total"] or 0)


def _finance_lines(item, allocation_model, kind: str) -> list[dict]:
    result = []
    for row in item.allocations.select_related("order").all():
        order = row.order
        contract_amount = Decimal(order.contract_amount or 0)
        historical = _finance_allocated(allocation_model, order)
        pending = Decimal("0")
        historical_before = max(Decimal("0"), historical - Decimal(row.amount or 0))
        remaining = max(Decimal("0"), contract_amount - historical_before)
        result.append({
            "contractId": _order_id(order),
            "contractName": order.project_name or row.project_name_snapshot,
            "contractNo": order.order_no or row.order_no_snapshot,
            "contractAmount": float(contract_amount),
            "historicalReceivedAmount" if kind == "payment" else "historicalInvoicedAmount": float(historical),
            "historicalBeforeAmount": float(historical_before),
            "pendingAmount": float(pending),
            "remainingAmount": float(remaining),
            "amount": float(row.amount or 0),
        })
    return result


def _single_attachment(item, route: str, public_id: str) -> dict:
    row = item.stored_attachments.filter(deleted_at__isnull=True).order_by("-uploaded_at").first()
    return _serialize_attachment(row, public_id, route) if row else {}


def _serialize_invoice(item: SalesInvoiceRecord, request=None) -> dict:
    customer = item.crm_customer_snapshot if isinstance(item.crm_customer_snapshot, dict) else {}
    company = item.crm_company_entity_snapshot if isinstance(item.crm_company_entity_snapshot, dict) else {}
    lines = _finance_lines(item, SalesInvoiceAllocation, "invoice")
    return {
        "id": _invoice_id(item), "applicationId": _invoice_id(item),
        "customerId": item.crm_customer_id or "", "customerName": item.customer_name or "",
        "customerShortName": item.customer_name or "", "customerFullName": customer.get("fullName") or "",
        "customerBusinessInfo": customer, "companyEntityId": item.crm_company_entity_id or "",
        "companyName": item.company_name or "", "companyBusinessInfo": company,
        "contracts": lines, "contractItems": lines, "nonContractAmount": float(item.non_order_amount or 0),
        "totalAmount": float(item.total_amount or 0), "invoiceType": item.invoice_type or "",
        "note": item.note or "", "status": item.status, "invoiceNumber": item.invoice_number or "",
        "invoiceDate": _date_text(item.invoice_date),
        "attachment": _single_attachment(item, f"invoice-applications/{_invoice_id(item)}/attachment", _invoice_id(item)),
        "createdBy": item.created_by_id or "", "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedAt": _revision(item), "canEdit": bool(request is not None and _can_edit_record(request, item)),
    }


def _serialize_payment(item: SalesPaymentRecord, request=None) -> dict:
    customer = item.crm_customer_snapshot if isinstance(item.crm_customer_snapshot, dict) else {}
    company = item.crm_company_entity_snapshot if isinstance(item.crm_company_entity_snapshot, dict) else {}
    lines = _finance_lines(item, SalesPaymentAllocation, "payment")
    return {
        "id": _payment_id(item), "recordId": _payment_id(item),
        "customerId": item.crm_customer_id or "", "customerName": item.customer_name or "",
        "customerShortName": item.customer_name or "", "customerFullName": customer.get("fullName") or "",
        "customerBusinessInfo": customer, "companyEntityId": item.crm_company_entity_id or "",
        "companyName": item.company_name or "", "companyBusinessInfo": company,
        "contracts": lines, "contractItems": lines, "nonContractAmount": float(item.non_order_amount or 0),
        "totalAmount": float(item.total_amount or 0), "paymentMethod": item.payment_method or "",
        "note": item.note or "", "status": item.status, "paymentNumber": item.payment_number or "",
        "paymentDate": _date_text(item.payment_date),
        "attachment": _single_attachment(item, f"payment-records/{_payment_id(item)}/attachment", _payment_id(item)),
        "createdBy": item.created_by_id or "", "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedAt": _revision(item), "canEdit": bool(request is not None and _can_edit_record(request, item)),
    }


def _require_open_order(order):
    if order is None:
        return
    if order.lifecycle in {"completed", "cancelled"}:
        raise SalesRecordError("请先重新打开订单后办理业务或更正记录", status=409, code="ORDER_CLOSED")
    # Reopened stage decisions use the latest business revision. First-time
    # confirmations still validate current totals under this parent row lock.
    if any(isinstance(event, dict) and event.get("action") == "restart_stage"
           for event in order.execution_history or []):
        order.save(update_fields=["updated_at"])


def _lock_open_allocation_orders(raw_rows, current=None, *, expense=False):
    """Serialize business writes and closure using deterministic parent locks."""
    ids = set(current.allocations.exclude(order__isnull=True).values_list("order_id", flat=True)) if current else set()
    for row in raw_rows if isinstance(raw_rows, list) else []:
        if not isinstance(row, dict):
            continue
        if expense and row.get("targetLevel") not in {"order", "contract"}:
            continue
        value = row.get("targetId") if expense else row.get("contractId") or row.get("id")
        if value:
            try:
                ids.add(uuid.UUID(str(value)))
            except ValueError:
                raise SalesRecordError("请选择有效订单", code="INVALID_ORDER_ID")
    for order in SalesOrderRecord.objects.select_for_update().filter(pk__in=ids).order_by("pk"):
        _require_open_order(order)


def _normalize_finance_allocations(data: dict, model, current=None):
    raw_rows = data.get("contractItems", data.get("contracts", []))
    if not isinstance(raw_rows, list):
        raise SalesRecordError("订单金额明细格式不正确")
    _lock_open_allocation_orders(raw_rows, current)
    customer_id = str(data.get("customerId") or getattr(current, "crm_customer_id", "") or "").strip()
    if not customer_id:
        raise SalesRecordError("请选择客户")
    seen = set()
    rows = []
    for index, raw in enumerate(raw_rows):
        if not isinstance(raw, dict):
            raise SalesRecordError("订单金额明细格式不正确")
        order = _find_order(
            str(raw.get("contractId") or raw.get("id") or ""),
            for_update=True,
        )
        if order is None:
            raise SalesRecordError("订单不存在或已删除", status=404, code="ORDER_NOT_FOUND")
        if order.lifecycle in {"completed", "cancelled"}:
            raise SalesRecordError("请先重新打开订单后办理票款", status=409, code="ORDER_CLOSED")
        if str(order.crm_customer_id or "") != customer_id:
            raise SalesRecordError("订单不属于所选客户")
        if order.id in seen:
            raise SalesRecordError("同一订单不能重复添加")
        seen.add(order.id)
        amount = _money(raw.get("amount"), f"第{index + 1}条订单金额", positive=True)
        used = _finance_allocated(model, order, excluding=current)
        remaining = max(Decimal("0"), Decimal(order.contract_amount or 0) - used)
        if amount > remaining:
            raise SalesRecordError(f"订单「{order.order_no or order.project_name}」可用余额不足，最多为{remaining:.2f}元")
        rows.append((order, amount, index))
    return customer_id, rows


def _finance_collection(request, *, payment: bool):
    record_model = SalesPaymentRecord if payment else SalesInvoiceRecord
    allocation_model = SalesPaymentAllocation if payment else SalesInvoiceAllocation
    serializer = _serialize_payment if payment else _serialize_invoice
    if request.method == "GET":
        queryset = record_model.objects.prefetch_related("allocations", "stored_attachments").order_by("-updated_at")
        keyword = str(request.GET.get("q") or "").strip()
        customer_id = str(request.GET.get("customerId") or "").strip()
        contract_id = str(request.GET.get("contractId") or "").strip()
        status = str(request.GET.get("status") or "").strip()
        if keyword:
            number_field = "payment_number" if payment else "invoice_number"
            queryset = queryset.filter(
                Q(customer_name__icontains=keyword)
                | Q(company_name__icontains=keyword)
                | Q(note__icontains=keyword)
                | Q(**{f"{number_field}__icontains": keyword})
            )
        if customer_id:
            queryset = queryset.filter(crm_customer_id=customer_id)
        if contract_id:
            order = _find_order(contract_id)
            queryset = queryset.filter(allocations__order=order).distinct() if order else queryset.none()
        if status:
            queryset = queryset.filter(status=status)
        return _paged(queryset, request, lambda row: serializer(row, request))
    data = _body(request)
    actor_id, actor_name = _actor(request)
    try:
        with transaction.atomic():
            customer_id, rows = _normalize_finance_allocations(data, allocation_model)
            non_order = _money(data.get("nonContractAmount"), "非订单金额")
            total = sum((amount for _, amount, _ in rows), non_order)
            if total <= 0:
                raise SalesRecordError("请填写订单金额或非订单金额")
            company_id = str(data.get("companyEntityId") or "").strip()
            if not company_id:
                raise SalesRecordError("请选择我司主体")
            common = dict(
                crm_customer_id=customer_id,
                crm_customer_snapshot=data.get("customerBusinessInfo") if isinstance(data.get("customerBusinessInfo"), dict) else {},
                customer_name=str(data.get("customerName") or "").strip()[:255],
                crm_company_entity_id=company_id[:128],
                crm_company_entity_snapshot=data.get("companyBusinessInfo") if isinstance(data.get("companyBusinessInfo"), dict) else {},
                company_name=str(data.get("companyName") or "").strip()[:255],
                non_order_amount=non_order,
                total_amount=total,
                note=str(data.get("note") or "").strip(),
                created_by_id=actor_id, created_by_name=actor_name,
                updated_by_id=actor_id, updated_by_name=actor_name,
            )
            if payment:
                method = str(data.get("paymentMethod") or "").strip()
                if not method:
                    raise SalesRecordError("请选择收款方式")
                item = SalesPaymentRecord.objects.create(
                    **common,
                    payment_method=method[:64],
                    payment_number=str(data.get("paymentNumber") or "").strip()[:128],
                    payment_date=_date(data.get("paymentDate") or timezone.localdate().isoformat(), "收款日期", required=True),
                    status=SalesPaymentRecord.STATUS_RECEIVED,
                )
            else:
                invoice_type = str(data.get("invoiceType") or "").strip()
                if not invoice_type:
                    raise SalesRecordError("请选择发票类型")
                item = SalesInvoiceRecord.objects.create(
                    **common,
                    invoice_type=invoice_type[:64],
                    invoice_number="",
                    invoice_date=None,
                    status=SalesInvoiceRecord.STATUS_APPLICATION,
                )
            allocation_model.objects.bulk_create([
                allocation_model(
                    **({"payment": item} if payment else {"invoice": item}),
                    order=order,
                    order_no_snapshot=order.order_no,
                    project_name_snapshot=order.project_name,
                    amount=amount,
                    sort_order=index,
                ) for order, amount, index in rows
            ])
    except IntegrityError:
        return _error(SalesRecordError("凭证号已存在", status=409, code="FINANCE_NUMBER_CONFLICT"))
    except SalesRecordError as exc:
        return _error(exc)
    return JsonResponse({"item": serializer(item, request)}, status=201)


def _finance_item(request, public_id: str, *, payment: bool):
    record_model = SalesPaymentRecord if payment else SalesInvoiceRecord
    allocation_model = SalesPaymentAllocation if payment else SalesInvoiceAllocation
    serializer = _serialize_payment if payment else _serialize_invoice
    item = _find_record(record_model, public_id)
    if item is None:
        return _error(SalesRecordError("财务记录不存在", status=404, code="FINANCE_RECORD_NOT_FOUND"))
    if request.method == "GET":
        return JsonResponse({"item": serializer(item, request)})
    if not _can_edit_record(request, item):
        return _error(SalesRecordError("当前账号无权修改该财务记录", status=403, code="FINANCE_RECORD_FORBIDDEN"))
    data = _body(request)
    try:
        with transaction.atomic():
            locked = _find_record(record_model, public_id, for_update=True)
            _check_revision(data, locked, "财务记录")
            _lock_open_allocation_orders(data.get("contractItems", data.get("contracts", [])), locked)
            status = str(data.get("status") or locked.status).strip()
            if status in {"作废", "已作废"}:
                locked.status = "已作废"
            else:
                customer_id, rows = _normalize_finance_allocations(data, allocation_model, current=locked)
                non_order = _money(data.get("nonContractAmount", locked.non_order_amount), "非订单金额")
                total = sum((amount for _, amount, _ in rows), non_order)
                if total <= 0:
                    raise SalesRecordError("财务金额必须大于0")
                locked.crm_customer_id = customer_id
                locked.customer_name = str(data.get("customerName") or locked.customer_name).strip()[:255]
                if isinstance(data.get("customerBusinessInfo"), dict):
                    locked.crm_customer_snapshot = data["customerBusinessInfo"]
                locked.crm_company_entity_id = str(data.get("companyEntityId") or locked.crm_company_entity_id).strip()[:128]
                locked.company_name = str(data.get("companyName") or locked.company_name).strip()[:255]
                if isinstance(data.get("companyBusinessInfo"), dict):
                    locked.crm_company_entity_snapshot = data["companyBusinessInfo"]
                locked.non_order_amount = non_order
                locked.total_amount = total
                locked.note = str(data.get("note", locked.note) or "").strip()
                if payment:
                    locked.payment_method = str(data.get("paymentMethod") or locked.payment_method).strip()[:64]
                    locked.payment_number = str(data.get("paymentNumber") or locked.payment_number).strip()[:128]
                    locked.payment_date = _date(data.get("paymentDate", _date_text(locked.payment_date)), "收款日期", required=True)
                else:
                    if locked.status != SalesInvoiceRecord.STATUS_APPLICATION:
                        raise SalesRecordError("已开票记录不能修改", status=409, code="INVOICE_ALREADY_ISSUED")
                    locked.invoice_type = str(data.get("invoiceType") or locked.invoice_type).strip()[:64]
                locked.allocations.all().delete()
                allocation_model.objects.bulk_create([
                    allocation_model(
                        **({"payment": locked} if payment else {"invoice": locked}),
                        order=order,
                        order_no_snapshot=order.order_no, project_name_snapshot=order.project_name,
                        amount=amount, sort_order=index,
                    ) for order, amount, index in rows
                ])
            actor_id, actor_name = _actor(request)
            locked.updated_by_id = actor_id
            locked.updated_by_name = actor_name
            locked.save()
            item = locked
    except IntegrityError:
        return _error(SalesRecordError("凭证号已存在", status=409, code="FINANCE_NUMBER_CONFLICT"))
    except SalesRecordError as exc:
        return _error(exc)
    return JsonResponse({"item": serializer(item, request)})


def _serialize_expense(item: SalesExpenseRecord, request=None) -> dict:
    allocations = getattr(item, "_serialized_expense_allocations", None)
    if allocations is None:
        allocations = list(item.allocations.select_related("order").all())
    active_attachments = getattr(item, "_active_expense_attachments", None)
    if active_attachments is None:
        active_attachments = list(item.stored_attachments.filter(deleted_at__isnull=True))
    allocated = sum((Decimal(row.amount or 0) for row in allocations), Decimal("0"))
    total = Decimal(item.total_amount or 0)
    return {
        "id": _expense_id(item), "expenseId": _expense_id(item), "name": item.name or "",
        "expenseType": item.expense_type or "", "expenseDate": _date_text(item.expense_date),
        "companyEntityId": item.crm_company_entity_id or "", "companyName": item.company_name or "",
        "companyBusinessInfo": (
            item.crm_company_entity_snapshot
            if isinstance(item.crm_company_entity_snapshot, dict)
            else {}
        ),
        "totalAmount": float(total), "allocatedAmount": float(allocated),
        "remainingAmount": float(max(Decimal("0"), total - allocated)), "status": item.status,
        "note": item.note or "",
        "attachments": [
            _serialize_attachment(row, _expense_id(item), f"expense-records/{_expense_id(item)}/attachments")
            for row in active_attachments
        ],
        "allocations": [{
            "id": str(row.id), "allocationId": str(row.id),
            "targetLevel": "contract" if row.target_level == "order" else row.target_level,
            "targetLevelLabel": {"salesperson": "业务员", "customer": "客户", "order": "合同"}.get(row.target_level, row.target_level),
            "targetId": row.salesperson_user_id if row.target_level == "salesperson" else row.crm_customer_id if row.target_level == "customer" else _order_id(row.order),
            "salespersonUserId": row.salesperson_user_id or "", "salespersonName": row.salesperson_name or "",
            "customerId": row.crm_customer_id or "", "customerName": row.customer_name or "",
            "contractId": _order_id(row.order) if row.order else "",
            "contractNo": row.order.order_no if row.order else row.order_no_snapshot,
            "projectName": row.order.project_name if row.order else row.project_name_snapshot,
            "amount": float(row.amount or 0),
        } for row in allocations],
        "ownerUserId": item.owner_user_id or item.created_by_id or "",
        "ownerName": item.owner_name or item.created_by_name or item.created_by_id or "",
        "createdBy": item.created_by_id or "", "createdByName": item.created_by_name or item.created_by_id or "",
        "updatedBy": item.updated_by_id or "", "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedAt": _revision(item), "canEdit": bool(request is not None and _can_edit_record(request, item)),
    }


def _expense_values(data: dict, request, current=None):
    _lock_open_allocation_orders(data.get("allocations", []), current, expense=True)
    name = str(data.get("name", getattr(current, "name", "")) or "").strip()
    if not name:
        raise SalesRecordError("请填写费用名称")
    company_id = str(data.get("companyEntityId", getattr(current, "crm_company_entity_id", "")) or "").strip()
    if not company_id:
        raise SalesRecordError("请选择我司主体")
    current_company_id = str(getattr(current, "crm_company_entity_id", "") or "").strip()
    company_changed = current is not None and company_id != current_company_id
    submitted_company_name = str(data.get("companyName") or "").strip()
    if current is None or company_changed:
        resolved_id, resolved_name, resolved_snapshot = _company_reference(
            request,
            company_id,
            "",
            {},
        )
        if submitted_company_name and submitted_company_name != resolved_name:
            raise SalesRecordError(
                "我司主体编号与名称不一致",
                status=409,
                code="COMPANY_ENTITY_MISMATCH",
            )
        company_id, company_name, company_snapshot = (
            resolved_id,
            resolved_name,
            resolved_snapshot,
        )
    else:
        company_name = str(current.company_name or "").strip()
        company_snapshot = (
            dict(current.crm_company_entity_snapshot)
            if isinstance(current.crm_company_entity_snapshot, dict)
            else {}
        )
    total = _money(data.get("totalAmount", getattr(current, "total_amount", 0)), "费用总金额", positive=True)
    preserve_allocations = current is not None and "allocations" not in data
    seen = set()
    allocations = []
    if preserve_allocations:
        existing_allocations = list(current.allocations.all())
        allocated = sum(
            (Decimal(row.amount or 0) for row in existing_allocations),
            Decimal("0"),
        )
        all_allocations_are_orders = all(
            row.target_level == SalesExpenseAllocation.TARGET_ORDER
            for row in existing_allocations
        )
    else:
        raw = data.get("allocations", [])
        if not isinstance(raw, list) or len(raw) > 200:
            raise SalesRecordError("分摊明细格式不正确")
        allocated = Decimal("0")
        for index, row in enumerate(raw):
            if not isinstance(row, dict):
                raise SalesRecordError("分摊明细格式不正确")
            external_level = str(row.get("targetLevel") or "").strip()
            level = "order" if external_level in {"contract", "order"} else external_level
            target = str(row.get("targetId") or "").strip()
            if level not in {"salesperson", "customer", "order"} or not target:
                raise SalesRecordError(f"请选择第{index + 1}条分摊目标")
            amount = _money(row.get("amount"), "分摊金额", positive=True)
            order = _find_order(target) if level == "order" else None
            if level == "order" and order is None:
                raise SalesRecordError("分摊订单不存在", status=404, code="ORDER_NOT_FOUND")
            if level == "order" and not _can_edit_order(request, order):
                raise SalesRecordError(
                    "当前账号无权将费用分摊到该订单",
                    status=403,
                    code="EXPENSE_ORDER_FORBIDDEN",
                )
            salesperson_user_id = ""
            salesperson_name = ""
            customer_id = ""
            customer_name = ""
            customer_snapshot = {}
            order_no_snapshot = ""
            project_name_snapshot = ""
            if level == "salesperson":
                employee = _employee_reference(request, target)
                salesperson_user_id = str(employee.get("userId") or employee.get("id") or target).strip()[:64]
                salesperson_name = str(employee.get("name") or employee.get("displayName") or target).strip()[:255]
                canonical_target = salesperson_user_id
            elif level == "customer":
                customer_snapshot = _customer_reference(request, target)
                customer_id = str(
                    customer_snapshot.get("id") or customer_snapshot.get("customerId") or target
                ).strip()[:128]
                customer_name = str(
                    customer_snapshot.get("shortName")
                    or customer_snapshot.get("name")
                    or customer_snapshot.get("fullName")
                    or target
                ).strip()[:255]
                salesperson_user_id = str(customer_snapshot.get("ownerUserId") or "").strip()[:64]
                salesperson_name = str(customer_snapshot.get("owner") or "").strip()[:255]
                canonical_target = customer_id
            else:
                customer_snapshot = (
                    dict(order.crm_customer_snapshot)
                    if isinstance(order.crm_customer_snapshot, dict)
                    else {}
                )
                customer_id = str(order.crm_customer_id or "").strip()[:128]
                customer_name = str(order.customer_name or "").strip()[:255]
                salesperson_user_id = str(
                    order.owner_user_id
                    or customer_snapshot.get("ownerUserId")
                    or ""
                ).strip()[:64]
                salesperson_name = str(
                    order.owner_name
                    or customer_snapshot.get("owner")
                    or ""
                ).strip()[:255]
                order_no_snapshot = order.order_no or ""
                project_name_snapshot = order.project_name or ""
                canonical_target = _order_id(order)
            identity = (level, canonical_target)
            if identity in seen:
                raise SalesRecordError(
                    "同一分摊目标不能重复",
                    code="EXPENSE_ALLOCATION_DUPLICATE",
                )
            seen.add(identity)
            allocated += amount
            allocations.append({
                "level": level,
                "target": canonical_target,
                "amount": amount,
                "order": order,
                "index": index,
                "salesperson_user_id": salesperson_user_id,
                "salesperson_name": salesperson_name,
                "customer_id": customer_id,
                "customer_name": customer_name,
                "customer_snapshot": customer_snapshot,
                "order_no_snapshot": order_no_snapshot,
                "project_name_snapshot": project_name_snapshot,
            })
        all_allocations_are_orders = all(row["level"] == "order" for row in allocations)
    if allocated > total:
        raise SalesRecordError(f"分摊金额合计不能超过费用总金额，当前超出{allocated - total:.2f}元")
    status = (
        "待分摊"
        if allocated == 0
        else "已归集"
        if allocated == total and all_allocations_are_orders
        else "分摊中"
    )
    return {
        "name": name[:255], "expense_type": str(data.get("expenseType", getattr(current, "expense_type", "其他")) or "其他").strip()[:64],
        "expense_date": _date(data.get("expenseDate", _date_text(getattr(current, "expense_date", None))), "费用日期", required=True),
        "company_id": company_id[:128], "company_name": company_name[:255],
        "company_snapshot": company_snapshot,
        "total": total, "note": str(data.get("note", getattr(current, "note", "")) or "").strip(),
        "status": status, "allocations": allocations,
        "replace_allocations": not preserve_allocations,
    }


def _replace_expense_allocations(item, rows):
    item.allocations.all().delete()
    SalesExpenseAllocation.objects.bulk_create([
        SalesExpenseAllocation(
            expense=item,
            target_level=row["level"],
            salesperson_user_id=row["salesperson_user_id"],
            salesperson_name=row["salesperson_name"],
            crm_customer_id=row["customer_id"],
            crm_customer_snapshot=row["customer_snapshot"],
            customer_name=row["customer_name"],
            order=row["order"],
            order_no_snapshot=row["order_no_snapshot"],
            project_name_snapshot=row["project_name_snapshot"],
            amount=row["amount"],
            sort_order=row["index"],
        ) for row in rows
    ])


def _expense_collection(request):
    if request.method == "GET":
        queryset = _expense_visible_queryset(request).prefetch_related(
            Prefetch(
                "allocations",
                queryset=SalesExpenseAllocation.objects.select_related("order"),
                to_attr="_serialized_expense_allocations",
            ),
            Prefetch(
                "stored_attachments",
                queryset=SalesRecordAttachment.objects.filter(deleted_at__isnull=True),
                to_attr="_active_expense_attachments",
            ),
        ).order_by("-expense_date", "-updated_at", "id")
        keyword = str(request.GET.get("q") or "").strip()
        contract_id = str(request.GET.get("contractId") or "").strip()
        order_no = str(request.GET.get("orderNo") or "").strip()
        customer_id = str(
            request.GET.get("customerId")
            or request.GET.get("crmCustomerId")
            or ""
        ).strip()
        status = str(request.GET.get("status") or "").strip()
        if keyword:
            queryset = queryset.filter(
                Q(name__icontains=keyword) | Q(expense_type__icontains=keyword)
                | Q(company_name__icontains=keyword) | Q(note__icontains=keyword)
                | Q(allocations__salesperson_name__icontains=keyword) | Q(allocations__customer_name__icontains=keyword)
                | Q(allocations__order__order_no__icontains=keyword) | Q(allocations__order__project_name__icontains=keyword)
            ).distinct()
        allocation_filter = Q()
        if contract_id:
            order = _find_order(contract_id)
            allocation_filter &= Q(allocations__order=order) if order else Q(pk__in=[])
        if order_no:
            allocation_filter &= Q(allocations__order__order_no=order_no)
        if customer_id:
            allocation_filter &= (
                Q(allocations__crm_customer_id=customer_id)
                | Q(allocations__order__crm_customer_id=customer_id)
            )
        if contract_id or order_no or customer_id:
            queryset = queryset.filter(allocation_filter).distinct()
        if status:
            queryset = queryset.filter(status=status)
        return _paged(queryset, request, lambda row: _serialize_expense(row, request))
    data = _body(request)
    actor_id, actor_name = _actor(request)
    owner_user_id, owner_name = _owner(request)
    try:
        with transaction.atomic():
            values = _expense_values(data, request)
            item = SalesExpenseRecord.objects.create(
                owner_user_id=owner_user_id, owner_name=owner_name,
                name=values["name"], expense_type=values["expense_type"], expense_date=values["expense_date"],
                crm_company_entity_id=values["company_id"], company_name=values["company_name"],
                crm_company_entity_snapshot=values["company_snapshot"],
                total_amount=values["total"], note=values["note"], status=values["status"],
                created_by_id=actor_id, created_by_name=actor_name, updated_by_id=actor_id, updated_by_name=actor_name,
            )
            _replace_expense_allocations(item, values["allocations"])
    except IntegrityError:
        return _error(SalesRecordError(
            "费用分摊目标冲突，请刷新后重试",
            status=409,
            code="EXPENSE_ALLOCATION_CONFLICT",
        ))
    except SalesRecordError as exc:
        return _error(exc)
    return JsonResponse({"item": _serialize_expense(item, request)}, status=201)


def _expense_item(request, public_id: str):
    item = _find_record(SalesExpenseRecord, public_id)
    if item is None or not _can_view_expense(request, item):
        return _error(SalesRecordError("费用记录不存在", status=404, code="EXPENSE_NOT_FOUND"))
    if request.method == "GET":
        return JsonResponse({"item": _serialize_expense(item, request)})
    if not _can_edit_record(request, item):
        return _error(SalesRecordError("当前账号无权修改该费用记录", status=403, code="EXPENSE_FORBIDDEN"))
    if request.method == "DELETE":
        try:
            with transaction.atomic():
                locked = _find_record(SalesExpenseRecord, public_id, for_update=True)
                if locked is None or locked.deleted_at:
                    raise SalesRecordError("费用记录不存在", status=404, code="EXPENSE_NOT_FOUND")
                if not _can_edit_record(request, locked):
                    raise SalesRecordError(
                        "当前账号无权修改该费用记录",
                        status=403,
                        code="EXPENSE_FORBIDDEN",
                    )
                _lock_open_allocation_orders([], locked, expense=True)
                actor_id, actor_name = _actor(request)
                locked.deleted_at = timezone.now()
                locked.deleted_by_id = actor_id
                locked.deleted_by_name = actor_name
                locked.save(update_fields=["deleted_at", "deleted_by_id", "deleted_by_name", "updated_at"])
        except SalesRecordError as exc:
            return _error(exc)
        return JsonResponse({"deleted": True, "id": public_id})
    data = _body(request)
    try:
        with transaction.atomic():
            locked = _find_record(SalesExpenseRecord, public_id, for_update=True)
            if locked is None or locked.deleted_at:
                raise SalesRecordError("费用记录不存在", status=404, code="EXPENSE_NOT_FOUND")
            if not _can_edit_record(request, locked):
                raise SalesRecordError(
                    "当前账号无权修改该费用记录",
                    status=403,
                    code="EXPENSE_FORBIDDEN",
                )
            if not str(data.get("updatedAt") or "").strip():
                raise SalesRecordError(
                    "缺少费用记录版本，请刷新后重试",
                    code="SALES_RECORD_REVISION_REQUIRED",
                )
            _check_revision(data, locked, "费用记录")
            values = _expense_values(data, request, locked)
            locked.name = values["name"]
            locked.expense_type = values["expense_type"]
            locked.expense_date = values["expense_date"]
            locked.crm_company_entity_id = values["company_id"]
            locked.company_name = values["company_name"]
            locked.crm_company_entity_snapshot = values["company_snapshot"]
            locked.total_amount = values["total"]
            locked.note = values["note"]
            locked.status = values["status"]
            actor_id, actor_name = _actor(request)
            locked.updated_by_id = actor_id
            locked.updated_by_name = actor_name
            locked.save()
            if values["replace_allocations"]:
                _replace_expense_allocations(locked, values["allocations"])
            item = locked
    except IntegrityError:
        return _error(SalesRecordError(
            "费用分摊目标冲突，请刷新后重试",
            status=409,
            code="EXPENSE_ALLOCATION_CONFLICT",
        ))
    except SalesRecordError as exc:
        return _error(exc)
    return JsonResponse({"item": _serialize_expense(item, request)})


def handle_local_sales_resource(request, resource: str):
    """Serve the CRM-compatible business surface from the local order DB."""
    try:
        parts = resource.split("/")
        if parts[0] == "expense-records":
            _require_expense_access(request)
        if resource == "contracts":
            return _contract_collection(request)
        if len(parts) == 2 and parts[0] == "contracts":
            return _contract_item(request, parts[1])
        if len(parts) >= 3 and parts[0] == "contracts" and parts[2] == "attachments":
            item = _find_order(parts[1])
            if item is None:
                raise SalesRecordError("订单不存在", status=404, code="ORDER_NOT_FOUND")
            return _attachment_endpoint(
                request, item, SalesRecordAttachment.OWNER_ORDER,
                f"contracts/{parts[1]}/attachments", parts[3] if len(parts) == 4 else "",
            )
        if resource == "shipment-contracts":
            return _shipment_contracts(request)
        if resource == "shipments":
            return _shipments_collection(request)
        if len(parts) == 2 and parts[0] == "shipments":
            return _shipment_item(request, parts[1])
        if len(parts) >= 3 and parts[0] == "shipments" and parts[2] == "attachments":
            item = _find_record(SalesShipmentRecord, parts[1])
            if item is None:
                raise SalesRecordError("发货记录不存在", status=404, code="SHIPMENT_NOT_FOUND")
            if request.method == "GET" and not _can_view_shipment(request, item):
                raise SalesRecordError("发货记录不存在", status=404, code="SHIPMENT_NOT_FOUND")
            return _attachment_endpoint(
                request, item, SalesRecordAttachment.OWNER_SHIPMENT,
                f"shipments/{parts[1]}/attachments", parts[3] if len(parts) == 4 else "",
            )
        if resource == "invoice-applications":
            return _finance_collection(request, payment=False)
        if resource == "payment-records":
            return _finance_collection(request, payment=True)
        if len(parts) == 2 and parts[0] in {"invoice-applications", "payment-records"}:
            return _finance_item(request, parts[1], payment=parts[0] == "payment-records")
        if len(parts) == 3 and parts[2] == "attachment" and parts[0] in {"invoice-applications", "payment-records"}:
            payment = parts[0] == "payment-records"
            model = SalesPaymentRecord if payment else SalesInvoiceRecord
            item = _find_record(model, parts[1])
            if item is None:
                raise SalesRecordError("财务记录不存在", status=404, code="FINANCE_RECORD_NOT_FOUND")
            invoice_action = str(request.POST.get("action") or "") if request.method == "POST" else ""
            if (
                not payment
                and request.method == "POST"
                and invoice_action != "issue"
                and item.status != SalesInvoiceRecord.STATUS_ISSUED
            ):
                raise SalesRecordError("待开票记录请使用去开票完成登记")
            if not payment and request.method == "POST" and invoice_action == "issue":
                invoice_number = str(request.POST.get("invoiceNumber") or "").strip()
                if not invoice_number:
                    raise SalesRecordError("请填写发票号")
                try:
                    with transaction.atomic():
                        locked = _find_record(
                            SalesInvoiceRecord,
                            parts[1],
                            for_update=True,
                        )
                        if locked is None:
                            raise SalesRecordError(
                                "财务记录不存在",
                                status=404,
                                code="FINANCE_RECORD_NOT_FOUND",
                            )
                        _lock_open_allocation_orders([], locked)
                        if locked.status != SalesInvoiceRecord.STATUS_APPLICATION:
                            raise SalesRecordError("该申请已完成开票", status=409, code="INVOICE_ALREADY_ISSUED")
                        if SalesInvoiceRecord.objects.exclude(pk=locked.pk).exclude(
                            status=SalesInvoiceRecord.STATUS_VOID,
                        ).filter(invoice_number=invoice_number).exists():
                            raise SalesRecordError("发票号已存在", status=409, code="FINANCE_NUMBER_CONFLICT")
                        response = _attachment_endpoint(
                            request, locked, SalesRecordAttachment.OWNER_INVOICE,
                            f"invoice-applications/{parts[1]}/attachment", single=True,
                        )
                        if response.status_code >= 400:
                            return response
                        actor_id, actor_name = _actor(request)
                        locked.invoice_number = invoice_number[:128]
                        locked.invoice_date = timezone.localdate()
                        locked.status = SalesInvoiceRecord.STATUS_ISSUED
                        locked.updated_by_id = actor_id
                        locked.updated_by_name = actor_name
                        locked.save()
                        item = locked
                except IntegrityError as exc:
                    raise SalesRecordError(
                        "发票号已存在",
                        status=409,
                        code="FINANCE_NUMBER_CONFLICT",
                    ) from exc
                return JsonResponse({"item": _serialize_invoice(item, request)})
            return _attachment_endpoint(
                request, item,
                SalesRecordAttachment.OWNER_PAYMENT if payment else SalesRecordAttachment.OWNER_INVOICE,
                f"{parts[0]}/{parts[1]}/attachment", single=True,
            )
        if resource == "expense-records":
            return _expense_collection(request)
        if len(parts) == 2 and parts[0] == "expense-records":
            return _expense_item(request, parts[1])
        if len(parts) >= 3 and parts[0] == "expense-records" and parts[2] == "attachments":
            def expense_attachment_response(*, for_update=False):
                item = _find_record(SalesExpenseRecord, parts[1], for_update=for_update)
                if item is None or not _can_view_expense(request, item):
                    raise SalesRecordError("费用记录不存在", status=404, code="EXPENSE_NOT_FOUND")
                return _attachment_endpoint(
                    request, item, SalesRecordAttachment.OWNER_EXPENSE,
                    f"expense-records/{parts[1]}/attachments", parts[3] if len(parts) == 4 else "",
                )

            if request.method in {"POST", "DELETE"}:
                with transaction.atomic():
                    return expense_attachment_response(for_update=True)
            return expense_attachment_response()
        if resource == "opportunities/contract-attachments/upload":
            opportunity_id = str(request.POST.get("opportunityId") or "").strip()
            item = _find_attachment_order(opportunity_id)
            if item is None:
                return _pending_order_attachment_endpoint(request, opportunity_id)
            return _attachment_endpoint(
                request, item, SalesRecordAttachment.OWNER_ORDER,
                f"opportunities/{opportunity_id}/contract-attachments",
            )
        if len(parts) == 4 and parts[0] == "opportunities" and parts[2] == "contract-attachments":
            item = _find_attachment_order(parts[1])
            if item is None:
                return None
            return _attachment_endpoint(
                request, item, SalesRecordAttachment.OWNER_ORDER,
                f"opportunities/{parts[1]}/contract-attachments", parts[3],
            )
    except SalesRecordError as exc:
        return _error(exc)
    except DomainError as exc:
        return _error(SalesRecordError(str(exc), status=exc.status, code=exc.code))
    except AuthOrgClientError:
        return _error(SalesRecordError("权限目录暂不可用，请稍后重试", status=503, code="AUTH_ORG_UNAVAILABLE"))
    return None
