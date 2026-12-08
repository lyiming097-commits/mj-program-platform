"""Read-only overview of the same product requirements shown on Mall cards."""

from .api_utils import ApiError, api_view, method, ok, require_permission
from .dev_management_source import DevManagementRequirementError, request_requirement_json
from .models import Product


# Bound the internal GET URL; never issue a request for each individual product.
PRODUCT_BATCH_SIZE = 150
CATEGORY_SOURCE_ID = "product-category-proposals"


@api_view
def product_requirement_scope_options(request):
    method(request, "GET")
    require_permission(request, "mall.menu")
    try:
        taxonomy = request_requirement_json(request, path="taxonomy")
    except DevManagementRequirementError as exc:
        raise ApiError(str(exc), exc.status, exc.code) from exc
    if not isinstance(taxonomy, dict) or not isinstance(taxonomy.get("taxonomy"), list):
        raise ApiError("产品分类返回格式错误，请重试", 502, "INVALID_REQUIREMENT_RESPONSE")
    fourth_supported = "levelFour" in (taxonomy.get("productScopeLevels") or [])
    if request.GET.get("scopeCapabilities") == "1":
        response = ok({"fourthLevelProposals": fourth_supported})
        response["Cache-Control"] = "private, no-store"
        return response
    products = list(Product.objects.filter(is_deleted=False, product_archive_id__gt=0)
                    .order_by("name", "id").values("product_archive_id", "name", "model"))
    response = ok({"taxonomy": taxonomy["taxonomy"], "products": products, **({"fourthLevelProposals": True} if fourth_supported else {})})
    response["Cache-Control"] = "private, no-store"
    return response


@api_view
def product_requirement_overview(request):
    method(request, "GET")
    user = require_permission(request, "mall.menu")
    scope = request.GET.get("scope", "all")
    if scope not in {"all", "mine"}:
        raise ApiError("提议范围无效", 422, "INVALID_REQUIREMENT_SCOPE")

    products = {
        item["product_archive_id"]: item
        for item in Product.objects.filter(
            is_deleted=False, product_archive_id__gt=0,
        ).order_by("product_archive_id").values(
            "id", "product_archive_id", "name", "model",
        )
    }
    product_ids = list(products)
    records = {}
    for offset in range(0, len(product_ids), PRODUCT_BATCH_SIZE):
        batch = product_ids[offset:offset + PRODUCT_BATCH_SIZE]
        try:
            result = request_requirement_json(request, query={
                "sourceId": "product-overview",
                "productArchiveIds": ",".join(map(str, batch)),
                "scope": scope,
            })
        except DevManagementRequirementError as exc:
            # A failed batch must not look like a complete, smaller result set.
            raise ApiError(str(exc), exc.status, exc.code) from exc
        if not isinstance(result, dict) or not isinstance(result.get("items"), list):
            raise ApiError("产品提议返回格式错误，请重试", 502, "INVALID_REQUIREMENT_RESPONSE")
        for record in result["items"]:
            product_id = record.get("productArchiveId")
            if product_id not in batch or not record.get("requirementId"):
                continue
            if scope == "mine" and str(record.get("createdByUserId")) != user.auth_user_id:
                continue
            if scope == "all" and record.get("stage") == "已驳回":
                continue
            product = products[product_id]
            records[record["requirementId"]] = {
                **record,
                "sourceId": f"product-card:archive-product:{product_id}",
                "mallProductId": product["id"],
                "mallProductName": product["name"],
                "mallProductModel": product["model"],
            }
    try:
        categories = request_requirement_json(request, query={"sourceId": CATEGORY_SOURCE_ID, "scope": scope})
    except DevManagementRequirementError as exc:
        raise ApiError(str(exc), exc.status, exc.code) from exc
    if not isinstance(categories, dict) or not isinstance(categories.get("items"), list):
        raise ApiError("产品提议返回格式错误，请重试", 502, "INVALID_REQUIREMENT_RESPONSE")
    for record in categories["items"]:
        if record.get("productScopeLevel") not in {"productDomain", "categoryA", "categoryB", "levelFour"} or not record.get("requirementId"):
            continue
        if scope == "mine" and str(record.get("createdByUserId")) != user.auth_user_id:
            continue
        if scope == "all" and record.get("stage") == "已驳回":
            continue
        product = record.get("product") or {}
        records[record["requirementId"]] = {
            **record, "sourceId": CATEGORY_SOURCE_ID,
            "mallProductName": " / ".join(str(product.get(key) or "") for key in ("productDomain", "categoryA", "categoryB", "levelFour") if product.get(key)),
            "mallProductModel": "", "mallProductId": None,
        }
    items = sorted(records.values(), key=lambda item: (
        item.get("createdAt") or "", item["requirementId"],
    ), reverse=True)
    response = ok({"items": items, "total": len(items)})
    response["Cache-Control"] = "private, no-store"
    return response
