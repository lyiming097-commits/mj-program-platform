from __future__ import annotations

from .api_utils import ApiError, api_view, body, method, ok, require_permission
from .dev_management_source import DevManagementRequirementError, request_requirement_image, request_requirement_json


def _category_scope(request):
    fields = ("productDomain", "categoryA", "categoryB", "levelFour")
    level = request.GET.get("productScopeLevel")
    if level is None and not any(field in request.GET for field in fields):
        return None
    if (level not in fields or request.GET.get("sourceId") != "product-category-proposals"
            or request.GET.get("productArchiveIds")):
        raise ApiError("产品系列提议范围无效", 422, "INVALID_REQUIREMENT_PRODUCT_SCOPE")
    scope = {"productScopeLevel": level}
    for index, field in enumerate(fields):
        value = str(request.GET.get(field) or "").strip()
        required = index <= fields.index(level)
        if len(value) > 255 or bool(value) != required:
            raise ApiError("请选择完整的产品系列路径", 422, "INVALID_REQUIREMENT_PRODUCT_SCOPE")
        scope[field] = value
    return scope


def _filter_category_records(result, scope):
    if not isinstance(result, dict) or not isinstance(result.get("items"), list):
        raise ApiError("产品提议返回格式错误，请重试", 502, "INVALID_REQUIREMENT_RESPONSE")
    items = [item for item in result["items"] if (
        not item.get("productArchiveId")
        and item.get("productScopeLevel") == scope["productScopeLevel"]
        and all(str((item.get("product") or {}).get(key) or "") == scope[key]
                for key in ("productDomain", "categoryA", "categoryB", "levelFour"))
    )]
    return {**result, "items": items, "total": len(items)}


def _request(request, **kwargs):
    require_permission(request, "mall.menu")
    try:
        return request_requirement_json(request, **kwargs)
    except DevManagementRequirementError as exc:
        raise ApiError(str(exc), exc.status, exc.code) from exc


@api_view
def product_requirement_form_options(request):
    method(request, "GET")
    return ok(_request(request, path="form-options"))


@api_view
def product_requirements(request):
    method(request, "GET", "POST")
    if request.method == "GET":
        require_permission(request, "mall.menu")
        category_scope = _category_scope(request)
        result = _request(
            request,
            query={
                "sourceId": request.GET.get("sourceId"),
                "productArchiveIds": request.GET.get("productArchiveIds"),
                "scope": request.GET.get("scope") or "mine",
            },
        )
        if category_scope:
            result = _filter_category_records(result, category_scope)
        response = ok(result)
        response["Cache-Control"] = "private, no-store"
        return response

    payload = body(request)
    idempotency_key = str(payload.pop("idempotencyKey", "") or "").strip()
    if not idempotency_key:
        raise ApiError("缺少提交标识，请刷新后重试", 422, "IDEMPOTENCY_KEY_REQUIRED")
    # Older cached bundles may still send fields now owned by Product Development.
    for field in ("requirementType", "priority", "devYear", "devMonth", "ownerUserId", "owner"):
        payload.pop(field, None)
    return ok(_request(
        request,
        method="POST",
        payload=payload,
        idempotency_key=idempotency_key,
    ), status=201)


@api_view
def product_requirement_status_records(request):
    method(request, "POST")
    return ok(_request(request, path="status-records", method="POST", payload=body(request)))


@api_view
def product_requirement_detail(request, requirement_id):
    method(request, "GET", "DELETE")
    return ok(_request(
        request,
        path=str(requirement_id),
        method=request.method,
        query={
            "sourceId": request.GET.get("sourceId"),
            "productArchiveIds": request.GET.get("productArchiveIds"),
        },
    ))


@api_view
def product_requirement_attachments(request, requirement_id):
    method(request, "POST")
    content_type = str(request.META.get("CONTENT_TYPE") or "").strip()
    if not content_type.lower().startswith("multipart/form-data"):
        raise ApiError("附件请求格式无效", 422, "INVALID_ATTACHMENT_REQUEST")
    return ok(_request(
        request,
        path=f"{requirement_id}/attachments",
        method="POST",
        raw_body=request.body,
        content_type=content_type,
    ), status=201)


@api_view
def product_requirement_attachment_image(request, requirement_id, attachment_id):
    method(request, "GET")
    require_permission(request, "mall.menu")
    if not getattr(request, "auth_user_id", None):
        raise ApiError("登录已失效", 401, "UNAUTHORIZED")
    try:
        return request_requirement_image(
            request,
            path=f"{requirement_id}/attachments/{attachment_id}/image",
            query={
                "sourceId": request.GET.get("sourceId"),
                "productArchiveIds": request.GET.get("productArchiveIds"),
            },
        )
    except DevManagementRequirementError as exc:
        raise ApiError(str(exc), exc.status, exc.code) from exc


@api_view
def product_requirement_resubmit(request, requirement_id):
    method(request, "POST")
    content_type = str(request.META.get("CONTENT_TYPE") or "").strip()
    if not content_type.lower().startswith("multipart/form-data;"):
        raise ApiError("重提附件请求格式无效", 422, "INVALID_RESUBMISSION_REQUEST")
    try:
        content_length = int(request.META.get("CONTENT_LENGTH") or 0)
    except (ValueError, TypeError) as exc:
        raise ApiError("请求长度无效", 422, "INVALID_RESUBMISSION_REQUEST") from exc
    if content_length <= 0:
        raise ApiError("请求长度无效", 422, "INVALID_RESUBMISSION_REQUEST")
    if content_length > 200 * 1024 * 1024:
        raise ApiError("重提附件总量不能超过 200 MiB", 413, "MALL_RESUBMISSION_TOO_LARGE")

    def chunks():
        remaining = content_length
        while remaining:
            chunk = request.read(min(256 * 1024, remaining))
            if not chunk:
                raise DevManagementRequirementError("附件传输中断", 422, "INCOMPLETE_RESUBMISSION_REQUEST")
            remaining -= len(chunk)
            yield chunk

    return ok(_request(
        request,
        path=f"{requirement_id}/resubmit",
        method="POST",
        query={
            "sourceId": request.GET.get("sourceId"),
            "productArchiveIds": request.GET.get("productArchiveIds"),
        },
        raw_body=chunks(),
        content_type=content_type,
        content_length=content_length,
        timeout_seconds=100,
    ))
