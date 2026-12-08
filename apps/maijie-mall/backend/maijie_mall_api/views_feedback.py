from .api_utils import ApiError, api_view, body, clean_text, method, ok, require_permission
from .dev_management_source import DevManagementRequirementError, request_requirement_json


@api_view
def product_feedback_title_sequence(request):
    method(request, "POST")
    require_permission(request, "mall.menu")
    payload = body(request)
    scope = {key: payload[key] for key in ("productArchiveId", "productScopeLevel", "productDomain", "categoryA", "categoryB", "levelFour") if key in payload}
    if not payload.get("productScopeLevel") or payload["productScopeLevel"] == "product":
        try:
            scope["productArchiveId"] = int(payload.get("productArchiveId"))
        except (TypeError, ValueError) as exc:
            raise ApiError("请选择具体产品", 422, "INVALID_PRODUCT_ARCHIVE_ID") from exc
        if scope["productArchiveId"] <= 0:
            raise ApiError("请选择具体产品", 422, "INVALID_PRODUCT_ARCHIVE_ID")
    title_prefix = clean_text(payload.get("titlePrefix"), 255)
    if not title_prefix:
        raise ApiError("需求名称前缀不能为空", 422, "INVALID_FEEDBACK_TITLE_PREFIX")
    try:
        result = request_requirement_json(
            request,
            path="title-sequence",
            method="POST",
            payload={
                **scope,
                "titlePrefix": title_prefix,
            },
        )
    except DevManagementRequirementError as exc:
        raise ApiError(str(exc), exc.status, exc.code) from exc
    response = ok(result)
    response["Cache-Control"] = "private, no-store"
    return response
