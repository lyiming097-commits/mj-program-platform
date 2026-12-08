"""A1 is a separately granted cost field, independent of scheme editing."""

from decimal import Decimal, InvalidOperation

from .api_utils import ApiError, permission_codes


A1_PERMISSION = "solution.a1.edit"
A1_FIELDS = ("a1_unit_price", "cost_price")


def can_edit_a1(user):
    codes = set(permission_codes(user))
    return "*" in codes or A1_PERMISSION in codes


def forbidden_a1():
    raise ApiError("无 A1 核价权限，请联系商城管理员分配“A1 核价员”", 403, "A1_PRICE_FORBIDDEN")


def a1_number(value):
    if value in (None, ""):
        return None
    try:
        number = Decimal(str(value))
        if isinstance(value, bool) or not number.is_finite() or not 0 <= number <= Decimal("9999999999.99"):
            raise ValueError
        return number.quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ApiError("A1 单价格式无效，须为不小于 0 的金额", 422, "INVALID_A1_PRICE") from exc


def visible_temp_products(user, rows):
    from .models import TempProduct
    ids = {str((row.get("snapshot_json") or {}).get("temp_product_id") or "") for row in rows}
    ids = {int(value) for value in ids if value.isdigit()}
    if not ids:
        return {}
    query = TempProduct.objects.filter(pk__in=ids)
    codes = set(permission_codes(user))
    if not ("*" in codes or "product.admin" in codes):
        query = query.filter(created_by=user)
    return {str(item.pk): item for item in query}


def row_a1_values(row, *, product=None, temporary=None, previous=None, allowed=False, strict=False):
    from .solution_admin_prices import _identity
    previous = previous if previous is not None and _identity(previous) == _identity(row) else None
    if previous is not None:
        trusted = {field: a1_number(previous.get(field)) for field in A1_FIELDS}
    else:
        source = product or temporary
        cost = a1_number(getattr(source, "cost_price", None))
        a1 = a1_number(getattr(source, "a1_price", None))
        trusted = {"a1_unit_price": a1 if a1 is not None else cost, "cost_price": cost}
    if allowed:
        return {field: a1_number(row[field]) if field in row else trusted[field] for field in A1_FIELDS}
    if strict:
        for field in A1_FIELDS:
            if field in row and a1_number(row[field]) != trusted[field]:
                forbidden_a1()
    # Full-editor payloads carry displayed cost fields even for read-only
    # users. Preserve server snapshots; never trust submitted fallback costs.
    return trusted


def price_updates(payload):
    return [{"id": row.get("id"), "lineage_key": row.get("lineage_key"),
             **{field: row.get(field) for field in A1_FIELDS}}
            for row in payload.get("items", []) if isinstance(row, dict)]


def check_temp_a1(user, payload, previous=None):
    if "cost_price" not in payload:
        return
    value = a1_number(payload["cost_price"])
    if not can_edit_a1(user) and value != a1_number(getattr(previous, "cost_price", None)):
        forbidden_a1()
    payload["cost_price"] = value
