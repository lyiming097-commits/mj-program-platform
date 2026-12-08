from django.db import transaction

from .api_utils import ApiError, api_view, audit, body, method, ok, require_permission
from .card_covers import CARD_COVER_SLOT, archive_gallery_slots, is_board_commodity
from .models import Product, ProductMedia
from .product_source import ProductSourceError, request_product_detail
from .serializers import product_summary_out


@api_view
def product_card_cover(request, product_id):
    method(request, "PUT")
    require_permission(request, "product.admin")
    product = Product.objects.select_related(
        "category", "category__parent", "category__parent__parent", "category__parent__parent__parent", "mall_catalog",
    ).filter(pk=product_id, is_deleted=False).first()
    if product is None:
        raise ApiError("商品不存在", 404, "NOT_FOUND")
    if not is_board_commodity(product):
        raise ApiError("仅教室板书系列商品支持设置卡片封面", 422, "CARD_COVER_NOT_SUPPORTED")
    payload = body(request)
    if "slot" not in payload:
        raise ApiError("请选择封面图片", 422, "INVALID_CARD_COVER_SLOT")
    slot = payload["slot"]
    if slot is not None and (not isinstance(slot, str) or not CARD_COVER_SLOT.fullmatch(slot)):
        raise ApiError("封面图片位置无效", 422, "INVALID_CARD_COVER_SLOT")
    images = None
    if slot is not None:
        try:
            detail = request_product_detail(product.product_archive_id, force_refresh=True)
        except ProductSourceError as exc:
            raise ApiError("暂时无法核对产品图片，请稍后重试", 502, "PRODUCT_DETAIL_UNAVAILABLE") from exc
        images = archive_gallery_slots(detail, product.product_archive_id)
        if slot not in images:
            raise ApiError("所选图片已不存在，请刷新商品图片后重试", 422, "CARD_COVER_IMAGE_MISSING")
    with transaction.atomic():
        # Lock only the mall product, so concurrent changes never replace a
        # different variant's preference or get lost in an archive bulk update.
        locked = Product.objects.select_for_update().get(pk=product.pk, is_deleted=False)
        before = {"card_cover_slot": locked.card_cover_slot}
        locked.card_cover_slot = slot
        locked.save(update_fields=["card_cover_slot"])
        if images is not None:
            # The detail gallery can be newer than the periodic catalog sync.
            # Refresh only this product's image snapshot from that verified read.
            ProductMedia.objects.filter(product=locked, type="image").delete()
            ProductMedia.objects.bulk_create([
                ProductMedia(product=locked, type="image", url=url, sort_order=index)
                for index, url in enumerate(images.values())
            ])
        audit(request, object_type="product", object_id=locked.pk, action="update",
              before=before, after={"card_cover_slot": slot},
              summary=f"{'设置' if slot else '恢复默认'}卡片封面 {product.name}")
    product.refresh_from_db()
    return ok(product_summary_out(product), "卡片封面已保存" if slot else "已恢复默认封面")
