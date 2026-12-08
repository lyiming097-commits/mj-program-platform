"""Optional sales application data, followed by the existing strict order review."""
import copy
import json

from django.db import transaction
from django.http import JsonResponse

from ..models import SalesOrderRecord
from ..org_client import AuthOrgClientError
from ..services.business_role_permissions import business_role_member_ids
from ..services import DomainError
from ..services.order_execution import execution_history
from ..services.order_stage_access import (
    application_snapshot, can_apply_order, can_edit_application, can_enter_order, stage_access,
)
from .common import api_endpoint, body


TEXT_FIELDS = {
    "projectName": 255, "name": 255, "opportunityId": 128, "opportunityName": 255,
    "customerId": 128, "customerName": 255, "customerProvince": 128, "customerCity": 128,
    "ownerUserId": 64, "owner": 255, "businessUserId": 64, "businessUserName": 255,
    "sellerName": 255, "signingCompany": 255, "companyEntityId": 128, "buyerName": 255,
    "signingDate": 32, "contractSigningDate": 32,
    "requirements": 5000,
}
OBJECT_FIELDS = {"customerBusinessInfo", "companyBusinessInfo", "contractDetails"}
LIST_FIELDS = {"productLines", "auxiliaryExpenses"}
DETAIL_FIELDS = {
    "projectInfo", "buyerType", "buyerSourceId", "buyerName", "buyerBusinessInfo",
    "sellerBusinessInfo", "warrantyStatus", "warrantyYears", "contractAmountOverride",
    "amountUppercase", "sectionOverrides", "payment", "delivery", "internal", "productLines",
}


def _normalize_form(payload, previous=None):
    """Keep blanks literal and reject malformed values without requiring completeness."""
    allowed = set(TEXT_FIELDS) | OBJECT_FIELDS | LIST_FIELDS | {"contractAmount", "bindOpportunity"}
    form = {key: copy.deepcopy(value) for key, value in previous.items() if key in allowed} if isinstance(previous, dict) else {}
    for key, limit in TEXT_FIELDS.items():
        if key not in payload:
            continue
        value = payload[key]
        if not isinstance(value, str) or len(value.strip()) > limit:
            raise DomainError("申请字段格式或长度不正确", code="APPLICATION_FIELDS_INVALID")
        form[key] = value.strip()
    for key in OBJECT_FIELDS | LIST_FIELDS:
        if key not in payload:
            continue
        value = payload[key]
        if not isinstance(value, dict if key in OBJECT_FIELDS else list):
            raise DomainError("申请资料格式不正确", code="APPLICATION_FIELDS_INVALID")
        form[key] = copy.deepcopy(value)
    if "contractAmount" in payload:
        from .sales_records import _money
        _money(payload["contractAmount"], "合同金额")
        form["contractAmount"] = payload["contractAmount"]
    if "bindOpportunity" in payload:
        if payload["bindOpportunity"] is not None and not isinstance(payload["bindOpportunity"], bool):
            raise DomainError("是否绑定商机格式不正确", code="APPLICATION_FIELDS_INVALID")
        form["bindOpportunity"] = payload["bindOpportunity"]
    if "projectName" in payload:
        form["name"] = form["projectName"]
    elif "name" in payload:
        form["projectName"] = form["name"]
    details = form.get("contractDetails", {})
    form["contractDetails"] = details = {key: value for key, value in details.items() if key in DETAIL_FIELDS}
    for key in ("projectInfo", "buyerBusinessInfo", "sellerBusinessInfo", "sectionOverrides", "payment", "delivery", "internal"):
        if key in details and not isinstance(details[key], dict):
            raise DomainError("申请明细格式不正确", code="APPLICATION_FIELDS_INVALID")
    for key in DETAIL_FIELDS - {"projectInfo", "buyerBusinessInfo", "sellerBusinessInfo", "sectionOverrides", "payment", "delivery", "internal", "productLines"}:
        if key in details and (isinstance(details[key], (dict, list, bool)) or len(str(details[key] or "")) > 10000):
            raise DomainError("申请明细字段格式不正确", code="APPLICATION_FIELDS_INVALID")
    for key in ("sectionOverrides", "payment", "delivery", "internal"):
        if any(isinstance(value, (dict, list, bool)) for value in details.get(key, {}).values()):
            raise DomainError("申请条款字段格式不正确", code="APPLICATION_FIELDS_INVALID")
    project = details.get("projectInfo", {})
    for key, value in project.items():
        if key in {"participants", "participantUserIds", "integrationWorkTypes"}:
            valid = isinstance(value, list) and len(value) <= 200 and all(isinstance(item, str) for item in value)
        elif key == "deadlineMustFinish":
            valid = value is None or isinstance(value, bool)
        else:
            valid = not isinstance(value, (dict, list, bool))
        if not valid:
            raise DomainError("申请项目字段格式不正确", code="APPLICATION_FIELDS_INVALID")
    incoming_details = payload.get("contractDetails", {})
    rows = payload.get("productLines", incoming_details.get("productLines", form.get("productLines", details.get("productLines", []))))
    if not isinstance(rows, list) or len(rows) > 1000 or any(not isinstance(row, dict) for row in rows):
        raise DomainError("申请产品明细格式不正确", code="APPLICATION_FIELDS_INVALID")
    from .sales_records import _money, _quantity, _product_customization_type
    previous_details = previous.get("contractDetails", {}) if isinstance(previous, dict) else {}
    previous_rows = previous.get("productLines", previous_details.get("productLines", [])) if isinstance(previous, dict) else []
    previous_types = {
        str(row.get("id")): row.get("customizationType", "standard")
        for row in previous_rows if isinstance(row, dict) and row.get("id")
    }
    rows = copy.deepcopy(rows)
    for index, row in enumerate(rows):
        if any(isinstance(row.get(key), (dict, list, bool)) for key in ("productName", "specModel", "unit", "brandModel", "remark")):
            raise DomainError("申请产品字段格式不正确", code="APPLICATION_FIELDS_INVALID")
        row["customizationType"] = _product_customization_type(
            row.get("customizationType", previous_types.get(str(row.get("id")), "standard")), index,
        )
        _quantity(row.get("quantity"), "产品数量")
        _money(row.get("unitPrice", row.get("salePrice", row.get("price"))), "产品单价")
        _money(row.get("taxRate"), "产品税率")
    if details.get("contractAmountOverride") not in (None, ""):
        _money(details["contractAmountOverride"], "合同金额")
    details["productLines"] = copy.deepcopy(rows)
    form["productLines"] = copy.deepcopy(rows)
    # Applicant identity is separate from the optional business salesperson.
    for key in ("name", "projectName", "customerId", "ownerUserId", "owner", "businessUserId", "businessUserName"):
        form.setdefault(key, "")
    form.setdefault("bindOpportunity", None)
    try:
        size = len(json.dumps(form, ensure_ascii=False, allow_nan=False).encode())
    except (TypeError, ValueError) as exc:
        raise DomainError("申请资料格式不正确", code="APPLICATION_FIELDS_INVALID") from exc
    if size > 512 * 1024:
        raise DomainError("申请资料过大，请减少产品或文字内容", code="APPLICATION_FIELDS_INVALID")
    return form


def _apply_application_references(order, form, request, previous=None):
    from .sales_records import (
        _crm_reference_json, _customer_reference, _reference_item,
        _sanitize_customer_snapshot, _sanitize_opportunity_snapshot,
    )
    from ..services.order_role_candidates import validate_order_people
    form.update(validate_order_people(form, previous))
    handler_id = form.get("businessUserId", "")
    customer_id = form.get("customerId", "")
    customer = _customer_reference(request, customer_id) if customer_id else {}
    form["customerName"] = str(customer.get("name") or customer.get("fullName") or "")
    opportunity_id = form.get("opportunityId", "")
    opportunity = {}
    if not order._state.adding and hasattr(order, "opportunity_workflow") and opportunity_id != order.crm_opportunity_id:
        raise DomainError("商机已与主订单绑定，不能在申请表单中更换来源", status=409, code="ORDER_SOURCE_LOCKED")
    if opportunity_id:
        opportunity = _reference_item(_crm_reference_json(request, f"opportunities/{opportunity_id}"))
        if str(opportunity.get("id") or opportunity.get("opportunityId") or "") != opportunity_id:
            raise DomainError("商机不存在或当前账号无权查看", status=404, code="OPPORTUNITY_NOT_FOUND")
        if SalesOrderRecord.objects.filter(crm_opportunity_id=opportunity_id, deleted_at__isnull=True).exclude(pk=order.pk).exists():
            raise DomainError("该商机已有关联订单，请打开原订单", status=409, code="OPPORTUNITY_ALREADY_ORDERED")
        form["opportunityName"] = str(opportunity.get("name") or opportunity.get("opportunityName") or "")
    else:
        form["opportunityName"] = ""
    # Only queue identity is materialized before review. Incomplete product,
    # amount and contract fields cannot become fulfillment or contract records.
    order.project_name = form.get("projectName", "")
    order.crm_customer_id = customer_id
    order.customer_name = form["customerName"]
    order.crm_customer_snapshot = _sanitize_customer_snapshot(customer)
    order.business_user_id = handler_id
    order.business_user_name = form["businessUserName"]
    order.crm_opportunity_id = opportunity_id
    order.crm_opportunity_snapshot = _sanitize_opportunity_snapshot(opportunity)


def _save_application(request, payload, order=None):
    from .sales_records import SalesRecordError, _actor, _check_revision, _serialize_order, _shipment_contract_summary
    try:
        with transaction.atomic():
            creating = order is None
            if creating:
                actor_id, actor_name = _actor(request)
                user_id = str(request.auth_user_id)
                user_name = str(getattr(request, "auth_user_name", "") or user_id)
                order = SalesOrderRecord(owner_user_id=user_id, owner_name=user_name,
                                         created_by_id=actor_id, created_by_name=actor_name)
                previous = None
            else:
                order = SalesOrderRecord.objects.select_for_update().get(pk=order.pk)
                if not can_edit_application(request, order):
                    raise DomainError("只能修改本人尚未确认的订单申请", status=403, code="ORDER_APPLICATION_READ_ONLY")
                if not str(payload.get("updatedAt") or "").strip():
                    raise DomainError("缺少订单版本，请刷新后重试", code="SALES_RECORD_REVISION_REQUIRED")
                _check_revision(payload, order, "订单申请")
                previous = application_snapshot(order)
                user_id, user_name = previous["applicantUserId"], previous["applicantName"]
            previous_form = (previous or {}).get("formData")
            if not creating and not isinstance(previous_form, dict):
                previous_form = _serialize_order(order, request)
                previous_form["requirements"] = (previous or {}).get("requirements", "")
            form = _normalize_form(payload, previous_form)
            _apply_application_references(order, form, request, previous_form)
            application = {
                "name": form["name"], "customerId": form["customerId"], "customerName": order.customer_name,
                "businessUserId": form["businessUserId"], "businessUserName": form["businessUserName"],
                "requirements": form.get("requirements", ""), "applicantUserId": user_id,
                "applicantName": user_name, "formData": form,
            }
            if previous and previous.get("submittedAt"):
                application["submittedAt"] = previous["submittedAt"]
            execution_history(order, request, "submit_application" if creating else "update_application", previous or {}, application)
            timestamp = order.execution_history[-1]["createdAt"]
            application.setdefault("submittedAt", timestamp)
            application["updatedAt"] = timestamp
            order.save()
        return JsonResponse({"ok": True, "item": _shipment_contract_summary(order, request), "capabilities": {"applicationFullDraft": True, "orderReviewVerification": True}}, status=201 if creating else 200)
    except SalesRecordError as exc:
        raise DomainError(str(exc), status=exc.status, code=exc.code) from exc


@api_endpoint(["GET", "POST"])
def order_applications(request):
    if request.method == "POST":
        if not can_apply_order(request):
            raise DomainError("仅销售或商务人员可提交订单申请", status=403, code="ORDER_APPLICATION_FORBIDDEN")
        return _save_application(request, body(request))
    user_id, roles = stage_access(request)
    if not user_id or not roles:
        raise DomainError("当前身份没有订单权限", status=403, code="ORDER_FORBIDDEN")
    handlers = []
    if can_apply_order(request):
        from .sales_records import _crm_reference_json, SalesRecordError
        try:
            directory = _crm_reference_json(request, "directory/employees")
        except SalesRecordError as exc:
            raise DomainError(str(exc), status=exc.status, code=exc.code) from exc
        try:
            handler_ids = business_role_member_ids("handler")
        except AuthOrgClientError as exc:
            raise DomainError("权限目录暂不可用，请稍后重试", status=503, code="AUTH_ORG_UNAVAILABLE") from exc
        handlers = [{"userId": str(row.get("userId") or row.get("id") or ""), "name": str(row.get("name") or "")}
                    for row in directory.get("items", [])
                    if isinstance(row, dict) and str(row.get("status", "active")) not in {"inactive", "disabled", "left"}
                    and str(row.get("userId") or row.get("id") or "") in handler_ids]
    return JsonResponse({"ok": True, "canApply": can_apply_order(request), "canEnter": can_enter_order(request),
                         "handlers": handlers, "applicationFullDraft": True,
                         "capabilities": {"applicationFullDraft": True, "orderReviewVerification": True}})


@api_endpoint(["GET", "PUT"])
def order_application_detail(request, order_id):
    order = SalesOrderRecord.objects.filter(pk=order_id, deleted_at__isnull=True).first()
    user_id, roles = stage_access(request)
    application = application_snapshot(order) if order else None
    if not application or not ("manager" in roles or application.get("applicantUserId") == user_id or can_enter_order(request, order)):
        raise DomainError("订单申请不存在或没有访问权限", status=404, code="ORDER_APPLICATION_NOT_FOUND")
    if request.method == "PUT":
        return _save_application(request, body(request), order)
    from .sales_records import _shipment_contract_summary
    return JsonResponse({"ok": True, "item": _shipment_contract_summary(order, request), "capabilities": {"applicationFullDraft": True, "orderReviewVerification": True}})


@api_endpoint(["GET"])
def order_application_directory(request):
    if not can_apply_order(request):
        raise DomainError("仅销售或商务人员可读取订单岗位人员", status=403, code="ORDER_APPLICATION_FORBIDDEN")
    from ..services.order_role_candidates import order_role_candidates
    return JsonResponse({"ok": True, **order_role_candidates(), "capabilities": {"orderRoleCandidates": True}})
