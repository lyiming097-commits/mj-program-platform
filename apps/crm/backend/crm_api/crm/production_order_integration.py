from __future__ import annotations

import hashlib
import json
import mimetypes
import re
from decimal import Decimal
from datetime import date, datetime

from django.db import transaction
from django.http import FileResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods
from .customer_aliases import resolve_customer_id

from crm_api.auth.service_auth import (
    InternalServiceAuthError,
    validate_internal_service_request,
)
from crm_api.models import (
    CrmContract,
    CrmCustomer,
    CrmExpenseAllocation,
    CrmExpenseRecord,
    CrmOpportunity,
    CrmInvoiceApplication,
    CrmPaymentRecord,
    CrmShipmentItem,
    CrmShipmentRecord,
    CrmVisit,
    CrmHistoryLog,
)

from . import views


PRODUCTION_ORDER_SERVICE = "production-order-new-backend"
PRODUCTION_ORDER_SERVICES = (PRODUCTION_ORDER_SERVICE,)
CUSTOMER_BUSINESS_INFO_UPDATE_FIELDS = frozenset({
    "businessInfoOnly",
    "registryProfile",
    "registryProfileRequired",
    "updatedAt",
    "name",
    "taxNumber",
    "bankName",
    "bankAccount",
    "businessAddress",
    "businessPhone",
})

PRODUCTION_ORDER_EXPORT_SCHEMA_VERSION = "1"
_FIXTURE_CONTRACT_ID_PREFIXES = ("contract-invoice-demo-",)
_FIXTURE_CONTRACT_NO_PREFIXES = ("TEST-",)
_EXPORT_STORAGE_KEYS = frozenset({
    "absolutepath",
    "diskpath",
    "downloadurl",
    "filepath",
    "localpath",
    "path",
    "relativepath",
    "storagepath",
    "storedpath",
    "url",
})

_ORDER_EXPORT_FIELDS = (
    "contract_id",
    "opportunity_id",
    "contract_source",
    "project_name",
    "customer_id",
    "customer_name",
    "customer_business_info",
    "customer_province",
    "customer_city",
    "owner_user_id",
    "owner",
    "business_user_id",
    "business_user_name",
    "assigned_people_initialized",
    "contract_no",
    "contract_type",
    "contract_stage",
    "workflow_stage",
    "contract_locked_at",
    "contract_locked_by",
    "contract_locked_by_name",
    "split_product_lines",
    "signing_company",
    "signing_date",
    "buyer_name",
    "seller_name",
    "contract_amount",
    "project_total_amount",
    "status",
    "details",
    "auxiliary_expenses",
    "deleted_at",
    "created_by",
    "created_at",
    "updated_at",
)
_SHIPMENT_EXPORT_FIELDS = (
    "shipment_id",
    "contract_id",
    "contract_no",
    "project_name",
    "customer_name",
    "shipment_date",
    "logistics_company",
    "tracking_no",
    "delivery_address",
    "note",
    "status",
    "created_by",
    "updated_by",
    "created_at",
    "updated_at",
)
_SHIPMENT_ITEM_EXPORT_FIELDS = (
    "item_id",
    "shipment_id",
    "product_line_id",
    "product_archive_id",
    "kingdee_code",
    "product_name",
    "spec_model",
    "brand_model",
    "unit",
    "contract_quantity_snapshot",
    "shipped_quantity",
    "sort_order",
    "created_at",
    "updated_at",
)
_INVOICE_EXPORT_FIELDS = (
    "application_id",
    "customer_id",
    "customer_name",
    "customer_business_info",
    "company_entity_id",
    "company_name",
    "company_business_info",
    "contract_items",
    "non_contract_amount",
    "total_amount",
    "invoice_type",
    "note",
    "status",
    "invoice_number",
    "invoice_date",
    "created_by",
    "updated_by",
    "created_at",
    "updated_at",
)
_PAYMENT_EXPORT_FIELDS = (
    "record_id",
    "customer_id",
    "customer_name",
    "customer_business_info",
    "company_entity_id",
    "company_name",
    "company_business_info",
    "contract_items",
    "non_contract_amount",
    "total_amount",
    "payment_method",
    "note",
    "status",
    "payment_number",
    "payment_date",
    "created_by",
    "updated_by",
    "created_at",
    "updated_at",
)
_EXPENSE_EXPORT_FIELDS = (
    "expense_id",
    "name",
    "expense_type",
    "expense_date",
    "company_entity_id",
    "company_name",
    "total_amount",
    "note",
    "status",
    "created_by",
    "updated_by",
    "deleted_at",
    "created_at",
    "updated_at",
)
_EXPENSE_ALLOCATION_EXPORT_FIELDS = (
    "allocation_id",
    "expense_id",
    "target_level",
    "salesperson_user_id",
    "salesperson_name",
    "customer_id",
    "customer_name",
    "contract_id",
    "contract_no",
    "project_name",
    "amount",
    "sort_order",
    "created_at",
    "updated_at",
)


def _json_error(message: str, *, status: int, code: str) -> JsonResponse:
    return JsonResponse({"ok": False, "error": message, "code": code}, status=status)


def _require_production_order_service(request):
    try:
        validate_internal_service_request(
            request,
            allowed_services=PRODUCTION_ORDER_SERVICES,
        )
    except InternalServiceAuthError as exc:
        return _json_error(str(exc), status=exc.status_code, code=exc.code)
    return None


def _export_value(value):
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {
            key: _export_value(item)
            for key, item in value.items()
            if str(key).replace("_", "").lower() not in _EXPORT_STORAGE_KEYS
        }
    if isinstance(value, (list, tuple)):
        return [_export_value(item) for item in value]
    return value


def _export_model_fields(item, fields: tuple[str, ...]) -> dict:
    return {field: _export_value(getattr(item, field)) for field in fields}


def _safe_attachment_name(value) -> str:
    return str(value or "").strip().replace("\\", "/").rsplit("/", 1)[-1]


def _source_attachment_id(value) -> str:
    if not isinstance(value, dict):
        return ""
    raw_id = str(value.get("id") or "").strip()
    if raw_id and len(raw_id) <= 128:
        return raw_id
    identity = "|".join((
        raw_id,
        str(
            value.get("path")
            or value.get("filePath")
            or value.get("localPath")
            or value.get("storagePath")
            or ""
        ).strip(),
        str(value.get("name") or value.get("fileName") or "").strip(),
    ))
    if not identity.strip("|"):
        return ""
    return f"source-file-{hashlib.sha256(identity.encode('utf-8')).hexdigest()[:32]}"


def _export_attachment_metadata(value) -> dict:
    if not isinstance(value, dict):
        return {}
    try:
        size = max(0, int(value.get("size") or 0))
    except (TypeError, ValueError):
        size = 0
    return {
        "id": _source_attachment_id(value),
        "name": _safe_attachment_name(value.get("name") or value.get("fileName")),
        "size": size,
        "contentType": str(value.get("contentType") or value.get("content_type") or "").strip(),
        "uploadedAt": str(value.get("uploadedAt") or "").strip(),
        "uploadedBy": str(value.get("uploadedBy") or "").strip(),
    }


def _registered_attachment(owner_type: str, owner_id: str, attachment_id: str):
    if owner_type == "order":
        owner = CrmContract.objects.filter(contract_id=owner_id).only("details").first()
        rows = views._contract_detail_attachments_from_value(owner.details) if owner else []
        disk_path = views._contract_attachment_disk_path
    elif owner_type == "shipment":
        owner = CrmShipmentRecord.objects.filter(shipment_id=owner_id).only("attachments").first()
        rows = owner.attachments if owner and isinstance(owner.attachments, list) else []
        disk_path = views._shipment_attachment_disk_path
    elif owner_type == "invoice":
        owner = CrmInvoiceApplication.objects.filter(application_id=owner_id).only("attachment").first()
        rows = [owner.attachment] if owner and isinstance(owner.attachment, dict) and owner.attachment else []
        disk_path = views._invoice_attachment_disk_path
    elif owner_type == "payment":
        owner = CrmPaymentRecord.objects.filter(record_id=owner_id).only("attachment").first()
        rows = [owner.attachment] if owner and isinstance(owner.attachment, dict) and owner.attachment else []
        disk_path = views._payment_attachment_disk_path
    elif owner_type == "expense":
        owner = CrmExpenseRecord.objects.filter(expense_id=owner_id).only("attachments").first()
        rows = owner.attachments if owner and isinstance(owner.attachments, list) else []
        disk_path = views._expense_attachment_disk_path
    else:
        return None, None

    attachment = next(
        (
            row
            for row in rows
            if isinstance(row, dict) and _source_attachment_id(row) == attachment_id
        ),
        None,
    )
    if attachment is None:
        return None, None
    raw_path = (
        attachment.get("path")
        or attachment.get("filePath")
        or attachment.get("localPath")
        or attachment.get("storagePath")
    )
    return attachment, disk_path(raw_path)


@csrf_exempt
@require_GET
def production_order_attachment_download(request):
    """Return one registered CRM attachment to the production-order service."""
    denied = _require_production_order_service(request)
    if denied is not None:
        return denied
    owner_type = str(request.GET.get("ownerType") or "").strip()
    owner_id = str(request.GET.get("ownerId") or "").strip()
    attachment_id = str(request.GET.get("attachmentId") or "").strip()
    if (
        owner_type not in {"order", "shipment", "invoice", "payment", "expense"}
        or not owner_id
        or len(owner_id) > 128
        or not attachment_id
        or len(attachment_id) > 128
    ):
        return _json_error(
            "附件下载参数不合法",
            status=400,
            code="INVALID_SALES_ATTACHMENT_REFERENCE",
        )
    attachment, disk_path = _registered_attachment(owner_type, owner_id, attachment_id)
    if attachment is None or disk_path is None or not disk_path.is_file():
        return _json_error(
            "附件不存在或文件不可用",
            status=404,
            code="SALES_ATTACHMENT_NOT_FOUND",
        )
    filename = _safe_attachment_name(attachment.get("name")) or disk_path.name or "attachment"
    content_type = (
        str(attachment.get("contentType") or attachment.get("content_type") or "").strip()
        or mimetypes.guess_type(filename)[0]
        or "application/octet-stream"
    )
    response = FileResponse(
        disk_path.open("rb"),
        as_attachment=True,
        filename=filename,
        content_type=content_type,
    )
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def _export_attachment_list(value) -> list[dict]:
    raw_items = value if isinstance(value, list) else []
    return [
        metadata
        for raw in raw_items
        if (metadata := _export_attachment_metadata(raw))
    ]


def _is_fixture_contract(item: CrmContract) -> bool:
    contract_id = str(item.contract_id or "").strip().lower()
    contract_no = str(item.contract_no or "").strip().upper()
    return bool(
        any(contract_id.startswith(prefix) for prefix in _FIXTURE_CONTRACT_ID_PREFIXES)
        or any(contract_no.startswith(prefix) for prefix in _FIXTURE_CONTRACT_NO_PREFIXES)
    )


def _contract_ids_from_finance_items(value) -> set[str]:
    rows = value if isinstance(value, list) else []
    return {
        str(row.get("contractId") or row.get("contract_id") or "").strip()
        for row in rows
        if isinstance(row, dict)
        and str(row.get("contractId") or row.get("contract_id") or "").strip()
    }


@csrf_exempt
@require_GET
def production_order_export(request):
    """Export CRM order-domain rows for a one-time service migration.

    This endpoint intentionally applies service authentication only. It is a
    database migration boundary, not a user-facing list, so browser-user CRM
    scope must not silently omit records. Every exported field is explicit to
    keep schema version 1 stable and prevent storage paths from leaking.
    """
    denied = _require_production_order_service(request)
    if denied is not None:
        return denied
    schema_version = str(request.GET.get("schemaVersion") or "").strip()
    if schema_version != PRODUCTION_ORDER_EXPORT_SCHEMA_VERSION:
        return _json_error(
            "仅支持 schemaVersion=1 的商务管理系统迁移导出",
            status=400,
            code="UNSUPPORTED_EXPORT_SCHEMA_VERSION",
        )

    include_fixtures_value = str(request.GET.get("includeFixtures") or "0").strip()
    if include_fixtures_value not in {"0", "1"}:
        return _json_error(
            "includeFixtures 仅支持 0 或 1",
            status=400,
            code="INVALID_INCLUDE_FIXTURES",
        )
    include_fixtures = include_fixtures_value == "1"

    contract_rows = list(CrmContract.objects.all().order_by("contract_id"))
    fixture_contract_ids = {
        str(item.contract_id)
        for item in contract_rows
        if _is_fixture_contract(item)
    }
    excluded_fixture_counts = {
        "orders": 0,
        "shipments": 0,
        "invoices": 0,
        "payments": 0,
        "expenses": 0,
    }

    orders = []
    for item in contract_rows:
        is_fixture = str(item.contract_id) in fixture_contract_ids
        if is_fixture and not include_fixtures:
            excluded_fixture_counts["orders"] += 1
            continue
        row = _export_model_fields(item, _ORDER_EXPORT_FIELDS)
        row["is_fixture"] = is_fixture
        raw_attachments = views._contract_detail_attachments_from_value(item.details)
        row["attachments"] = [
            _export_attachment_metadata(attachment)
            for attachment in raw_attachments
        ]
        orders.append(row)

    shipments = []
    shipment_queryset = CrmShipmentRecord.objects.prefetch_related("items").order_by("shipment_id")
    for item in shipment_queryset:
        is_fixture = str(item.contract_id) in fixture_contract_ids
        if is_fixture and not include_fixtures:
            excluded_fixture_counts["shipments"] += 1
            continue
        row = _export_model_fields(item, _SHIPMENT_EXPORT_FIELDS)
        row["is_fixture"] = is_fixture
        row["attachments"] = _export_attachment_list(item.attachments)
        row["items"] = [
            _export_model_fields(child, _SHIPMENT_ITEM_EXPORT_FIELDS)
            for child in item.items.all().order_by("sort_order", "item_id")
        ]
        shipments.append(row)

    invoices = []
    for item in CrmInvoiceApplication.objects.all().order_by("application_id"):
        is_fixture = bool(_contract_ids_from_finance_items(item.contract_items) & fixture_contract_ids)
        if is_fixture and not include_fixtures:
            excluded_fixture_counts["invoices"] += 1
            continue
        row = _export_model_fields(item, _INVOICE_EXPORT_FIELDS)
        row["is_fixture"] = is_fixture
        row["attachment"] = _export_attachment_metadata(item.attachment)
        invoices.append(row)

    payments = []
    for item in CrmPaymentRecord.objects.all().order_by("record_id"):
        is_fixture = bool(_contract_ids_from_finance_items(item.contract_items) & fixture_contract_ids)
        if is_fixture and not include_fixtures:
            excluded_fixture_counts["payments"] += 1
            continue
        row = _export_model_fields(item, _PAYMENT_EXPORT_FIELDS)
        row["is_fixture"] = is_fixture
        row["attachment"] = _export_attachment_metadata(item.attachment)
        payments.append(row)

    expenses = []
    expense_queryset = CrmExpenseRecord.objects.prefetch_related("allocations").order_by("expense_id")
    for item in expense_queryset:
        allocation_rows = list(item.allocations.all().order_by("sort_order", "allocation_id"))
        is_fixture = any(
            str(child.contract_id or "") in fixture_contract_ids
            for child in allocation_rows
        )
        if is_fixture and not include_fixtures:
            excluded_fixture_counts["expenses"] += 1
            continue
        row = _export_model_fields(item, _EXPENSE_EXPORT_FIELDS)
        row["is_fixture"] = is_fixture
        row["attachments"] = _export_attachment_list(item.attachments)
        row["allocations"] = [
            _export_model_fields(child, _EXPENSE_ALLOCATION_EXPORT_FIELDS)
            for child in allocation_rows
        ]
        expenses.append(row)

    return JsonResponse({
        "schemaVersion": int(PRODUCTION_ORDER_EXPORT_SCHEMA_VERSION),
        "exportedAt": timezone.now().isoformat(),
        "counts": {
            "orders": len(orders),
            "shipments": len(shipments),
            "shipmentItems": sum(len(row["items"]) for row in shipments),
            "invoices": len(invoices),
            "payments": len(payments),
            "expenses": len(expenses),
            "expenseAllocations": sum(len(row["allocations"]) for row in expenses),
            "excludedFixtureOrders": excluded_fixture_counts["orders"],
            "excludedFixtureShipments": excluded_fixture_counts["shipments"],
            "excludedFixtureInvoices": excluded_fixture_counts["invoices"],
            "excludedFixturePayments": excluded_fixture_counts["payments"],
            "excludedFixtureExpenses": excluded_fixture_counts["expenses"],
        },
        "orders": orders,
        "shipments": shipments,
        "invoices": invoices,
        "payments": payments,
        "expenses": expenses,
    })


def _contract_for_request(request, contract_id: str, *, for_update: bool = False):
    queryset = CrmContract.objects.select_related("opportunity", "opportunity__customer").filter(
        contract_id=contract_id,
        deleted_at__isnull=True,
        opportunity__deleted_at__isnull=True,
    )
    if for_update:
        # The customer relation is nullable, so PostgreSQL cannot lock every
        # table produced by the outer join. Only the contract row is mutable.
        queryset = queryset.select_for_update(of=("self",))
    item = queryset.first()
    if item is None or item.opportunity is None or views._contract_opportunity_for_request(request, item.opportunity_id) is None:
        return None
    return item


def _can_review_contract(request, item: CrmContract) -> bool:
    return bool(
        str(item.status or "").strip() == "待审核"
        and views._managed_contract_state(item) is None
        and (
            views._is_crm_admin_request(request)
            or views._is_assigned_opportunity_business_user(request, item.opportunity)
        )
    )


def _serialize_contract(item: CrmContract, request) -> dict:
    payload = views.serialize_crm_contract(item, request)
    payload["canContractReview"] = _can_review_contract(request, item)
    return payload


def _serialize_customer_detail(item, request) -> dict:
    """Return the read-only customer workspace used by production-order.

    CRM remains the authority for visibility and serialization.  Keeping the
    related records behind this endpoint prevents the production-order app
    from reconstructing customer scope or reaching CRM's database directly.
    """
    customer_payload = {
        **views.serialize_customer_for_request(item, request),
        "registryProfile": views.serialize_profile(item),
    }
    contacts = list(item.contacts.all().order_by("sort_order", "contact_id"))

    visits = list(
        views._filter_visit_queryset_for_crm(
            request,
            CrmVisit.objects.filter(
                customer_id=item.customer_id,
                deleted_at__isnull=True,
            ).order_by("-start_time", "-created_at"),
        )
    )
    views._attach_crm_department_rows(visits, lambda visit: visit.visitor_user_id)

    opportunities = list(
        views._filter_opportunity_queryset_for_crm(
            request,
            CrmOpportunity.objects.select_related("customer", "signing_customer")
            .filter(customer_id=item.customer_id, deleted_at__isnull=True)
            .order_by("-updated_at", "opportunity_id"),
        )
    )
    views._attach_crm_department_rows(opportunities, lambda opportunity: opportunity.owner_user_id)
    views._attach_opportunity_business_users(opportunities)
    views._prefetch_opportunity_stars(opportunities, request)
    opportunity_payloads = [views.serialize_opportunity(opportunity, request) for opportunity in opportunities]

    return {
        "item": customer_payload,
        "contacts": [views.serialize_contact(contact) for contact in contacts],
        "visits": [views.serialize_visit(visit, request) for visit in visits],
        "opportunities": opportunity_payloads,
        "wonOpportunities": [
            opportunity
            for opportunity in opportunity_payloads
            if str(opportunity.get("stage") or "").strip() == "已签合同"
        ],
    }


def _enrich_contract_response(response, request):
    if response.status_code != 200 or getattr(response, "streaming", False):
        return response
    try:
        payload = json.loads(response.content.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return response
    rows = payload.get("items") if isinstance(payload, dict) else None
    item_payload = payload.get("item") if isinstance(payload, dict) else None
    contract_ids = []
    if isinstance(rows, list):
        contract_ids.extend(str(row.get("id") or "").strip() for row in rows if isinstance(row, dict))
    if isinstance(item_payload, dict):
        contract_ids.append(str(item_payload.get("id") or "").strip())
    contract_ids = [value for value in contract_ids if value]
    if not contract_ids:
        payload["ok"] = True
        return JsonResponse(payload, status=response.status_code)
    items = list(
        CrmContract.objects.select_related("opportunity", "opportunity__customer", "workbench_workflow")
        .filter(contract_id__in=contract_ids, deleted_at__isnull=True)
    )
    views._attach_opportunity_business_users([item.opportunity for item in items if item.opportunity is not None])
    item_map = {item.contract_id: item for item in items}
    if isinstance(rows, list):
        payload["items"] = [
            _serialize_contract(item_map[row_id], request)
            if (row_id := str(row.get("id") or "").strip()) in item_map else row
            for row in rows
        ]
    if isinstance(item_payload, dict):
        row_id = str(item_payload.get("id") or "").strip()
        if row_id in item_map:
            payload["item"] = _serialize_contract(item_map[row_id], request)
    payload["ok"] = True
    return JsonResponse(payload, status=response.status_code)


@csrf_exempt
@require_GET
def production_order_opportunities(request):
    """Proxy the CRM opportunity list for the production-order app.

    The request still carries the browser user's CRM authorization; the
    service header only proves that the caller is the production-order
    backend.  Reusing the normal CRM view keeps its data-scope filtering and
    list-lite pagination in one place.
    """
    denied = _require_production_order_service(request)
    if denied is not None:
        return denied
    return views.opportunities_collection(request)


@csrf_exempt
@require_GET
def production_order_opportunity_detail(request, opportunity_id: str):
    denied = _require_production_order_service(request)
    if denied is not None:
        return denied
    return views.opportunity_item(request, opportunity_id)


@csrf_exempt
@require_GET
def production_order_opportunity_solution_products(request, opportunity_id: str):
    denied = _require_production_order_service(request)
    if denied is not None:
        return denied
    return views.opportunity_solution_products(request, opportunity_id)


@csrf_exempt
@require_GET
def production_order_opportunity_contracts(request, opportunity_id: str):
    """Return the actual CRM contract records belonging to one opportunity."""
    denied = _require_production_order_service(request)
    if denied is not None:
        return denied
    denied = views._ensure_crm_access(request)
    if denied is not None:
        return denied

    opportunity = views._filter_opportunity_queryset_for_crm(
        request,
        CrmOpportunity.objects.select_related("customer").filter(
            opportunity_id=opportunity_id,
            deleted_at__isnull=True,
        ),
    ).first()
    if opportunity is None:
        return _json_error("CRM项目不存在或当前账号无权查看", status=404, code="OPPORTUNITY_NOT_FOUND")

    contracts = list(
        CrmContract.objects.select_related("opportunity", "opportunity__customer")
        .filter(opportunity_id=opportunity_id, deleted_at__isnull=True)
        .exclude(status="已作废")
        .order_by("-updated_at", "contract_id")
    )
    views._attach_opportunity_business_users([row.opportunity for row in contracts])
    return JsonResponse({
        "ok": True,
        "opportunityId": opportunity_id,
        "items": [views.serialize_crm_contract(row, request) for row in contracts],
        "total": len(contracts),
    })


@csrf_exempt
@require_GET
def production_order_customers(request):
    """Expose the CRM customer list to production-order through the service boundary."""
    denied = _require_production_order_service(request)
    if denied is not None:
        return denied
    # customers_collection owns CRM scope filtering, pagination and list metadata.
    response = views.customers_collection(request)
    if response.status_code != 200 or getattr(response, "streaming", False):
        return response
    try:
        payload = json.loads(response.content.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return response
    options = payload.get("filterOptions")
    if isinstance(options, dict):
        region_options = views._region_filter_options()
        options["provinces"] = region_options.get("provinces", [])
        options["citiesByProvince"] = region_options.get("citiesByProvince", {})
    payload["ok"] = True
    return JsonResponse(payload, status=response.status_code)


@csrf_exempt
@require_http_methods(["GET", "POST"])
def production_order_customer_detail(request, customer_id: str):
    denied = _require_production_order_service(request)
    if denied is not None:
        return denied
    if request.method == "POST":
        try:
            data = json.loads(request.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return _json_error(
                "客户工商信息请求必须是有效的 JSON 对象",
                status=400,
                code="INVALID_CUSTOMER_BUSINESS_INFO_PAYLOAD",
            )
        if not isinstance(data, dict):
            return _json_error(
                "客户工商信息请求必须是 JSON 对象",
                status=400,
                code="INVALID_CUSTOMER_BUSINESS_INFO_PAYLOAD",
            )
        if data.get("businessInfoOnly") is not True:
            return _json_error(
                "该接口仅允许更新客户工商信息",
                status=400,
                code="CRM_CUSTOMER_BUSINESS_INFO_ONLY_REQUIRED",
            )
        forbidden_fields = sorted(set(data) - CUSTOMER_BUSINESS_INFO_UPDATE_FIELDS)
        if forbidden_fields:
            return _json_error(
                f"该接口不允许更新字段：{', '.join(forbidden_fields)}",
                status=400,
                code="CRM_CUSTOMER_BUSINESS_INFO_FIELDS_FORBIDDEN",
            )
        # Reuse CRM's normal customer writer so record visibility, edit
        # permission, businessInfoOnly validation and history stay authoritative
        # in CRM rather than being duplicated in the production-order service.
        return views.customer_item(request, customer_id)
    denied = views._ensure_crm_access(request)
    if denied is not None:
        return denied
    customer_id = resolve_customer_id(customer_id)
    customer = views._filter_customer_management_queryset_for_crm(
        request,
        CrmCustomer.objects.filter(customer_id=customer_id, deleted_at__isnull=True),
    ).first()
    if customer is None:
        return _json_error("客户不存在或当前账号无权查看", status=404, code="CUSTOMER_NOT_FOUND")
    return JsonResponse(_serialize_customer_detail(customer, request))


@require_GET
def production_order_company_entities(request):
    """Compatibility read adapter for the platform-owned directory."""
    denied = _require_production_order_service(request)
    if denied is not None:
        return denied
    return views.company_entities_collection(request)


@require_GET
def production_order_company_entity_detail(request, entity_id: int):
    denied = _require_production_order_service(request)
    if denied is not None:
        return denied
    return views.company_entity_item(request, entity_id)


@csrf_exempt
@require_GET
def production_order_contracts(request):
    denied = _require_production_order_service(request)
    if denied is not None:
        return denied
    return _enrich_contract_response(views.contracts_collection(request), request)


@csrf_exempt
@require_GET
def production_order_contract_detail(request, contract_id: str):
    denied = _require_production_order_service(request)
    if denied is not None:
        return denied
    return _enrich_contract_response(views.contract_item(request, contract_id), request)


@csrf_exempt
@require_http_methods(["POST"])
def production_order_contract_review(request, contract_id: str):
    denied = _require_production_order_service(request)
    if denied is not None:
        return denied
    denied = views._ensure_crm_access(request)
    if denied is not None:
        return denied
    data = views._body(request)
    if "contractAmount" not in data or "projectTotalAmount" not in data:
        return _json_error("合同金额、项目总金额不能为空", status=400, code="CONTRACT_AMOUNT_REQUIRED")
    contract_amount = views._decimal(data.get("contractAmount"))
    project_total_amount = views._decimal(data.get("projectTotalAmount"))
    if (
        not contract_amount.is_finite()
        or not project_total_amount.is_finite()
        or contract_amount < 0
        or project_total_amount < 0
    ):
        return _json_error("合同金额格式不正确", status=400, code="INVALID_CONTRACT_AMOUNT")

    with transaction.atomic():
        item = _contract_for_request(request, contract_id, for_update=True)
        if item is None:
            return _json_error("合同不存在或当前账号无权查看", status=404, code="CONTRACT_NOT_FOUND")
        if not (
            views._is_crm_admin_request(request)
            or views._is_assigned_opportunity_business_user(request, item.opportunity)
        ):
            return views._crm_record_forbidden()
        current_status = str(item.status or "").strip()
        if current_status == "已签订":
            return _json_error("该合同已完成审核，请刷新页面", status=409, code="CONTRACT_ALREADY_REVIEWED")
        if views._managed_contract_state(item) is not None or views._contract_under_business_review(item):
            return _json_error("请在 CRM 工作中台完成该合同的办理流程", status=409, code="CONTRACT_WORKBENCH_MANAGED")
        if current_status != "待审核":
            return _json_error("只有待审核合同可以审核", status=400, code="CONTRACT_NOT_PENDING")
        before_amount = item.contract_amount
        before_project_total = item.project_total_amount
        item.contract_amount = contract_amount
        item.project_total_amount = project_total_amount
        item.status = "已签订"
        item.save(update_fields=["contract_amount", "project_total_amount", "status", "updated_at"])
        views._record_crm_history(
            request,
            CrmHistoryLog.MODULE_OPPORTUNITY,
            item.opportunity_id,
            item.opportunity.name,
            "contract_review",
            views._history_summary(
                f"审核合同「{item.contract_no or item.contract_id}」",
                [
                    "【合同状态】待审核 > 已签订",
                    f"【合同金额】{before_amount} > {contract_amount}",
                    f"【项目总金额】{before_project_total} > {project_total_amount}",
                ],
            ),
        )
        views._bump_opportunity_list_cache_version()
        views._attach_opportunity_business_users([item.opportunity])
        payload = _serialize_contract(item, request)
    return JsonResponse({"ok": True, "item": payload})


@csrf_exempt
@require_http_methods(["POST"])
def production_order_contract_preview(request, contract_id: str):
    denied = _require_production_order_service(request)
    if denied is not None:
        return denied
    denied = views._ensure_crm_access(request)
    if denied is not None:
        return denied
    item = _contract_for_request(request, contract_id)
    if item is None:
        return _json_error("合同不存在或当前账号无权查看", status=404, code="CONTRACT_NOT_FOUND")
    payload = _serialize_contract(item, request)
    preview_payload = {
        "name": payload.get("name", ""),
        "customerName": payload.get("customerName", ""),
        "dealerCustomerName": payload.get("dealerCustomerName", ""),
        "ourAmount": payload.get("contractAmount", 0),
        "totalAmount": payload.get("projectTotalAmount", 0),
        "contractSigningDate": payload.get("signingDate", ""),
        "contractType": payload.get("contractType", ""),
        "signingCompany": payload.get("sellerName", ""),
        "sellerName": payload.get("sellerName", ""),
        "auxiliaryExpenses": payload.get("auxiliaryExpenses", []),
        "contractDetails": payload.get("contractDetails", {}),
    }
    had_body = hasattr(request, "_body")
    original_body = getattr(request, "_body", None)
    request._body = json.dumps(preview_payload, ensure_ascii=False).encode("utf-8")
    try:
        return views.opportunity_contract_pdf_preview(request, item.opportunity_id)
    finally:
        if had_body:
            request._body = original_body
        else:
            delattr(request, "_body")


# The production-order UI reuses the current CRM contract workspace. Keep this
# integration surface explicit: every accepted path resolves to one existing
# CRM view, so its normal record scope and write permission checks remain the
# authority. Unknown resources never fall through to the wider CRM API.
_PARITY_ROUTES = (
    (re.compile(r"^permissions/current$"), frozenset({"GET"}), views.crm_current_permission),
    (re.compile(r"^contracts$"), frozenset({"GET", "POST"}), views.contracts_collection),
    (re.compile(r"^contracts/(?P<contract_id>[^/]+)/pdf-preview$"), frozenset({"POST"}), views.contract_pdf_preview),
    (re.compile(r"^contracts/(?P<contract_id>[^/]+)$"), frozenset({"GET", "PUT", "DELETE"}), views.contract_item),
    (re.compile(r"^shipment-contracts$"), frozenset({"GET"}), views.shipment_contracts_collection),
    (re.compile(r"^shipments$"), frozenset({"GET", "POST"}), views.shipments_collection),
    (re.compile(r"^shipments/(?P<shipment_id>[^/]+)/attachments/(?P<attachment_id>[^/]+)$"), frozenset({"GET", "DELETE"}), views.shipment_record_attachment),
    (re.compile(r"^shipments/(?P<shipment_id>[^/]+)/attachments$"), frozenset({"GET", "POST"}), views.shipment_record_attachment),
    (re.compile(r"^shipments/(?P<shipment_id>[^/]+)$"), frozenset({"GET", "PUT", "DELETE"}), views.shipment_item),
    (re.compile(r"^invoice-applications$"), frozenset({"GET", "POST"}), views.invoice_applications_collection),
    (re.compile(r"^invoice-applications/(?P<application_id>[^/]+)/attachment$"), frozenset({"GET", "POST"}), views.invoice_application_attachment),
    (re.compile(r"^invoice-applications/(?P<application_id>[^/]+)$"), frozenset({"GET", "PUT"}), views.invoice_application_item),
    (re.compile(r"^payment-records$"), frozenset({"GET", "POST"}), views.payment_records_collection),
    (re.compile(r"^payment-records/(?P<record_id>[^/]+)/attachment$"), frozenset({"GET", "POST"}), views.payment_record_attachment),
    (re.compile(r"^payment-records/(?P<record_id>[^/]+)$"), frozenset({"GET", "PUT"}), views.payment_record_item),
    (re.compile(r"^expense-records$"), frozenset({"GET", "POST"}), views.expense_records_collection),
    (re.compile(r"^expense-records/(?P<expense_id>[^/]+)/attachments/(?P<attachment_id>[^/]+)$"), frozenset({"GET", "DELETE"}), views.expense_record_attachment),
    (re.compile(r"^expense-records/(?P<expense_id>[^/]+)/attachments$"), frozenset({"GET", "POST"}), views.expense_record_attachment),
    (re.compile(r"^expense-records/(?P<expense_id>[^/]+)$"), frozenset({"GET", "PUT", "DELETE"}), views.expense_record_item),
    (re.compile(r"^opportunities/contract-attachments/upload$"), frozenset({"POST"}), views.opportunity_contract_attachment_upload),
    (re.compile(r"^opportunities/(?P<opportunity_id>[^/]+)/contract-attachments/(?P<attachment_id>[^/]+)$"), frozenset({"GET"}), views.opportunity_contract_attachment_download),
    (re.compile(r"^opportunities/(?P<opportunity_id>[^/]+)/contract-pdf-preview$"), frozenset({"POST"}), views.opportunity_contract_pdf_preview),
    (re.compile(r"^opportunities/(?P<opportunity_id>[^/]+)/solution-products$"), frozenset({"GET"}), views.opportunity_solution_products),
    (re.compile(r"^opportunities/mall-amounts$"), frozenset({"GET"}), views.opportunity_mall_amounts),
    (re.compile(r"^opportunities/solution-products/stats$"), frozenset({"GET"}), views.solution_products_stats),
    (re.compile(r"^opportunities/solution-products/export$"), frozenset({"GET"}), views.solution_products_export),
    (re.compile(r"^opportunities/export$"), frozenset({"GET"}), views.opportunities_export),
    (re.compile(r"^opportunities/(?P<opportunity_id>[^/]+)$"), frozenset({"GET"}), views.opportunity_item),
    (re.compile(r"^opportunities$"), frozenset({"GET"}), views.opportunities_collection),
    (re.compile(r"^customers/(?P<customer_id>[^/]+)$"), frozenset({"GET", "POST"}), views.customer_item),
    (re.compile(r"^customers$"), frozenset({"GET"}), views.customers_collection),
    (re.compile(r"^dealers$"), frozenset({"GET"}), views.crm_dealers),
    (re.compile(r"^company-entities$"), frozenset({"GET"}), views.company_entities_collection),
    (re.compile(r"^directory/employees$"), frozenset({"GET"}), views.crm_employee_directory),
    (re.compile(r"^products/(?P<product_archive_id>[^/]+)/image$"), frozenset({"GET"}), views.crm_product_image),
    (re.compile(r"^products$"), frozenset({"GET"}), views.crm_product_catalog),
    (re.compile(r"^contract-pdf-previews/(?P<preview_token>[^/]+)$"), frozenset({"GET"}), views.opportunity_contract_pdf_preview_file),
)


@csrf_exempt
def production_order_parity(request, resource: str):
    denied = _require_production_order_service(request)
    if denied is not None:
        return denied
    raw_resource = str(resource or "")
    normalized = raw_resource.strip("/")
    if raw_resource != normalized or not normalized or "\\" in normalized or "//" in normalized or any(
        segment in {"", ".", ".."} for segment in normalized.split("/")
    ):
        return _json_error(
            "商务管理系统的 CRM 资源路径不合法",
            status=404,
            code="CRM_PARITY_RESOURCE_NOT_FOUND",
        )
    for pattern, methods, target in _PARITY_ROUTES:
        match = pattern.fullmatch(normalized)
        if match is None:
            continue
        if request.method not in methods:
            response = _json_error(
                "该 CRM 资源不支持当前请求方法",
                status=405,
                code="CRM_PARITY_METHOD_NOT_ALLOWED",
            )
            response["Allow"] = ", ".join(sorted(methods))
            return response
        return target(request, **match.groupdict())
    return _json_error(
        "商务管理系统无权访问该 CRM 资源",
        status=404,
        code="CRM_PARITY_RESOURCE_NOT_FOUND",
    )
