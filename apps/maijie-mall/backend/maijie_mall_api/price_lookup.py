"""One server-side source selection policy for imports and price completion."""
import json
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.utils.crypto import constant_time_compare, salted_hmac

from .models import FallbackMaterialPrice
from .product_source import ProductSourceError, _request_json


PRICE_FIELDS = ("a1_price", "a0_price", "bom_price")
# The fallback workbook's tax-inclusive cost is its BOM price.
FALLBACK_PRICE_FIELDS = {"a1_price": "a1_price", "a0_price": "a0_price", "bom_price": "tax_cost"}
ROW_FIELDS = {"a1_unit_price": "a1_price", "a0_unit_price": "a0_price", "bom_unit_price": "bom_price"}
SOURCE_KEY = "price_lookup_sources"


def signed_source(source, field, value):
    data = {**source, "field": field, "value": str(value)}
    data["signature"] = salted_hmac("mall.price-lookup-source", json.dumps(data, sort_keys=True)).hexdigest()
    return data


def source_label(item, field, value):
    snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
    sources = snapshot.get(SOURCE_KEY)
    source = sources.get(field) if isinstance(sources, dict) else None
    if not isinstance(source, dict) or value is None:
        return None
    data = {key: val for key, val in source.items() if key != "signature"}
    expected = salted_hmac("mall.price-lookup-source", json.dumps(data, sort_keys=True)).hexdigest()
    try:
        matches = Decimal(str(source.get("value"))) == value
    except (InvalidOperation, TypeError, ValueError):
        return None
    if (not matches or source.get("field") != field or source.get("kingdee_code") != item_kingdee_code(item)
            or not constant_time_compare(expected, str(source.get("signature", "")))):
        return None
    return {"product_archive": "产品档案", "fallback_library": "兜底库"}.get(source.get("type"))


def price_decimal(value):
    if value in (None, ""):
        return None
    try:
        amount = Decimal(str(value))
        if isinstance(value, bool) or not amount.is_finite() or not 0 <= amount <= Decimal("9999999999.99"):
            raise ValueError
        return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ProductSourceError("取价来源返回了无效金额") from exc


def lookup_prices(codes):
    codes = list(dict.fromkeys(str(code or "").strip() for code in codes if str(code or "").strip()))
    if any(len(code) > 128 for code in codes) or len(codes) > 20000:
        raise ProductSourceError("取价代码超出范围")
    results = {}
    for offset in range(0, len(codes), 200):
        batch = codes[offset:offset + 200]
        payload = _request_json("prices/lookup/", data={"kingdeeCodes": batch})
        rows = payload.get("items")
        if payload.get("schema_version") != 1 or not isinstance(rows, list):
            raise ProductSourceError("产品档案取价接口版本或响应无效")
        seen = set()
        for row in rows:
            if not isinstance(row, dict):
                raise ProductSourceError("产品档案取价返回无效记录")
            code = row.get("kingdee_code")
            if code not in batch or code in seen or not isinstance(row.get("found"), bool):
                raise ProductSourceError("产品档案取价代码不完整或重复")
            seen.add(code)
            if row["found"]:
                prices = row.get("prices")
                if not isinstance(prices, dict) or not all(key in prices for key in PRICE_FIELDS):
                    raise ProductSourceError("产品档案取价缺少价格字段")
                if not isinstance(row.get("product_archive_id"), int) or row["product_archive_id"] <= 0:
                    raise ProductSourceError("产品档案取价缺少产品身份")
                results[code] = {
                    "status": "archive", "prices": {key: price_decimal(prices[key]) for key in PRICE_FIELDS},
                    "conflicts": [], "source": {"type": "product_archive", "kingdee_code": code,
                    "product_archive_id": row["product_archive_id"], "archive_updated_at": row.get("archive_updated_at")},
                }
        if seen != set(batch):
            raise ProductSourceError("产品档案取价返回不完整，请重试")
    missing = set(codes) - set(results)
    for material in FallbackMaterialPrice.objects.filter(
        batch__is_active=True, is_deleted=False, kingdee_code__in=missing,
    ).select_related("batch") if missing else ():
        prices = {key: price_decimal(material.prices.get(source)) if source not in material.conflicts else None
                  for key, source in FALLBACK_PRICE_FIELDS.items()}
        results[material.kingdee_code] = {
            "status": "fallback", "prices": prices,
            "conflicts": [key for key, source in FALLBACK_PRICE_FIELDS.items() if source in material.conflicts],
            "source": {"type": "fallback_library", "kingdee_code": material.kingdee_code,
                       "batch_id": material.batch_id, "material_id": material.pk,
                       "material_revision": material.revision, "source_file": material.batch.source_file,
                       "source_sha256": material.batch.source_sha256, "sheet": material.batch.sheet_name,
                       "rows": material.source_rows},
        }
    return {code: results.get(code, {"status": "unmatched", "prices": {key: None for key in PRICE_FIELDS},
                                    "conflicts": [], "source": {"type": "unmatched", "kingdee_code": code}}) for code in codes}


def item_kingdee_code(item):
    snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
    return str((item.product.kingdee_code if item.product_id else "") or snapshot.get("kingdee_code") or "").strip()


def completion_values(item, result, *, admin):
    from .project_product_prices import price_values
    existing, _ = price_values(item, admin=admin)
    changes, sources = {}, {}
    for field, key in ROW_FIELDS.items():
        if field not in existing or existing[field] is not None:
            continue
        value = result["prices"].get(key)
        if value is not None:
            changes[field] = value
            sources[field] = signed_source(result["source"], field, value)
    return changes, sources
