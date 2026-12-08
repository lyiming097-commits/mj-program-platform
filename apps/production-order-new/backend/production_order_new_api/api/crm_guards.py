"""HTTP-boundary guards for CRM customer references.

The domain services still accept legacy records so existing data can be read and
reconciled. New customer-facing HTTP writes go through this module, which
resolves the customer from CRM and prevents a browser-supplied name/snapshot
from becoming authoritative.
"""

from __future__ import annotations

from django.core.exceptions import ObjectDoesNotExist

from platform_auth.client import extract_request_auth_token

from ..crm_client import (
    CrmProjectClientError,
    verify_crm_company_entity_payload,
    verify_crm_customer_payload,
)
from ..services import DomainError
from ..services.crm_customers import assert_customer_match, model_customer_identity
from .common import crm_customer_reference_present


def _request_id(request) -> str:
    return str(request.headers.get("X-Request-Id") or "").strip()[:64]


def _verified(payload: dict, request) -> dict:
    try:
        return verify_crm_customer_payload(
            dict(payload or {}),
            extract_request_auth_token(request) or "",
            request_id=_request_id(request),
        )
    except CrmProjectClientError as exc:
        raise DomainError(
            str(exc),
            code=exc.code or "CRM_CUSTOMER_VERIFY_FAILED",
            status=exc.status_code,
        ) from exc


def require_crm_customer(payload: dict, request, *, required: bool = True) -> dict:
    """Resolve a customer payload through CRM and return an enriched copy.

    ``required=False`` preserves the non-order/legacy counterparty workflow:
    an omitted reference remains a free-form historical record, while any
    explicit CRM id is still verified and normalized.
    """
    payload = dict(payload or {})
    # Enforce the selection gate before calling the upstream verifier.  Apart
    # from producing a clearer client error, this prevents a mocked or
    # unavailable CRM client from accidentally accepting a free-form customer
    # name on a new record.
    if required and not crm_customer_reference_present(payload):
        raise DomainError("请选择CRM客户", code="CRM_CUSTOMER_REQUIRED")
    if not crm_customer_reference_present(payload):
        return payload
    return _verified(payload, request)


def _order_company_entity_id(order) -> str:
    try:
        contract = order.contract
    except (AttributeError, ObjectDoesNotExist):
        return ""
    profile = contract.signing_unit_profile if isinstance(contract.signing_unit_profile, dict) else {}
    return str(
        profile.get("crmCompanyEntityId")
        or profile.get("companyEntityId")
        or ""
    ).strip()


def require_crm_company_entity(
    payload: dict,
    request,
    *,
    orders=(),
    required: bool = False,
) -> dict:
    """Resolve the seller through CRM and match it to linked order contracts."""
    result = dict(payload or {})
    snapshot = result.get("companyEntitySnapshot")
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    submitted_ids = {
        str(value or "").strip()
        for value in (
            result.get("companyEntityId"),
            result.get("company_entity_id"),
            snapshot.get("id"),
            snapshot.get("companyEntityId"),
            snapshot.get("entityId"),
        )
        if str(value or "").strip()
    }
    if len(submitted_ids) > 1:
        raise DomainError(
            "CRM我司主体引用不一致",
            code="CRM_COMPANY_ENTITY_MISMATCH",
            status=409,
        )
    order_ids = {
        entity_id
        for entity_id in (_order_company_entity_id(order) for order in orders or ())
        if entity_id
    }
    if len(order_ids) > 1:
        raise DomainError(
            "所选订单的我司主体不一致，不能合并办理",
            code="CRM_COMPANY_ENTITY_MISMATCH",
            status=409,
        )
    submitted_id = next(iter(submitted_ids), "")
    order_id = next(iter(order_ids), "")
    if submitted_id and order_id and submitted_id != order_id:
        raise DomainError(
            "所选我司主体与订单合同不一致",
            code="CRM_COMPANY_ENTITY_MISMATCH",
            status=409,
        )
    entity_id = submitted_id or order_id
    if entity_id:
        result["companyEntityId"] = entity_id
    try:
        return verify_crm_company_entity_payload(
            result,
            extract_request_auth_token(request) or "",
            request_id=_request_id(request),
            required=required,
        )
    except CrmProjectClientError as exc:
        raise DomainError(
            str(exc),
            code=exc.code or "CRM_COMPANY_ENTITY_VERIFY_FAILED",
            status=exc.status_code,
        ) from exc


def inherit_order_customer(payload: dict, request, order, *, required: bool = True) -> dict:
    """Validate/attach a customer for an order-linked write.

    An explicitly supplied customer is resolved through CRM. When omitted, an
    already-bound order customer is inherited without a second network round
    trip. Internal orders are the only new order type allowed to remain
    customer-less.
    """
    result = dict(payload or {})
    has_explicit = crm_customer_reference_present(result)
    order_id, order_snapshot, order_name = model_customer_identity(order)
    if has_explicit:
        result = _verified(result, request)
        explicit_id, explicit_snapshot, _ = model_customer_identity(
            type("CustomerPayload", (), {
                "crm_customer_id": result.get("crmCustomerId"),
                "crm_customer_snapshot": result.get("crmCustomerSnapshot"),
                "customer": result.get("customer") or result.get("customerName"),
            })(),
        )
        if order_id:
            assert_customer_match(
                explicit_id,
                explicit_snapshot,
                order_id,
                order_snapshot,
                message="提交客户与订单CRM客户不一致",
            )
        return result
    if order_id:
        result["crmCustomerId"] = order_id
        result["crmCustomerSnapshot"] = order_snapshot
        result["customer"] = order_name or getattr(order, "customer", "")
        result["customerName"] = result["customer"]
        return result
    order_type = str(getattr(order, "order_type", "external") or "external").strip().lower()
    if required and order_type not in {"internal", "内部", "内部订单"}:
        raise DomainError("订单必须绑定CRM客户", code="CRM_CUSTOMER_REQUIRED")
    return result


def require_order_crm_for_write(order) -> None:
    """Reject new HTTP facts for modern external orders without CRM identity.

    Rows imported before CRM integration can be left in the contract draft
    node and still need a short reconciliation window.  That narrow legacy
    exception is intentional; once an order has entered production execution,
    every new order-linked shipment/finance write must carry the order's CRM
    customer.  The domain services apply the same rule for non-HTTP callers.
    """
    if order is None:
        return
    order_type = str(getattr(order, "order_type", "external") or "external").strip().lower()
    if order_type in {"internal", "内部", "内部订单"}:
        return
    order_id, _snapshot, _name = model_customer_identity(order)
    if order_id:
        return
    stage = str(getattr(order, "stage", "") or "").strip().lower()
    current_step = str(getattr(order, "current_step", "") or "").strip().lower()
    if stage == "contract" and current_step == "contract":
        # Explicitly preserve the historical contract-stage reconciliation
        # path.  A CRM id supplied by the caller is still verified/matched by
        # ``inherit_order_customer`` and the domain service.
        return
    raise DomainError(
        "订单必须绑定CRM客户后才能新增关联业务",
        code="CRM_CUSTOMER_REQUIRED",
    )


def require_order_or_customer(payload: dict, request, order) -> dict:
    """Alias used by order-linked APIs for readability."""
    return inherit_order_customer(payload, request, order, required=True)
