"""Nullable, exact-code price lookup for the mall's price completion workflow."""
import json
from decimal import Decimal, InvalidOperation

from django.core.exceptions import RequestDataTooBig
from django.views.decorators.csrf import csrf_exempt

from .internal_catalog import _json_response, _require_catalog_access
from .models import ProductArchiveProduct
from .price_calculation import with_calculated_product_auto_prices


PRICE_KEYS = {"a1_price": "a1Approved", "a0_price": "a0Auto", "bom_price": "bomPrice"}


def _optional_price(value):
    if value in (None, "") or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value))
        if not number.is_finite() or number < 0 or number > Decimal("9999999999.99"):
            return None
        return str(number.quantize(Decimal("0.01")))
    except (InvalidOperation, TypeError, ValueError):
        return None


@csrf_exempt
def product_price_lookup(request):
    if request.method != "POST":
        return _json_response({"ok": False, "error": "Method not allowed"}, status=405)
    _, denied = _require_catalog_access(request, allowed_services=("maijie-mall-backend",))
    if denied is not None:
        return denied
    try:
        raw = request.body
        if len(raw) > 128 * 1024:
            raise ValueError
        payload = json.loads(raw)
        codes = payload.get("kingdeeCodes") if isinstance(payload, dict) else None
        if not isinstance(codes, list) or not 1 <= len(codes) <= 200:
            raise ValueError
        if any(not isinstance(code, str) or not code.strip() or len(code.strip()) > 128 for code in codes):
            raise ValueError
        codes = list(dict.fromkeys(code.strip() for code in codes))
    except (ValueError, UnicodeDecodeError, RequestDataTooBig):
        return _json_response({"ok": False, "error": "kingdeeCodes must contain 1–200 nonempty codes (max 128 characters)"}, status=422)
    products = {product.kingdee_code: product for product in ProductArchiveProduct.objects.filter(
        deleted_at__isnull=True, kingdee_code__in=codes,
    ).only("id", "kingdee_code", "product_domain", "payload", "updated_at")}
    rows = []
    for code in codes:
        product = products.get(code)
        row = {"kingdee_code": code, "found": product is not None}
        if product is not None:
            payload = product.payload if isinstance(product.payload, dict) else {}
            raw_prices = payload.get("priceInfo")
            prices = with_calculated_product_auto_prices(raw_prices if isinstance(raw_prices, dict) else {}, product_domain=product.product_domain)
            row.update(
                product_archive_id=product.pk,
                archive_updated_at=product.updated_at.isoformat(),
                prices={field: _optional_price(prices.get(key)) for field, key in PRICE_KEYS.items()},
            )
        rows.append(row)
    response = _json_response({"ok": True, "schema_version": 1, "items": rows})
    response["Cache-Control"] = "private, no-store"
    return response
