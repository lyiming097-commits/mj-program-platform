"""Separate sales/commercial applications from commercial order confirmation."""
import copy

from ..org_client import AuthOrgClientError
from ..permissions import APP_PERMISSION_ADMIN, get_request_app_permission
from ..services import DomainError


def stage_access(request):
    cached = getattr(request, "_order_stage_access", None)
    if cached is not None:
        return cached
    from ..api.common import configured_business_roles
    user_id = str(getattr(request, "auth_user_id", "") or "").strip()
    try:
        permission = get_request_app_permission(request)
    except AuthOrgClientError as exc:
        raise DomainError("权限目录暂不可用，请稍后重试", status=503, code="AUTH_ORG_UNAVAILABLE") from exc
    roles = set()
    if user_id:
        roles = {"manager"} if permission == APP_PERMISSION_ADMIN else configured_business_roles(request)
    request._order_stage_access = (user_id, roles)
    return user_id, roles


def can_apply_order(request):
    return bool(stage_access(request)[1] & {"sales", "handler", "manager"})


def can_enter_order(request, order=None):
    user_id, roles = stage_access(request)
    if "manager" in roles:
        return True
    if "handler" not in roles:
        return False
    return order is None or user_id == order.business_user_id or (
        not order.business_user_id and application_snapshot(order) and not application_reviewed(order)
    ) or (
        not order.business_user_id and user_id in {order.owner_user_id, order.created_by_id}
    )


def application_snapshot(order):
    for event in reversed(order.execution_history or []):
        if isinstance(event, dict) and event.get("action") in {"submit_application", "update_application"}:
            return event.get("after") or {}
    return None


def application_reviewed(order):
    application = application_snapshot(order)
    # Earlier applications did not capture a review event. Their submission
    # created no details or contract number, so existing official data is the
    # evidence of subsequent processing; do not put a draft over those records.
    legacy_reviewed = application is not None and "formData" not in application and bool(
        order.details or order.order_no or order.contract_register_mode
    )
    return bool(legacy_reviewed or order.locked_at or any(
        isinstance(event, dict) and event.get("action") == "review_order"
        for event in order.execution_history or []
    ))


def can_edit_application(request, order):
    from .order_stage_restart import confirmed_stage, stage_events
    application = application_snapshot(order)
    user_id, roles = stage_access(request)
    return bool(
        application and roles.intersection({"sales", "handler", "manager"})
        and application.get("applicantUserId") == user_id
        and not confirmed_stage(order, "application", stage_events(order)[0].get("application", {}))
        and not application_reviewed(order) and not order.deleted_at
        and not order.archived_at and order.lifecycle == "preorder"
    )


def application_form_data(order):
    """Incomplete application fields never replace reviewed order data."""
    application = application_snapshot(order)
    if not application or application_reviewed(order):
        return None
    value = application.get("formData")
    return copy.deepcopy(value) if isinstance(value, dict) else None


def validate_application_review(payload):
    """Mirror existing order-form completeness when accepting a sales draft."""
    details = payload.get("contractDetails", {})
    if not isinstance(details, dict):
        raise DomainError("订单确认资料格式不正确", code="APPLICATION_REVIEW_INCOMPLETE")
    from .order_project_info import normalize_project_info
    try:
        normalize_project_info(details.get("projectInfo"))
    except ValueError as exc:
        raise DomainError(str(exc), code="APPLICATION_REVIEW_INCOMPLETE") from exc
    missing = []

    def require(value, label):
        if value is None or isinstance(value, (dict, list, bool)) or not str(value).strip():
            missing.append(label)

    def section(key):
        value = details.get(key)
        return value if isinstance(value, dict) else {}

    if not isinstance(payload.get("bindOpportunity"), bool):
        missing.append("是否绑定商机")
    elif payload["bindOpportunity"]:
        require(payload.get("opportunityId"), "绑定商机")
    require(payload.get("projectName", payload.get("name")), "项目名称")
    require(payload.get("customerId"), "终端用户")
    require(payload.get("ownerUserId"), "业务员")
    require(payload.get("businessUserId"), "商务")
    require(details.get("buyerName", payload.get("buyerName")), "签订单位")
    require(details.get("buyerType"), "签订单位来源")
    if isinstance(details.get("buyerType"), str) and details["buyerType"] in {"终端用户", "经销商"}:
        require(details.get("buyerSourceId"), "签订单位来源客户")
    require(section("buyerBusinessInfo").get("fullName"), "签订单位工商信息全称")
    require(payload.get("sellerName") or payload.get("signingCompany"), "我方公司")
    seller = payload.get("companyBusinessInfo", section("sellerBusinessInfo"))
    require(seller.get("fullName") if isinstance(seller, dict) else None, "我方公司工商信息全称")
    overrides, delivery = section("sectionOverrides"), section("delivery")
    if "section4" in overrides:
        require(overrides["section4"], "交货与验收约定")
    else:
        if "leadTimeText" in delivery and not delivery.get("date") and not delivery.get("standardLeadDays"):
            require(delivery["leadTimeText"], "发货日期")
        require(delivery.get("address"), "收货地址和收货人信息")
    if "section2" in overrides:
        require(overrides["section2"], "质量与质保约定")
    if "section3" in overrides:
        require(overrides["section3"], "付款约定")
    elif section("payment").get("mode") == "manual":
        require(section("payment").get("manualTerm"), "付款约定")
    rows = payload.get("productLines", details.get("productLines", []))
    if not isinstance(rows, list) or not rows:
        missing.append("合同产品")
    else:
        for index, row in enumerate(rows, 1):
            if not isinstance(row, dict):
                missing.append(f"第{index}条合同产品")
                continue
            for key, label in (("productName", "产品名称"), ("specModel", "规格型号"), ("unit", "单位"),
                               ("quantity", "数量"), ("salePrice", "含税单价"), ("taxRate", "税率")):
                require(row.get(key), f"第{index}条{label}")
    if missing:
        raise DomainError("请完善订单确认必填项：" + "、".join(missing), code="APPLICATION_REVIEW_INCOMPLETE")
