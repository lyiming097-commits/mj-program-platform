import copy

from django.conf import settings
from django.db.models import Q
from django.views.decorators.csrf import csrf_exempt

from .api_utils import ApiError, api_view, body, current_user, method, ok, permission_codes, require_any_permission, require_permission
from .models import AppUser, Solution
from .solution_anomalies import (
    ANOMALY_LABELS, REVIEW_PERMISSION, EDIT_REVIEW_PERMISSION, REVOKE_REVIEW_PERMISSION,
    REVIEW_PERMISSIONS, ANOMALY_NOTE_PERMISSIONS, can_write_note_role,
    change_anomaly_review, solution_anomaly_output,
)
from .views_internal import InternalApiError, _internal_api_view, _success


def _query():
    return Solution.objects.filter(
        is_deleted=False, opportunity__is_deleted=False, version_no__gt=0,
    ).select_related("opportunity", "opportunity__owner", "anomaly_review").prefetch_related("items__product")


def _list(query, params):
    status = params.get("status", "pending")
    if status not in {"pending", "confirmed_normal", "invalidated", "revoked", "all"}:
        raise ApiError("异常审核状态无效", 422, "INVALID_STATUS")
    code = str(params.get("anomalyCode") or "").strip()
    if code and code not in ANOMALY_LABELS:
        raise ApiError("异常类型无效", 422, "INVALID_ANOMALY_CODE")
    keyword = str(params.get("q") or "").strip()[:200]
    if keyword:
        query = query.filter(
            Q(name__icontains=keyword) | Q(opportunity__name__icontains=keyword)
            | Q(opportunity__customer_name__icontains=keyword)
            | Q(opportunity__owner__name__icontains=keyword)
        )
    if params.get("projectId"):
        query = query.filter(opportunity_id=int(params["projectId"]))
    if params.get("solutionId"):
        query = query.filter(id=int(params["solutionId"]))
    if params.get("crmOpportunityId"):
        crm_id = str(params["crmOpportunityId"]).strip()
        query = query.filter(Q(opportunity__source_opportunity_id=crm_id) | Q(opportunity__linked_crm_opportunity_id=crm_id))
    if status in {"pending", "confirmed_normal"}:
        query = query.filter(is_current=True, review_status="approved")
    if status in {"confirmed_normal", "invalidated", "revoked"}:
        query = query.filter(anomaly_review__isnull=False)
    limit = min(max(int(params.get("limit", 25)), 1), 100)
    offset = max(int(params.get("offset", 0)), 0)
    items, total = [], 0
    for solution in query.order_by("-id").iterator(chunk_size=100):
        state = solution_anomaly_output(solution)
        if state["status"] in {"normal", "unavailable"}:
            continue
        # Historical notes may remain when current pricing rules find no
        # anomaly. Such records no longer require review in the pending queue.
        if status == "pending" and not state["canConfirm"]:
            continue
        # The pending queue includes current anomalies requiring a fresh
        # review after an earlier decision was invalidated or revoked. Keep
        # the original status so the UI can explain why review is needed.
        matches_pending = (
            status == "pending"
            and state["status"] in {"invalidated", "revoked"}
            and state["canConfirm"]
        )
        if status != "all" and state["status"] != status and not matches_pending:
            continue
        if code and code not in state["rawAnomalyCodes"]:
            continue
        if offset <= total < offset + limit:
            items.append(state)
        total += 1
    return {"items": items, "total": total, "limit": limit, "offset": offset}


def _get(query, solution_id):
    solution = query.filter(pk=solution_id).first()
    if not solution:
        raise ApiError("方案版本不存在或无权访问", 404, "NOT_FOUND")
    return solution


ACTION_PERMISSIONS = {"confirm": REVIEW_PERMISSION, "edit": EDIT_REVIEW_PERMISSION, "revoke": REVOKE_REVIEW_PERMISSION}


def _capabilities(result, user):
    codes = set(permission_codes(user))
    role_capabilities = {role: can_write_note_role(user, role, codes=codes) for role in ANOMALY_NOTE_PERMISSIONS}
    can_write = any(role_capabilities.values())
    for state in result.get("items", [result]):
        state["canWriteNoteRoles"] = role_capabilities.copy()
        for key in ("canConfirm", "canEdit"):
            state[key] = bool(state[key] and can_write)
        state["canRevoke"] = bool(state["canRevoke"] and (user.can_use_system_admin or "*" in codes or REVOKE_REVIEW_PERMISSION in codes))
    return result


@api_view
def solution_anomaly_reviews(request, solution_id=None, action=None):
    method(request, "POST" if action in ACTION_PERMISSIONS else "GET")
    user = current_user(request)
    can_review = user.can_use_system_admin or bool(set(REVIEW_PERMISSIONS) & set(permission_codes(user)))
    query = _query()
    if action in ACTION_PERMISSIONS:
        user = (require_permission(request, REVOKE_REVIEW_PERMISSION) if action == "revoke"
                else require_any_permission(request, REVIEW_PERMISSION, EDIT_REVIEW_PERMISSION, *ANOMALY_NOTE_PERMISSIONS.values()))
    elif not solution_id:
        user = require_any_permission(request, *REVIEW_PERMISSIONS)
    elif not can_review:
        require_permission(request, "opportunity.menu")
        from .views_sales import _crm_visible_solutions
        query = query.filter(pk__in=_crm_visible_solutions(request, user).values("id"))
    if not solution_id:
        result = _list(query, request.GET)
    else:
        solution = _get(query, solution_id)
        if action in ACTION_PERMISSIONS:
            result = change_anomaly_review(solution.id, body(request), action=action, reviewer=user, actor={
                "userId": getattr(request, "auth_actor_user_id", ""),
                "name": getattr(request, "auth_actor_name", ""),
            })
        else:
            result = solution_anomaly_output(solution, detail=True)
    response = ok(_capabilities(result, user))
    response["Cache-Control"] = "private, no-store"
    return response


def _delegated_reviewer(user_id, permission=None, note_role=None):
    if not isinstance(user_id, str) or not user_id.strip():
        raise ApiError("请提供审核人的平台 userId", 422, "REVIEWER_REQUIRED")
    user = AppUser.objects.filter(auth_user_id=user_id.strip(), status="active").first()
    if not user:
        raise ApiError("审核人在商城没有有效账号", 403, "REVIEWER_FORBIDDEN")
    # A service credential is not a live user session. Cached platform-admin
    # flags cannot grant authority to an arbitrary userId in a service payload.
    user = copy.copy(user)
    user.can_use_system_admin = False
    codes = set(permission_codes(user))
    allowed = "*" in codes or (permission in codes if permission else bool(codes.intersection(REVIEW_PERMISSIONS)))
    if not allowed:
        raise ApiError("审核人没有商城异常审核权限", 403, "REVIEWER_FORBIDDEN")
    if note_role is not None and not can_write_note_role(user, note_role):
        raise ApiError("无权填写该岗位的异常说明", 403, "NOTE_ROLE_FORBIDDEN")
    return user


def _internal_reviews(request, solution_id=None, action=None):
    try:
        writing = action in ACTION_PERMISSIONS
        method(request, "POST" if writing else "GET")
        payload = body(request) if writing else {}
        reviewer = _delegated_reviewer(
            payload.get("reviewerUserId") if writing else request.GET.get("userId"),
            REVOKE_REVIEW_PERMISSION if action == "revoke" else None,
            payload.get("noteRole", "") if writing and action != "revoke" else None,
        )
        query = _query()
        if not solution_id:
            data = _list(query, request.GET)
        else:
            solution = _get(query, solution_id)
            if writing:
                data = change_anomaly_review(
                    solution.id, {**payload, "requestKey": request.headers.get("Idempotency-Key", "")},
                    action=action, reviewer=reviewer, source_service=request.internal_service["serviceName"],
                )
            else:
                data = solution_anomaly_output(solution, detail=True)
        response = _success(request, _capabilities(data, reviewer))
        response["Cache-Control"] = "private, no-store"
        return response
    except ApiError as exc:
        raise InternalApiError(exc.message, exc.status, exc.code) from exc


@csrf_exempt
def internal_solution_anomaly_reviews(request, **kwargs):
    if not settings.SOLUTION_ANOMALY_REVIEW_SERVICES:
        from .views_internal import _failure, _trace_id
        return _failure("外部异常审核服务尚未授权", 403, "INTERNAL_SERVICE_FORBIDDEN", _trace_id(request))
    return _internal_api_view(
        _internal_reviews, allowed_services=settings.SOLUTION_ANOMALY_REVIEW_SERVICES,
    )(request, **kwargs)
