from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.db import transaction
from django.db.models import F, Max, OuterRef, Q, Subquery
from django.utils import timezone

from .models import (
    ProductArchiveBomPriceChange,
    ProductArchiveBomPriceChangeNote,
    ProductArchiveBomPriceReadState,
)


MONEY_QUANTUM = Decimal("0.01")
BOM_PRICE_CHANGE_NOTE_MAX_LENGTH = 1000


def _text(value):
    return "" if value is None else str(value).strip()


def _price_info(payload):
    if not isinstance(payload, dict):
        return {}
    value = payload.get("priceInfo")
    return value if isinstance(value, dict) else {}


def normalized_bom_price(payload):
    value = _price_info(payload).get("bomPrice")
    if value is None or isinstance(value, bool) or not _text(value):
        return Decimal("0.00")
    try:
        result = Decimal(_text(value).replace(",", "").replace("，", ""))
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not result.is_finite():
        return None
    return result.quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)


def normalized_bom_price_change_note(value):
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError("BOM价格变化说明必须是文本")
    result = value.strip()
    if len(result) > BOM_PRICE_CHANGE_NOTE_MAX_LENGTH:
        raise ValueError(f"BOM价格变化说明不能超过{BOM_PRICE_CHANGE_NOTE_MAX_LENGTH}个字")
    return result


def record_bom_price_change_note(
    change,
    content,
    *,
    created_by="",
    created_by_name="",
    required=True,
):
    normalized_content = normalized_bom_price_change_note(content)
    if not normalized_content:
        if required:
            raise ValueError("BOM价格变化说明不能为空")
        return None
    return ProductArchiveBomPriceChangeNote.objects.create(
        change=change,
        content=normalized_content,
        created_by=_text(created_by)[:128],
        created_by_name=_text(created_by_name)[:128],
    )


def record_bom_price_change(
    product,
    before_payload,
    after_payload,
    *,
    changed_by="",
    changed_by_name="",
    read_by_user_id="",
    change_note="",
):
    previous_price = normalized_bom_price(before_payload)
    current_price = normalized_bom_price(after_payload)
    if previous_price is None or current_price is None or previous_price == current_price:
        return None
    reader_user_id = _text(read_by_user_id)[:128]
    with transaction.atomic():
        change = ProductArchiveBomPriceChange.objects.create(
            product=product,
            previous_price=previous_price,
            current_price=current_price,
            delta_amount=current_price - previous_price,
            changed_by=_text(changed_by)[:128],
            changed_by_name=_text(changed_by_name)[:128],
        )
        record_bom_price_change_note(
            change,
            change_note,
            created_by=changed_by,
            created_by_name=changed_by_name,
            required=False,
        )
        if reader_user_id:
            ProductArchiveBomPriceReadState.objects.update_or_create(
                product=product,
                user_id=reader_user_id,
                defaults={
                    "last_read_change": change,
                    "read_at": timezone.now(),
                },
            )
    return change


def bom_price_change_note_to_dict(note):
    return {
        "id": note.pk,
        "content": note.content,
        "createdBy": note.created_by,
        "createdByName": note.created_by_name,
        "createdAt": note.created_at.isoformat() if note.created_at else "",
    }


def bom_price_change_to_dict(change):
    delta = change.delta_amount or Decimal("0")
    prefetched_notes = getattr(change, "_prefetched_objects_cache", {}).get("notes")
    notes = prefetched_notes if prefetched_notes is not None else change.notes.all()
    return {
        "id": change.pk,
        "previousPrice": format(change.previous_price, ".2f"),
        "currentPrice": format(change.current_price, ".2f"),
        "deltaAmount": format(abs(delta), ".2f"),
        "direction": "up" if delta > 0 else "down",
        "changedBy": change.changed_by,
        "changedByName": change.changed_by_name,
        "changedAt": change.created_at.isoformat() if change.created_at else "",
        "notes": [bom_price_change_note_to_dict(note) for note in notes],
    }


def empty_bom_price_change_summary():
    return {
        "hasHistory": False,
        "latestChangeId": None,
        "direction": "none",
        "deltaAmount": "",
        "unread": False,
        "changedAt": "",
    }


def bom_price_change_summary(change=None, last_read_change_id=None):
    if change is None:
        return empty_bom_price_change_summary()
    delta = change.delta_amount or Decimal("0")
    return {
        "hasHistory": True,
        "latestChangeId": change.pk,
        "direction": "up" if delta > 0 else "down",
        "deltaAmount": format(abs(delta), ".2f"),
        "unread": change.pk != last_read_change_id,
        "changedAt": change.created_at.isoformat() if change.created_at else "",
    }


def bom_price_change_summaries(product_ids, user_id):
    normalized_product_ids = set()
    for value in product_ids:
        try:
            product_id = int(value)
        except (TypeError, ValueError):
            continue
        if product_id > 0:
            normalized_product_ids.add(product_id)
    normalized_product_ids = sorted(normalized_product_ids)
    if not normalized_product_ids:
        return {}
    latest_rows = ProductArchiveBomPriceChange.objects.filter(
        product_id__in=normalized_product_ids,
    ).values("product_id").annotate(latest_change_id=Max("id"))
    latest_id_by_product = {
        row["product_id"]: row["latest_change_id"]
        for row in latest_rows
    }
    latest_changes = {
        change.pk: change
        for change in ProductArchiveBomPriceChange.objects.filter(
            pk__in=latest_id_by_product.values(),
        )
    }
    read_id_by_product = {
        row["product_id"]: row["last_read_change_id"]
        for row in ProductArchiveBomPriceReadState.objects.filter(
            product_id__in=normalized_product_ids,
            user_id=_text(user_id),
        ).values("product_id", "last_read_change_id")
    } if _text(user_id) else {}
    return {
        product_id: bom_price_change_summary(
            latest_changes.get(latest_id_by_product.get(product_id)),
            read_id_by_product.get(product_id),
        )
        for product_id in normalized_product_ids
    }


def filter_unread_bom_price_change_products(queryset, user_id):
    normalized_user_id = _text(user_id)
    if not normalized_user_id:
        return queryset.none()
    latest_change_id = ProductArchiveBomPriceChange.objects.filter(
        product_id=OuterRef("pk"),
    ).order_by("-id").values("pk")[:1]
    last_read_change_id = ProductArchiveBomPriceReadState.objects.filter(
        product_id=OuterRef("pk"),
        user_id=normalized_user_id,
    ).values("last_read_change_id")[:1]
    return queryset.annotate(
        _latest_bom_price_change_id=Subquery(latest_change_id),
        _last_read_bom_price_change_id=Subquery(last_read_change_id),
    ).filter(
        _latest_bom_price_change_id__isnull=False,
    ).filter(
        Q(_last_read_bom_price_change_id__isnull=True)
        | ~Q(_last_read_bom_price_change_id=F("_latest_bom_price_change_id")),
    )
