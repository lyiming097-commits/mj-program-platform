"""Review all latest submissions and publish them together in one transaction."""
from copy import deepcopy
import math

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from .models import ProductArchivePriceModification, ProductArchivePriceRelease, ProductArchivePriceSubmission, ProductArchiveProduct
from .price_modifications import PRICE_KEYS, _can_edit_keys, _error, _number, _permissions, _same, price_revision, price_source_changed
from .price_notifications import enqueue_release_notification
from .price_calculation import with_calculated_product_auto_prices
from .price_compatibility import canonical_legacy_prices, canonical_price_snapshot


def _domain_access(request, domain):
    from . import views
    if not isinstance(domain, str) or not domain.strip() or len(domain) > 128:
        return _error("请选择一个产品域")
    return views.require_product_managed_domain_access(request, payload={"productDomain": domain})


def _snapshot(product, changes, remarks=None):
    from . import views
    payload = product.payload or {}
    original = canonical_legacy_prices((product.payload or {}).get("priceInfo"),
                                       product_domain=product.product_domain, strict=True)
    before = {key: deepcopy(original.get(key, "")) for key in (*PRICE_KEYS, "bomLink", "costDescription")}
    return {
        "productId": product.pk, "productDomain": product.product_domain, "name": product.name, "model": product.model,
        "kingdeeCode": product.kingdee_code, "shortName": product.short_name,
        "levelTwo": product.level_two, "category": product.category, "levelFour": product.level_four, "lifecycle": product.lifecycle or product.status,
        "imageThumb": views.product_image_variant_url(product, "cover", "thumbnail"),
        "imageTone": payload.get("imageTone", ""), "customFields": deepcopy(payload.get("customFields") or {}),
        "before": before, "after": {**before, **deepcopy(changes)}, "changedKeys": list(changes), "remarks": deepcopy(remarks or {}),
    }


def _visible_product(request, domain, snapshot):
    from . import views
    snapshot = canonical_price_snapshot(snapshot, product_domain=domain)
    # Derive authorized display values before hiding their source fields.
    for side in ("before", "after"):
        snapshot[side] = with_calculated_product_auto_prices(snapshot[side], product_domain=domain)
    permissions = views.effective_product_field_permissions(request, domain)
    visible = lambda key: views.field_permission_is_visible(permissions, key)
    result = views.apply_product_field_permissions_to_payload(deepcopy(snapshot), permissions)
    for key in ("name", "shortName", "model", "kingdeeCode", "levelTwo", "category", "levelFour", "lifecycle"):
        if not visible(key):
            result[key] = ""
    if not visible("imageData"):
        result.pop("imageThumb", None)
        result.pop("imageTone", None)
    for side in ("before", "after"):
        result[side] = {key: value for key, value in snapshot[side].items() if visible(f"priceInfo.{key}")}
    result["changedKeys"] = [key for key in snapshot["changedKeys"] if visible(f"priceInfo.{key}")]
    return result


def _summary(release):
    return {
        "id": release.pk, "version": f"V{release.pk:04d}", "productDomain": release.product_domain,
        "publishedBy": release.published_by, "publishedByName": release.published_by_name,
        "publishedAt": release.published_at.isoformat(), "productCount": len(release.products),
    }


def _submissions(products, *, lock=False):
    rows = ProductArchivePriceSubmission.objects.filter(product__in=products, stage="approval", review_ready=True).order_by("product_id")
    if lock:
        rows = rows.select_for_update()
    return {row.product_id: row for row in rows}


def price_release_pending(request):
    from . import views
    if request.method != "GET":
        return _error("请求方法不支持", 405)
    from .price_workflow import queue_response
    return queue_response(request, "approval")


@csrf_exempt
def price_release_list(request):
    from . import views
    if request.method not in {"GET", "POST"}:
        return _error("请求方法不支持", 405)
    payload = views.parse_body(request) if request.method == "POST" else request.GET
    if not isinstance(payload, dict) and request.method == "POST":
        return _error("请求数据格式错误")
    if request.method == "GET":
        domain = payload.get("productDomain", "")
        denied = _domain_access(request, domain)
        if denied is not None:
            return denied
        try:
            page = max(1, int(request.GET.get("page", 1)))
        except (ValueError, TypeError):
            return _error("页码无效")
        rows = ProductArchivePriceRelease.objects.filter(product_domain=domain)
        total = rows.count()
        page = min(page, max(1, math.ceil(total / 20)))
        return JsonResponse({"ok": True, "items": [_summary(row) for row in rows[(page - 1) * 20:page * 20]], "total": total, "page": page, "totalPages": max(1, math.ceil(total / 20))})
    from .price_workflow import can_operate, accessible_products
    if not can_operate(request, "approval"):
        return _error("没有价格审核的操作权限", 403)
    entries = payload.get("items")
    if set(payload) != {"items"} or not isinstance(entries, list) or not entries or len(entries) > 10000:
        return _error("请先核验待发布修改")
    expected = {}
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"productId", "revision", "productRevision", "priceInfo"} or type(entry["productId"]) is not int or entry["productId"] in expected:
            return _error("待核验产品数据无效")
        prices = entry["priceInfo"]
        if not isinstance(prices, dict) or set(prices) - set(PRICE_KEYS):
            return _error("只能核验可编辑的价格及系数字段")
        try:
            expected[entry["productId"]] = {**entry, "priceInfo": {key: _number(value) for key, value in prices.items()}}
        except ValueError as exc:
            return _error(str(exc))
    with transaction.atomic():
        # All writers take product locks first, then workspace, then submission.
        products = list(ProductArchiveProduct.objects.select_for_update().filter(deleted_at__isnull=True).order_by("pk"))
        drafts = {row.product_id: row for row in ProductArchivePriceModification.objects.select_for_update().filter(product__in=products).order_by("product_id")}
        products = accessible_products(request, products)
        submissions = {pk: row for pk, row in _submissions(products, lock=True).items() if row.stage == "approval"}
        if set(expected) != set(submissions):
            return _error("待核验内容已变化，请重新加载核验", 409)
        selected = [product for product in products if product.pk in submissions]
        changes = {}
        grouped = {}
        for product in selected:
            submitted, entry = submissions[product.pk], expected[product.pk]
            denied = _domain_access(request, product.product_domain)
            if denied is not None:
                return denied
            if entry["revision"] != views.item_revision(submitted) or entry["productRevision"] != views.item_revision(product) or price_source_changed(product, submitted.base_revision):
                return _error("价格或提交内容已变化，请重新加载核验", 409)
            current = (product.payload or {}).get("priceInfo") or {}
            merged = {**submitted.price_info, **entry["priceInfo"]}
            if set(merged) - set(PRICE_KEYS):
                return _error("待核验内容含不支持的价格字段")
            if not _can_edit_keys(_permissions(request, product), merged) or not any(_can_edit_keys(_permissions(request, product), [key]) for key in PRICE_KEYS):
                return _error("没有相应价格字段的编辑权限", 403)
            try:
                merged = {key: _number(value) for key, value in merged.items()}
            except ValueError as exc:
                return _error(str(exc))
            changes[product.pk] = {key: value for key, value in merged.items() if not _same(current.get(key), value)}
            if changes[product.pk]:
                grouped.setdefault(product.product_domain, []).append(_snapshot(product, changes[product.pk], submitted.remarks))
        releases = {domain: ProductArchivePriceRelease.objects.create(
            product_domain=domain, published_by=views.request_user_id(request),
            published_by_name=str(getattr(request, "auth_user_name", "") or "")[:128], products=snapshots,
        ) for domain, snapshots in grouped.items()}
        for product in selected:
            submitted, draft = submissions[product.pk], drafts.get(product.pk)
            original = canonical_legacy_prices((product.payload or {}).get("priceInfo"),
                                               product_domain=product.product_domain, strict=True)
            before = views.unfiltered_product_payload(product)
            updated = deepcopy(product.payload or {})
            updated["priceInfo"] = {**original, **changes[product.pk]}
            for key in views.PRODUCT_AUTO_PRICE_FIELD_KEYS:
                updated["priceInfo"].pop(key.split(".")[-1], None)
            if changes[product.pk]:
                product.payload = updated
                product.save(update_fields=["payload", "updated_at"])
            after = views.unfiltered_product_payload(product)
            release = releases.get(product.product_domain)
            if changes[product.pk]:
                views.record_product_bom_price_change(request, product, before, after, change_note=f"价格版本 V{release.pk:04d} 经价格审核确认发布")
            views.record_archive_mutation(request, "product", product, "发版核验发布", before=before, after={**after, "priceStageRemarks": submitted.remarks})
            if draft:
                remaining = {}
                if draft.status != "published" and views.item_revision(draft) != submitted.draft_revision:
                    for key in PRICE_KEYS:
                        latest = draft.price_info.get(key, original.get(key, ""))
                        submitted_value = submitted.draft_price_info.get(key, original.get(key, ""))
                        if not _same(latest, submitted_value) and not _same(latest, updated["priceInfo"].get(key)):
                            remaining[key] = latest
                draft.remarks = deepcopy(draft.remarks) if draft.status != "published" and draft.remarks != submitted.draft_remarks else {}
                draft.price_info, draft.base_revision = remaining, price_revision(product)
                draft.status, draft.published_by, draft.published_at = ("draft" if remaining or draft.remarks or draft.review_ready else "published"), views.request_user_id(request), timezone.now()
                draft.updated_by = views.request_user_id(request)
                draft.save()
            submitted.delete()
        summaries = [_summary(release) for release in releases.values()]
        published_count = sum(bool(value) for value in changes.values())
        enqueue_release_notification(request, published_count, len(summaries))
        return JsonResponse({"ok": True, "release": summaries[0] if summaries else None, "releases": summaries, "publishedCount": published_count})


def price_release_detail(request, pk):
    if request.method != "GET":
        return _error("请求方法不支持", 405)
    release = ProductArchivePriceRelease.objects.filter(pk=pk).first()
    if release is None:
        return _error("价格版本不存在", 404)
    denied = _domain_access(request, release.product_domain)
    if denied is not None:
        return denied
    return JsonResponse({"ok": True, "release": {**_summary(release), "products": [_visible_product(request, release.product_domain, snapshot) for snapshot in release.products]}})
