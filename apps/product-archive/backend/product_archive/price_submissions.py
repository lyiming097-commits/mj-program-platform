"""Submit the latest saved workspace without changing formal prices."""
from copy import deepcopy
from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from .models import ProductArchivePriceModification, ProductArchivePriceSubmission, ProductArchiveProduct
from .price_modifications import PRICE_KEYS, _can_edit_keys, _error, _permissions, price_source_changed
from .price_releases import _domain_access, _snapshot, _visible_product
from .price_notifications import enqueue_stage_notification
from .price_handoffs import handoff_conflict


def candidates(request, products, drafts, submissions):
    from . import views
    result = []
    for product in products:
        draft, previous = drafts.get(product.pk), submissions.get(product.pk)
        if not draft or draft.status == "published" or not draft.review_ready:
            continue
        permissions = _permissions(request, product)
        if not _can_edit_keys(permissions, set(draft.price_info) | set(previous.price_info if previous else {})):
            continue
        # Unchanged selected products still require at least one editable price field.
        if not any(_can_edit_keys(permissions, [key]) for key in PRICE_KEYS):
            continue
        result.append({
            **_visible_product(request, product.product_domain, _snapshot(product, draft.price_info, draft.remarks)),
            "revision": views.item_revision(draft), "productRevision": views.item_revision(product),
            "submissionRevision": views.item_revision(previous) if previous else "",
            "sourceChanged": price_source_changed(product, draft.base_revision),
            "reviewReady": True,
        })
    return result


@csrf_exempt
def price_submission_list(request):
    from . import views
    if request.method not in {"GET", "POST"}:
        return _error("请求方法不支持", 405)
    payload = views.parse_body(request) if request.method == "POST" else request.GET
    if request.method == "POST" and not isinstance(payload, dict):
        return _error("请求数据格式错误")
    from .price_workflow import can_operate
    if not can_operate(request, "modification"):
        return _error("没有价格修改的操作权限", 403)
    domain = payload.get("productDomain", "")
    denied = _domain_access(request, domain)
    if denied is not None:
        return denied
    with transaction.atomic():
        products_qs = ProductArchiveProduct.objects.filter(product_domain=domain, deleted_at__isnull=True).order_by("pk")
        products = list(products_qs.select_for_update() if request.method == "POST" else products_qs)
        drafts_qs = ProductArchivePriceModification.objects.filter(product__in=products).order_by("product_id")
        drafts = {row.product_id: row for row in (drafts_qs.select_for_update() if request.method == "POST" else drafts_qs)}
        submissions_qs = ProductArchivePriceSubmission.objects.filter(product__in=products).order_by("product_id", "stage")
        submission_rows = list(submissions_qs.select_for_update() if request.method == "POST" else submissions_qs)
        submissions = {row.product_id: row for row in submission_rows}
        items = candidates(request, products, drafts, submissions)
        if request.method == "GET":
            return JsonResponse({"ok": True, "items": items, "productDomain": domain})
        entries = payload.get("items")
        if set(payload) != {"productDomain", "items"} or not isinstance(entries, list) or not entries or len(entries) > 10000:
            return _error("请先核对发版提交内容")
        expected = {}
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) != {"productId", "revision", "productRevision", "submissionRevision"} or type(entry["productId"]) is not int or entry["productId"] in expected:
                return _error("发版提交数据无效")
            expected[entry["productId"]] = entry
        if set(expected) != {item["productId"] for item in items}:
            return _error("待提交修改已变化，请重新加载核对", 409)
        for item in items:
            if item["sourceChanged"] or any(expected[item["productId"]][key] != item[key] for key in ("revision", "productRevision", "submissionRevision")):
                return _error("价格或提交内容已变化，请重新加载核对", 409)
        products_by_id = {product.pk: product for product in products}
        for target in submission_rows:
            if target.product_id in expected:
                conflict = handoff_conflict(products_by_id[target.product_id], target, drafts[target.product_id].price_info, drafts[target.product_id].remarks)
                if conflict is not None:
                    return conflict
        for product in products:
            if product.pk not in expected:
                continue
            draft = drafts[product.pk]
            before = {"priceInfo": submissions[product.pk].price_info, "remarks": submissions[product.pk].remarks} if product.pk in submissions else {}
            draft.review_ready = False
            draft.save(update_fields=["review_ready", "updated_at"])
            ProductArchivePriceSubmission.objects.update_or_create(product=product, stage="validation", defaults={
                "source": "upstream", "locally_edited": False, "review_ready": True,
                "price_info": deepcopy(draft.price_info), "draft_price_info": deepcopy(draft.price_info),
                "remarks": deepcopy(draft.remarks), "draft_remarks": deepcopy(draft.remarks),
                "base_revision": draft.base_revision,
                "draft_revision": views.item_revision(draft), "submitted_by": views.request_user_id(request),
                "submitted_by_name": str(getattr(request, "auth_user_name", "") or "")[:128],
            })
            ProductArchivePriceSubmission.objects.filter(product=product, stage="approval").delete()
            views.record_archive_mutation(request, "product", product, "价格修改提交校验", before=before, after={"priceInfo": draft.price_info, "remarks": draft.remarks})
        enqueue_stage_notification(request, "validation", len(items))
        return JsonResponse({"ok": True, "submittedCount": len(items)})
