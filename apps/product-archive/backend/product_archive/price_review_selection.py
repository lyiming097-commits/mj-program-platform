"""Explicit row submission into the current stage's review list."""
from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from .models import ProductArchivePriceModification, ProductArchivePriceSubmission, ProductArchiveProduct
from .price_modifications import PRICE_KEYS, _can_edit_keys, _error, _permissions, modification_payload, price_revision, price_source_changed
from .price_workflow import STAGES, can_operate


@csrf_exempt
def price_review_submit(request, pk):
    from . import views
    if request.method != "POST":
        return _error("请求方法不支持", 405)
    data = views.parse_body(request)
    if not isinstance(data, dict) or (not {"stage", "revision", "productRevision"}.issubset(data) or set(data) - {"stage", "revision", "productRevision", "action"}):
        return _error("请选择要加入提交汇总的产品")
    action = data.get("action", "include")
    if action not in ("include", "exclude"):
        return _error("提交汇总操作无效")
    stage = data["stage"]
    if not isinstance(stage, str) or stage not in STAGES:
        return _error("价格阶段无效")
    if not can_operate(request, stage):
        return _error("没有该价格阶段的操作权限", 403)
    with transaction.atomic():
        product = ProductArchiveProduct.objects.select_for_update().filter(pk=pk, deleted_at__isnull=True).first()
        if product is None:
            return _error("产品不存在或已移入回收站", 404)
        denied = views.require_product_managed_domain_access(request, item=product)
        if denied is not None:
            return denied
        query = ProductArchivePriceModification.objects.filter(product=product) if stage == "modification" else ProductArchivePriceSubmission.objects.filter(product=product, stage=stage)
        row = query.select_for_update().first()
        if data["revision"] != (views.item_revision(row) if row else "") or data["productRevision"] != views.item_revision(product):
            return _error("价格或备注已变化，请重新加载核对后再提交", 409)
        active = row is not None and (stage != "modification" or row.status != "published")
        changes = row.price_info if active else {}
        permissions = _permissions(request, product)
        if not _can_edit_keys(permissions, changes) or not any(_can_edit_keys(permissions, [key]) for key in PRICE_KEYS):
            return _error("没有全部变动价格字段的编辑权限", 403)
        if action == "exclude":
            if not active:
                return _error("该产品已不在提交汇总中，请重新加载", 409)
            if row.review_ready:
                row.review_ready = False
                row.save(update_fields=["review_ready", "updated_at"])
                views.record_archive_mutation(request, "product", product, f"移出{STAGES[stage]}提交汇总",
                    before={"reviewReady": True}, after={"reviewReady": False})
            result = {"ok": True, "reviewReady": False}
            if stage == "modification":
                result["modification"] = modification_payload(request, product, row)
            return JsonResponse(result)
        if stage == "modification":
            receiving_rows = ProductArchivePriceSubmission.objects.select_for_update().filter(product=product).order_by("stage")
            if any(not _can_edit_keys(permissions, target.price_info) for target in receiving_rows):
                return _error("没有全部下级已保存价格字段的编辑权限", 403)
        if active and price_source_changed(product, row.base_revision):
            return _error("请先编辑，核对最新正式价格并保存后再提交", 409)
        if active and row.review_ready:
            return JsonResponse({"ok": True, "reviewReady": True})
        if stage == "modification":
            if row is None:
                row = ProductArchivePriceModification(product=product)
            if not active:
                row.price_info, row.remarks = {}, {}
            row.status = "draft"
            row.updated_by = views.request_user_id(request)
        elif row is None:
            row = ProductArchivePriceSubmission(product=product, stage=stage, source="direct", draft_revision="",
                submitted_by=views.request_user_id(request), submitted_by_name=str(getattr(request, "auth_user_name", "") or "")[:128])
        row.base_revision = price_revision(product)
        row.review_ready = True
        row.save()
        views.record_archive_mutation(request, "product", product, f"提交{STAGES[stage]}提交汇总",
            before={"reviewReady": False}, after={"reviewReady": True, "priceInfo": row.price_info, "remarks": row.remarks})
        result = {"ok": True, "reviewReady": True}
        if stage == "modification":
            result["modification"] = modification_payload(request, product, row)
        return JsonResponse(result)
