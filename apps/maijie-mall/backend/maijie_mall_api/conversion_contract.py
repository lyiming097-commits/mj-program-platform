from __future__ import annotations

from decimal import Decimal

from django.db.models import Max
from django.utils import timezone

from .models import TempProductConversionRequest
from .temp_product_compat import effective_archive_parameters, image_urls
from .temp_product_fields import (
    measurement_text,
    normalize_optional_product_archive_ids,
    normalize_package_size,
)


SNAPSHOT_SCHEMA_VERSION = 2


def _decimal_text(value):
    if value is None:
        return None
    return format(Decimal(value), "f")


def _category_path(category):
    nodes = []
    current = category
    while current is not None:
        nodes.append({
            "mallCategoryId": current.id,
            "name": current.name,
            "sourceOrigin": current.source_origin,
        })
        current = current.parent
    return list(reversed(nodes))


def _catalog_path(catalog):
    nodes = []
    current = catalog
    while current is not None:
        nodes.append({
            "mallCatalogId": current.id,
            "code": current.code,
            "name": current.name,
        })
        current = current.parent
    return list(reversed(nodes))


def build_conversion_snapshot(item):
    media = [
        {"index": index, "sourceUrl": url}
        for index, url in enumerate(image_urls(item.image_url))
    ]
    category_path = _category_path(item.target_category)
    catalog_path = _catalog_path(item.target_mall_catalog)
    return {
        "schemaVersion": SNAPSHOT_SCHEMA_VERSION,
        "product": {
            "name": item.name,
            "fullName": item.full_name,
            "kingdeeCode": item.kingdee_code,
            "lifecycle": item.lifecycle,
            "packagingMethod": item.packaging_method,
            "configurationInfo": item.configuration_info,
            "packageSize": normalize_package_size(item.package_size),
            "grossWeight": measurement_text(item.gross_weight),
            "optionalProductIds": normalize_optional_product_archive_ids(
                item.optional_product_archive_ids,
                validate=False,
            ),
            "sku": item.sku,
            "model": item.model,
            "brand": item.brand,
            "legacyCategoryText": item.category,
            "unit": item.unit,
            "supplier": item.supplier,
            "purchaseCycle": item.purchase_cycle,
            "guidePrice": _decimal_text(item.guide_price),
            "costPrice": _decimal_text(item.cost_price),
            "tags": item.tags,
            "usageGuide": item.usage_guide,
            "description": item.description,
            "specs": item.specs,
            "archiveParameters": effective_archive_parameters(item.archive_parameters, item.specs),
            "internalRemark": item.internal_remark,
            "customizationConfig": item.customization_config,
            "attrs": item.attrs or [],
            "remark": item.remark,
        },
        "classification": {
            # These are Mall snapshot identifiers. Product Archive must map by
            # the path and must not interpret them as Product Archive primary keys.
            "targetCategory": {
                "mallCategoryId": item.target_category_id,
                "path": category_path,
                "names": [node["name"] for node in category_path],
            },
            "targetMallCatalog": {
                "mallCatalogId": item.target_mall_catalog_id,
                "path": catalog_path,
            },
        },
        "media": media,
    }


def create_conversion_request(item, user, note=""):
    latest_revision = (
        TempProductConversionRequest.objects.filter(temp_product=item)
        .aggregate(value=Max("revision"))["value"]
        or 0
    )
    submitted_at = item.conversion_requested_at or timezone.now()
    return TempProductConversionRequest.objects.create(
        temp_product=item,
        revision=latest_revision + 1,
        snapshot=build_conversion_snapshot(item),
        submission_note=str(note or ""),
        submitted_by=user,
        submitted_user_id=user.auth_user_id if user else "",
        submitted_user_name=user.name if user else "",
        submitted_at=submitted_at,
    )
