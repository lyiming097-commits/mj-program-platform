from __future__ import annotations

from .models import DevelopmentRequirement


SCOPE_PATH_FIELDS = {
    DevelopmentRequirement.SCOPE_PRODUCT_DOMAIN: ("product_domain_name",),
    DevelopmentRequirement.SCOPE_CATEGORY_A: (
        "product_domain_name",
        "product_category_a_name",
    ),
    DevelopmentRequirement.SCOPE_LEVEL_FOUR: (
        "product_domain_name", "product_category_a_name", "product_category_b_name", "product_level_four_name",
    ),
    DevelopmentRequirement.SCOPE_CATEGORY_B: (
        "product_domain_name",
        "product_category_a_name",
        "product_category_b_name",
    ),
}


def requirement_scope_identity(requirement) -> tuple:
    source = requirement.product_source or DevelopmentRequirement.PRODUCT_SOURCE_ARCHIVE
    level = requirement.product_scope_level or DevelopmentRequirement.SCOPE_PRODUCT
    if source == DevelopmentRequirement.PRODUCT_SOURCE_CUSTOM:
        return source, level, requirement.custom_scope_node_id
    if level == DevelopmentRequirement.SCOPE_PRODUCT:
        return source, level, requirement.product_archive_id
    return (source, level, *(getattr(requirement, field, "") for field in SCOPE_PATH_FIELDS[level]))


def product_identity(source) -> dict:
    branch = getattr(source, "branch", None)
    source = branch or source
    if isinstance(source, dict):
        custom_product = source.get("custom_product", source.get("customProduct"))
        custom_product_id = source.get("custom_product_id", source.get("customProductId"))
        if custom_product_id is None:
            custom_product_id = getattr(custom_product, "pk", None)
        return {
            "product_source": source.get("product_source", source.get("productSource")) or (
                "custom" if custom_product_id else "archive"
            ),
            "product_archive_id": source.get("product_archive_id", source.get("productArchiveId")),
            "custom_product_id": custom_product_id,
            "product_domain_name": source.get("product_domain_name", source.get("productDomain", "")),
            "product_category_a_name": source.get("product_category_a_name", source.get("categoryA", source.get("productCategoryA", ""))),
            "product_level_four_name": source.get("product_level_four_name", source.get("levelFour", "")),
            "product_category_b_name": source.get("product_category_b_name", source.get("categoryB", source.get("productCategoryB", ""))),
        }
    return {
        "product_source": getattr(source, "product_source", None) or (
            "custom" if getattr(source, "custom_product_id", None) else (
                "archive" if getattr(source, "product_archive_id", None) else None
            )
        ),
        "product_archive_id": getattr(source, "product_archive_id", None),
        "custom_product_id": getattr(source, "custom_product_id", None),
        "product_domain_name": getattr(source, "product_domain_name", ""),
        "product_category_a_name": getattr(source, "product_category_a_name", ""),
        "product_level_four_name": getattr(source, "product_level_four_name", ""),
        "product_category_b_name": getattr(source, "product_category_b_name", ""),
    }


def requirement_matches_product(requirement, source, *, context=None) -> bool:
    product = product_identity(source)
    if not product["product_archive_id"] and not product["custom_product_id"] and not any(
        str(product[field] or "").strip()
        for field in SCOPE_PATH_FIELDS[DevelopmentRequirement.SCOPE_CATEGORY_B]
    ):
        return False
    requirement_source = requirement.product_source or DevelopmentRequirement.PRODUCT_SOURCE_ARCHIVE
    if product["product_source"] != requirement_source:
        return False
    if requirement_source == DevelopmentRequirement.PRODUCT_SOURCE_CUSTOM:
        if not requirement.custom_scope_node_id or not product["custom_product_id"]:
            return False
        from ..catalogs.models import CustomProductNode

        custom_product = CustomProductNode.all_objects.filter(
            pk=product["custom_product_id"],
            kind=CustomProductNode.KIND_PRODUCT,
        ).first()
        if custom_product is None:
            return False
        return (
            custom_product.tree_id == requirement.custom_scope_node.tree_id
            and requirement.custom_scope_node_id in custom_product.path_ids
        )
    level = requirement.product_scope_level or DevelopmentRequirement.SCOPE_PRODUCT
    if level == DevelopmentRequirement.SCOPE_PRODUCT:
        return bool(requirement.product_archive_id) and (
            int(requirement.product_archive_id) == int(product["product_archive_id"] or 0)
        )
    from ..catalogs.archive_ownership import archive_ownership, current_product_identity
    product = current_product_identity(product, archive_ownership(context))
    return all(
        bool(getattr(requirement, field, ""))
        and getattr(requirement, field) == product[field]
        for field in SCOPE_PATH_FIELDS[level]
    )
