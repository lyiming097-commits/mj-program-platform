"""Mall-owned card covers; archive galleries remain the source of images."""
import re
from urllib.parse import parse_qs, urlencode, urlsplit


CARD_COVER_SLOT = re.compile(r"^(?:cover|detail-[1-4]|other-[1-9]\d*)$")
BOARD_SERIES = "教室板书系列产品"


def is_board_commodity(product):
    info = product.commodity_info
    if not product.product_archive_id or not isinstance(info, dict) or not info.get("id"):
        return False
    category = product.category
    while category is not None:
        if str(category.name or "").strip() == BOARD_SERIES:
            return True
        category = category.parent
    return False


def image_slot(url, archive_id):
    parsed = urlsplit(str(url or ""))
    if parsed.path.rstrip("/") != f"/api/maijie-mall/product-archive-products/{archive_id}/image":
        return None
    slot = parse_qs(parsed.query).get("slot", ["cover"])[0]
    return slot if CARD_COVER_SLOT.fullmatch(slot) else None


def archive_gallery_slots(detail, archive_id):
    """Only archive-owned gallery slots are selectable; size images are excluded."""
    entries = [("cover", detail.get("imageThumb"))]
    for key, prefix in (("detailImageThumbs", "detail"), ("otherImageThumbs", "other")):
        entries.extend((f"{prefix}-{index + 1}", url) for index, url in enumerate(detail.get(key) or []))
    return {
        slot: f"/api/maijie-mall/product-archive-products/{archive_id}/image?{urlencode({'slot': slot})}"
        for slot, url in entries
        if url and CARD_COVER_SLOT.fullmatch(slot) and image_slot(url, archive_id) == slot
    }


def card_cover_fields(product, media):
    supported = is_board_commodity(product)
    slots = {}
    if supported:
        for row in media:
            if row.type == "image":
                slot = image_slot(row.url, product.product_archive_id)
                if slot:
                    slots.setdefault(slot, row.url)
    configured = product.card_cover_slot
    effective = None
    source = None
    if configured and configured in slots:
        effective, source = configured, "manual"
    elif len(slots) == 1:
        effective, source = next(iter(slots)), "single"
    elif "cover" in slots:
        effective, source = "cover", "archive"
    return {
        "card_cover_supported": supported,
        "card_cover_slot": configured,
        "card_cover_effective_slot": effective,
        "card_cover_source": source,
        "card_cover_image_url": slots.get(effective),
    }
