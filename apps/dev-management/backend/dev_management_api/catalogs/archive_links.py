"""Software products reference archive scopes; requirements retain their owners."""
import hashlib
import json

from django.db.models import Q

from ..access.permission_service import (
    get_request_catalog_product_ids, request_has_permission, scope_requirement_queryset,
)
from ..requirements.services import RequirementService
from ..shared.authentication import raw_request
from ..shared.exceptions import DomainError
from .models import CustomProductNode, CustomProductTree, SoftwareProductArchiveLink
from .product_archive_client import ProductCatalogError, fetch_product_catalog


LEVEL_FIELDS = {
    "productDomain": ("productDomain",),
    "categoryA": ("productDomain", "productCategoryA"),
    "categoryB": ("productDomain", "productCategoryA", "productCategoryB"),
    "product": ("productArchiveId",),
}
CATALOG_FIELDS = {"productDomain": "productDomain", "productCategoryA": "categoryA", "productCategoryB": "categoryB"}


def normalize_scope(value):
    level = value.get("productScopeLevel")
    if level not in LEVEL_FIELDS:
        raise DomainError("请选择有效的产品档案目录或产品", code="INVALID_ARCHIVE_LINK")
    result = {"productScopeLevel": level}
    for field in LEVEL_FIELDS[level]:
        raw = value.get(field)
        if field == "productArchiveId":
            try:
                raw = int(raw)
            except (ValueError, TypeError):
                raw = 0
            if raw <= 0:
                raise DomainError("请选择有效的产品档案产品", code="INVALID_ARCHIVE_LINK")
        else:
            raw = str(raw or "").strip()
            if not raw or len(raw) > 128:
                raise DomainError("请选择完整的产品档案目录", code="INVALID_ARCHIVE_LINK")
        result[field] = raw
    return result


def scope_key(scope):
    identity = normalize_scope(scope)
    return hashlib.sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def catalog_context(request, context):
    if "_archive_link_catalog" not in context:
        source = raw_request(request)
        can_read = request_has_permission(source, "directory.view")
        allowed = get_request_catalog_product_ids(source) if can_read else set()
        try:
            catalog = fetch_product_catalog(force_refresh=False, allowed_product_ids=allowed) if can_read else {"items": [], "taxonomy": []}
        except ProductCatalogError:
            catalog = None
        context["_archive_link_catalog"] = (allowed, catalog)
    return context["_archive_link_catalog"]


def matching_catalog_products(scope, catalog):
    if not catalog:
        return []
    if scope["productScopeLevel"] == "product":
        return [p for p in catalog["items"] if p["productArchiveId"] == scope["productArchiveId"]]
    return [p for p in catalog["items"] if all(p.get(CATALOG_FIELDS[f]) == scope[f] for f in LEVEL_FIELDS[scope["productScopeLevel"]])]


def visible_scope(scope, allowed, catalog):
    return allowed is None or (scope.get("productArchiveId") in allowed if scope["productScopeLevel"] == "product" else any(
        product.get("productArchiveId") in allowed for product in matching_catalog_products(scope, catalog)
    ))


def resolved_scope(scope, catalog):
    result = dict(scope)
    if catalog is None:
        return {**result, "available": None}
    products = matching_catalog_products(scope, catalog)
    if scope["productScopeLevel"] == "product":
        product = next(iter(products), None)
        if product:
            result.update(product=product["name"], productDomain=product["productDomain"], productCategoryA=product["categoryA"], productCategoryB=product["categoryB"])
        result["available"] = bool(product and product.get("isActive", True))
    else:
        result["available"] = any(all(row.get(CATALOG_FIELDS[f]) == scope[f] for f in LEVEL_FIELDS[scope["productScopeLevel"]]) for row in catalog.get("taxonomy", []))
    result["pathText"] = " / ".join(result.get(f, "") for f in ("productDomain", "productCategoryA", "productCategoryB", "product") if result.get(f))
    return result


def read_links(node, context):
    if node.kind != CustomProductNode.KIND_PRODUCT or node.tree.product_type != CustomProductTree.PRODUCT_TYPE_SOFTWARE:
        return []
    links = list(node.archive_links.all())
    if not links:
        return []
    request = context.get("request")
    if not request:
        return []
    allowed, catalog = catalog_context(request, context)
    return [resolved_scope(link.scope, catalog) for link in links if visible_scope(link.scope, allowed, catalog)]


def save_links(node, values, request):
    from ..requirements.archive_classification import software_links, reconcile_scopes
    if node.kind != CustomProductNode.KIND_PRODUCT or node.tree.product_type != CustomProductTree.PRODUCT_TYPE_SOFTWARE:
        raise DomainError("只有软件产品可以关联产品档案", code="ARCHIVE_LINK_SOFTWARE_PRODUCT_ONLY")
    if not request_has_permission(raw_request(request), "directory.view"):
        raise DomainError("没有产品档案目录读取权限", code="ARCHIVE_LINK_FORBIDDEN", status_code=403)
    existing = {link.scope_key: link for link in node.archive_links.all()}
    before_keys = set(software_links().values_list("scope_key", flat=True))
    allowed, catalog = catalog_context(request, {})
    requested = {}
    for value in values:
        scope = normalize_scope(value)
        key = scope_key(scope)
        if key in existing:
            requested[key] = existing[key].scope
            continue
        if catalog is None:
            raise DomainError("产品档案暂不可用，请重试", code="PRODUCT_ARCHIVE_UNAVAILABLE", status_code=503)
        scope = resolved_scope(scope, catalog)
        if not visible_scope(scope, allowed, catalog):
            raise DomainError("只能关联当前可见的产品档案范围", code="ARCHIVE_LINK_FORBIDDEN", status_code=403)
        if not scope["available"]:
            raise DomainError("关联的目录或产品已失效或停用，请重新选择", code="ARCHIVE_LINK_UNAVAILABLE", status_code=409)
        scope.pop("available", None)
        requested[key] = scope
    # Never erase associations outside the editor's visible archive scope.
    for key, link in existing.items():
        if not visible_scope(link.scope, allowed, catalog):
            requested[key] = link.scope
    node.archive_links.exclude(scope_key__in=requested).delete()
    SoftwareProductArchiveLink.objects.bulk_create([
        SoftwareProductArchiveLink(product=node, scope_key=key, scope=scope)
        for key, scope in requested.items() if key not in existing
    ])
    getattr(node, "_prefetched_objects_cache", {}).pop("archive_links", None)
    after_keys = set(software_links().values_list("scope_key", flat=True))
    changed_keys = before_keys ^ after_keys
    # Saving unchanged links (or another reference to the same scope) is not a
    # historical-data maintenance operation.
    affected = {**{key: link.scope for key, link in existing.items()}, **requested}
    reconcile_scopes([scope for key, scope in affected.items() if key in changed_keys], request)


def scope_query(scope):
    fields = {"productDomain": "product_domain_name", "productCategoryA": "product_category_a_name", "productCategoryB": "product_category_b_name", "productArchiveId": "product_archive_id"}
    return Q(product_source="archive", product_scope_level=scope["productScopeLevel"], **{
        fields[field]: scope[field] for field in LEVEL_FIELDS[scope["productScopeLevel"]]
    })


def requirement_matches(scope, item):
    if item.product_scope_level != scope["productScopeLevel"] or item.product_source != "archive":
        return False
    values = {"productDomain": item.product_domain_name, "productCategoryA": item.product_category_a_name, "productCategoryB": item.product_category_b_name, "productArchiveId": item.product_archive_id}
    return all(values[f] == scope[f] for f in LEVEL_FIELDS[scope["productScopeLevel"]])


def linked_requirements(tree, request):
    if tree.product_type != CustomProductTree.PRODUCT_TYPE_SOFTWARE:
        raise DomainError("只有软件产品树支持关联产品档案需求", code="ARCHIVE_LINK_SOFTWARE_PRODUCT_ONLY")
    if not request_has_permission(raw_request(request), "requirement.view"):
        raise DomainError("没有需求读取权限", code="ARCHIVE_LINK_FORBIDDEN", status_code=403)
    from ..requirements.archive_classification import software_links
    links = list(software_links().filter(product__tree=tree).select_related("product"))
    if links:
        allowed, catalog = catalog_context(request, {})
        links = [link for link in links if visible_scope(link.scope, allowed, catalog)]
    query = Q(pk__in=[])
    for link in links:
        query |= scope_query(link.scope)
    # Explicitly include rejected records so the archive-only stage filter works.
    from ..software_defects.services import SoftwareDefectService
    from ..access.permission_service import scope_software_defect_queryset
    hardware = scope_requirement_queryset(raw_request(request), RequirementService.queryset(include_rejected=True, product_context={"request": request}).filter(query))
    software = scope_software_defect_queryset(raw_request(request), SoftwareDefectService.queryset(product_context={"request": request}).filter(query))
    items = sorted([*hardware, *software], key=lambda item: (item.priority, item.pk, item._meta.model_name))
    return items, links
