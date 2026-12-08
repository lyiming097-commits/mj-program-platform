"""Source identity is serialized with the material writer; product presentation stays separate."""
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from ..audit.services import log
from ..bom.product_archive_client import ProductArchiveClientError
from ..catalogs.models import CatalogProduct, Item, ProductSeries
from ..material_sync.models import MaterialSyncBinding
from ..material_sync.writer import locked_state as identity_lock, SERVICE_ACTOR
from ..shared.services import touch
from .models import ProductSyncBinding, ProductSyncState

DEFAULTS = {"自制设备": "make", "自制家具": "make", "合作设备": "buy", "合作家具": "buy", "教室线材": "buy"}


def locked_state():
    ProductSyncState.objects.get_or_create(source="product-archive")
    return ProductSyncState.objects.select_for_update().get(pk="product-archive")


def validate_envelope(row):
    try:
        ident, updated = int(row["id"]), parse_datetime(row["updatedAt"])
        if isinstance(row["id"], bool) or not 0 < ident <= 9223372036854775807 or updated is None or timezone.is_naive(updated):
            raise ValueError()
        if not isinstance(row["revision"], str) or len(row["revision"]) != 64 or not isinstance(row["deleted"], bool) or not isinstance(row["active"], bool):
            raise ValueError()
        return ident, updated
    except (KeyError, TypeError, ValueError):
        raise ProductArchiveClientError("产品来源 ID、修订或状态无效", code="PRODUCT_ARCHIVE_INVALID_RESPONSE") from None


def _problem(row, item):
    for key, maximum in (("code",128),("name",255),("model",500),("brand",100),("unit",32)):
        value = row.get(key)
        if not isinstance(value, str) or len(value) > maximum or (key in {"name", "unit"} and not value.strip()):
            return "INVALID_SOURCE_PRODUCT", "产品名称、编码、型号、品牌或单位无效或超出采购字段长度"
    path = row.get("categoryPath")
    if not isinstance(path, list) or not path or any(not isinstance(c, dict) or type(c.get("id")) is not int or c["id"] <= 0 or not isinstance(c.get("name"), str) or not c["name"].strip() or c.get("level") != index for index, c in enumerate(path, 1)):
        return "INVALID_PRODUCT_CATEGORY", "产品缺少有效的稳定分类路径，请在产品档案补齐分类"
    if len(path) < 2:
        return "MISSING_PRODUCT_SERIES", "产品缺少二级分类，无法关联采购系列"
    code, unit = row["code"].strip(), row["unit"].strip()
    if item and (item.unit != unit or (item.code and item.code != code)):
        return "PRODUCT_IDENTITY_CHANGED", "已绑定产品的编码或单位发生变化，需人工核对身份"
    if code:
        others = Item.objects.filter(code=code)
        if item:
            others = others.exclude(pk=item.pk)
        if others.exclude(unit=unit).exists() or (item and others.exists()):
            return "PRODUCT_IDENTITY_CONFLICT", "产品编码已被其他采购身份或不同单位占用，不能自动合并"
    return None


def _apply(row, ident, updated):
    binding = ProductSyncBinding.objects.select_for_update(of=("self",)).select_related("catalog_product__series").filter(pk=ident).first()
    if binding and updated < binding.observed_at:
        return "unchanged"
    if binding and binding.observed_revision == row["revision"] and binding.status in {"ready", "deleted"} and binding.source_snapshot == row:
        # Reconcile existing level-two bindings even when the source revision
        # has not changed. Deleted products keep their historical association.
        series = binding.catalog_product.series if binding.catalog_product_id else None
        path = row.get("categoryPath") or []
        if binding.status == "deleted" or (len(path) >= 3 and isinstance(path[2], dict) and series
                and series.source_category_level == 3 and series.source_category_id == path[2].get("id")) or (len(path) == 2 and series is None):
            return "unchanged"
    if binding is None:
        binding = ProductSyncBinding(source_product_id=ident)
    item = Item.objects.select_for_update().filter(pk=binding.item_id).first() if binding.item_id else None
    binding.observed_revision, binding.observed_at = row["revision"], updated
    binding.source_snapshot, binding.synced_at = row, timezone.now()
    binding.deleted, binding.obsolete = row["deleted"], not row["active"]
    binding.error_code = binding.error_message = ""
    if row["deleted"]:
        # Never disable shared BOM materials because a product was removed.
        if binding.catalog_product_id:
            CatalogProduct.objects.filter(pk=binding.catalog_product_id).update(enabled=False)
        if item and not MaterialSyncBinding.objects.filter(item=item).exists():
            item.enabled = False
            touch(item, SERVICE_ACTOR)
        binding.status, binding.applied_revision = "deleted", row["revision"]
        binding.save()
        return "deleted"
    problem = _problem(row, item)
    if not problem and item is None and row["code"].strip():
        item = Item.objects.select_for_update().filter(code=row["code"].strip(), unit=row["unit"].strip()).first()
        if item and (item.origin == "procurement_manual" or ProductSyncBinding.objects.filter(item=item).exclude(pk=ident).exists()):
            problem = "PRODUCT_SOURCE_CONFLICT", "采购身份为手工物料或已绑定其他产品，不能自动覆盖"
    if problem:
        binding.status, (binding.error_code, binding.error_message) = "blocked", problem
        binding.save()
        return "blocked"
    category = row["categoryPath"][2] if len(row["categoryPath"]) >= 3 else None
    if category and not ProductSeries.objects.filter(source_category_id=category["id"]).exists() and ProductSeries.objects.filter(code=f"PA-CATEGORY-{category['id']}").exists():
        binding.status, binding.error_code = "blocked", "PRODUCT_SERIES_CONFLICT"
        binding.error_message = "来源分类对应的采购系列编号已被手工系列占用，请核对分类绑定"
        binding.save()
        return "blocked"
    series = None
    if category:
        series, _ = ProductSeries.objects.get_or_create(source_category_id=category["id"], defaults={"code": f"PA-CATEGORY-{category['id']}", "name": category["name"], "source_category_level": 3, "created_by_user_id": SERVICE_ACTOR.user_id})
        if series.name != category["name"] or series.source_category_level != 3:
            series.name, series.source_category_level = category["name"], 3
            touch(series, SERVICE_ACTOR)
    catalog = binding.catalog_product or CatalogProduct(created_by_user_id=SERVICE_ACTOR.user_id)
    catalog.name, catalog.series, catalog.enabled = row["name"].strip(), series, True
    catalog.save()
    created = item is None
    shared = item is not None and MaterialSyncBinding.objects.filter(item=item).exists()
    if created:
        item = Item(kind="finished", origin="product_archive", created_by_user_id=SERVICE_ACTOR.user_id)
    item.source_product_id = ident
    item.catalog_product, item.series = catalog, series
    if not shared:
        for key in ("code", "name", "model", "brand", "unit"):
            setattr(item, key, row[key].strip())
        item.default_supply = DEFAULTS.get(row["categoryPath"][0]["name"], "pending")
        item.enabled = True  # Obsolescence is a product confirmation, not an item disable.
    item.save() if created else touch(item, SERVICE_ACTOR)
    binding.item, binding.catalog_product = item, catalog
    binding.status, binding.applied_revision = "ready", row["revision"]
    binding.save()
    log(SERVICE_ACTOR, item, "product_sync_created" if created else "product_sync_updated", {"sourceProductId": ident, "revision": row["revision"], "sharedMaterial": shared})
    return "created" if created else "updated"


@transaction.atomic
def apply_products(rows):
    identity_lock()
    envelopes = [(row, *validate_envelope(row)) for row in rows]
    counts = {k: 0 for k in ("created", "updated", "unchanged", "deleted", "blocked")}
    for row, ident, updated in sorted(envelopes, key=lambda value: value[1]):
        counts[_apply(row, ident, updated)] += 1
    return counts
