from django.http import JsonResponse

from ..models import Contract, ContractReview
from ..serializers import serialize_contract, serialize_contract_review
from ..services.contracts import (
    add_approval_level,
    cancel_contract_review_submission,
    contract_risk_check,
    decide_approval_task,
    save_contract,
    return_contract_stage,
    sign_contract,
    submit_preorder_review,
    submit_preorder_void_review,
    submit_contract_review,
    submit_void_review,
)
from .common import actor, api_endpoint, authorized_orders, body, configured_business_roles, require_business_roles, resolved_business_roles
from ..permissions import APP_PERMISSION_ADMIN, get_request_app_permission
from ..org_client import AuthOrgClientError, get_auth_organization_snapshot
from ..services import DomainError
from .crm_guards import inherit_order_customer


def _contract(order_no, request=None):
    if request is not None:
        authorized_orders(request).get(order_no=order_no)
    return Contract.objects.prefetch_related("lines", "fees", "reviews__levels__tasks").get(
        order_id=order_no,
        order__deleted_at__isnull=True,
    )


def _approval_authority(request):
    return {
        "actor_roles": resolved_business_roles(request),
        "actor_is_admin": get_request_app_permission(request) == APP_PERMISSION_ADMIN,
    }


@api_endpoint(["GET"])
def approval_directory(request):
    try:
        _departments, employees, org_revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        raise DomainError(str(exc), code="AUTH_ORG_UNAVAILABLE", status=exc.status_code) from exc
    items = [{
        "id": str(item.get("userId") or item.get("id") or ""),
        "name": str(item.get("rawName") or item.get("name") or ""),
        "departments": [str(row.get("name") or "") for row in item.get("departments") or [] if isinstance(row, dict)],
    } for item in employees if isinstance(item, dict) and str(item.get("userId") or item.get("id") or "")]
    return JsonResponse({"ok": True, "items": items, "orgRevision": org_revision})


@api_endpoint(["GET", "PUT"])
def contract_detail(request, order_no):
    require_business_roles(request, "sales", "handler", "finance", "manager")
    order = authorized_orders(request).get(order_no=order_no)
    if request.method == "PUT":
        require_business_roles(request, "sales", "handler", "manager")
        save_contract(order_no, inherit_order_customer(body(request), request, order, required=True), **actor(request))
    return JsonResponse({"ok": True, "item": serialize_contract(_contract(order_no))})


@api_endpoint(["POST"])
def contract_submit(request, order_no):
    require_business_roles(request, "sales", "handler", "manager")
    order = authorized_orders(request).get(order_no=order_no)
    payload = inherit_order_customer(body(request), request, order, required=True)
    review = submit_contract_review(order_no, category=str(payload.get("category") or ""), **actor(request))
    review = ContractReview.objects.prefetch_related("levels__tasks").get(pk=review.pk)
    return JsonResponse({"ok": True, "item": serialize_contract_review(review)})


@api_endpoint(["GET"])
def contract_risk_check_view(request, order_no):
    require_business_roles(request, "sales", "handler", "finance", "manager")
    authorized_orders(request).get(order_no=order_no)
    return JsonResponse({"ok": True, "item": contract_risk_check(order_no)})


@api_endpoint(["POST"])
def contract_cancel_submit(request, order_no):
    require_business_roles(request, "sales", "handler", "manager")
    order = authorized_orders(request).get(order_no=order_no)
    authority = _approval_authority(request)
    inherit_order_customer(body(request), request, order, required=False)
    contract = cancel_contract_review_submission(
        order_no,
        **actor(request),
        actor_roles=authority["actor_roles"],
        actor_is_admin=authority["actor_is_admin"],
    )
    return JsonResponse({"ok": True, "item": serialize_contract(_contract(order_no))})


@api_endpoint(["POST"])
def contract_stage_return(request, order_no, stage_id):
    require_business_roles(request, "handler", "manager")
    order = authorized_orders(request).get(order_no=order_no)
    # Returning an approval stage only changes workflow state. Keep legacy
    # orders operable without a CRM binding while validating explicit refs.
    payload = inherit_order_customer(body(request), request, order, required=False)
    return_contract_stage(order_no, stage_id, payload.get("reason"), **actor(request), **_approval_authority(request))
    return JsonResponse({"ok": True, "item": serialize_contract(_contract(order_no))})


@api_endpoint(["POST"])
def preorder_submit(request, order_no):
    require_business_roles(request, "sales", "handler", "manager")
    order = authorized_orders(request).get(order_no=order_no)
    payload = inherit_order_customer(body(request), request, order, required=True)
    review = submit_preorder_review(order_no, payload, **actor(request))
    review = ContractReview.objects.prefetch_related("levels__tasks").get(pk=review.pk)
    return JsonResponse({"ok": True, "item": serialize_contract_review(review)})


@api_endpoint(["POST"])
def preorder_void(request, order_no):
    payload = body(request)
    verified_roles = configured_business_roles(request)
    if get_request_app_permission(request) == APP_PERMISSION_ADMIN:
        verified_roles.add("manager")
    if not verified_roles.intersection({"sales", "handler", "manager"}):
        raise DomainError("当前角色没有预订单作废申请权限", code="PREORDER_VOID_FORBIDDEN", status=403)
    # Keep legacy orders without a CRM reference operable, while validating
    # every explicit customer reference against the order/CRM source of truth.
    order = authorized_orders(request).get(order_no=order_no)
    payload = inherit_order_customer(payload, request, order, required=False)
    review = submit_preorder_void_review(
        order_no,
        payload.get("reason"),
        actor_roles=verified_roles,
        **actor(request),
    )
    review = ContractReview.objects.prefetch_related("levels__tasks").get(pk=review.pk)
    return JsonResponse({"ok": True, "item": serialize_contract_review(review)})


@api_endpoint(["POST"])
def contract_sign(request, order_no):
    require_business_roles(request, "sales", "handler", "manager")
    order = authorized_orders(request).get(order_no=order_no)
    payload = inherit_order_customer(body(request), request, order, required=True)
    sign_contract(order_no, payload, **actor(request))
    return JsonResponse({"ok": True, "item": serialize_contract(_contract(order_no))})


@api_endpoint(["POST"])
def contract_void(request, order_no):
    payload = body(request)
    verified_roles = configured_business_roles(request)
    if get_request_app_permission(request) == APP_PERMISSION_ADMIN:
        verified_roles.add("manager")
    if not verified_roles.intersection({"sales", "handler", "manager"}):
        raise DomainError("当前角色没有合同作废申请权限", code="CONTRACT_VOID_FORBIDDEN", status=403)
    # Void requests only change workflow state. Preserve compatibility with
    # historical orders that predate CRM binding, but never trust an explicit
    # browser-supplied customer identity without CRM verification.
    order = authorized_orders(request).get(order_no=order_no)
    payload = inherit_order_customer(payload, request, order, required=False)
    review = submit_void_review(
        order_no,
        payload.get("reason"),
        actor_roles=verified_roles,
        **actor(request),
    )
    review = ContractReview.objects.prefetch_related("levels__tasks").get(pk=review.pk)
    return JsonResponse({"ok": True, "item": serialize_contract_review(review)})


@api_endpoint(["POST"])
def approval_decision(request, task_id):
    payload = body(request)
    review = decide_approval_task(
        task_id,
        str(payload.get("decision") or ""),
        str(payload.get("note") or ""),
        **actor(request),
        **_approval_authority(request),
    )
    review = ContractReview.objects.prefetch_related("levels__tasks").get(pk=review.pk)
    return JsonResponse({"ok": True, "item": serialize_contract_review(review)})


@api_endpoint(["POST"])
def approval_level_add(request, review_id):
    authority = _approval_authority(request)
    payload = body(request)
    assignees = payload.get("assignees") if isinstance(payload.get("assignees"), list) else []
    try:
        _departments, employees, _revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        raise DomainError(str(exc), code="AUTH_ORG_UNAVAILABLE", status=exc.status_code) from exc
    employee_names = {
        str(item.get("userId") or item.get("id") or ""): str(item.get("rawName") or item.get("name") or "")
        for item in employees if isinstance(item, dict)
    }
    if not assignees:
        raise DomainError("追加审批必须选择审批人员", code="APPROVAL_ASSIGNEE_REQUIRED")
    for assignee in assignees:
        assignee_id = str(assignee.get("id") or "") if isinstance(assignee, dict) else ""
        if not assignee_id or assignee_id not in employee_names:
            raise DomainError("追加审批人员不存在、已离职或账号已停用", code="INVALID_APPROVAL_ASSIGNEE")
        assignee["name"] = employee_names[assignee_id] or str(assignee.get("name") or assignee_id)
    review = add_approval_level(
        review_id,
        payload,
        actor_id=actor(request)["actor_id"],
        **authority,
    )
    review = ContractReview.objects.prefetch_related("levels__tasks").get(pk=review.pk)
    return JsonResponse({"ok": True, "item": serialize_contract_review(review)}, status=201)
