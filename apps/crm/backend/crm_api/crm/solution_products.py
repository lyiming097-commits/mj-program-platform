from __future__ import annotations

import hashlib
from decimal import Decimal, InvalidOperation


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _text(*values) -> str:
    for value in values:
        text = str(value or "").strip()
        if text:
            return text
    return ""


def _decimal(value) -> Decimal:
    try:
        return Decimal(str(value or 0))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0")


def _positive_int(value) -> int | None:
    try:
        result = int(value)
    except (TypeError, ValueError):
        return None
    return result if result > 0 else None


def _category_path_values(row: dict, snapshot: dict, product: dict) -> list[str]:
    raw_path = row.get("category_path") or product.get("category_path") or snapshot.get("category_path")
    path = [str(value or "").strip() for value in raw_path] if isinstance(raw_path, list) else []
    return [value for value in path if value]


def _category_values(snapshot: dict, product: dict, path: list[str]) -> tuple[str, str]:
    category_a = _text(
        snapshot.get("category_a"),
        snapshot.get("categoryA"),
        product.get("primary_category_name"),
        path[0] if path else "",
    )
    category_b = _text(
        snapshot.get("category_b"),
        snapshot.get("categoryB"),
        path[-1] if len(path) > 1 else "",
        product.get("category_name"),
    )
    return category_a, category_b


def normalize_solution_product(row: dict, *, opportunity_id="", solution=None) -> dict:
    row = _dict(row)
    snapshot = _dict(row.get("snapshot_json"))
    product = _dict(row.get("product"))
    solution = _dict(solution)

    archive_product_id = _positive_int(product.get("product_archive_id"))
    mall_product_id = _positive_int(row.get("product_id") or product.get("id"))
    product_name = _text(snapshot.get("name"), row.get("product_name"), product.get("name"), "未命名产品")
    product_abbr = _text(
        snapshot.get("abbr"),
        snapshot.get("short_name"),
        product.get("short_name"),
        product.get("name"),
    )
    brand = _text(snapshot.get("brand"), product.get("brand"))
    model = _text(snapshot.get("model"), product.get("model"))
    kingdee_code = _text(
        snapshot.get("kingdee_code"),
        snapshot.get("kingdeeCode"),
        product.get("kingdee_code"),
    )
    unit = _text(snapshot.get("unit"), product.get("unit"), "件")
    category_path = _category_path_values(row, snapshot, product)
    category_a, category_b = _category_values(snapshot, product, category_path)
    product_domain = _text(
        row.get("product_domain"),
        product.get("primary_category_name"),
        snapshot.get("primary_category_name"),
        category_path[0] if category_path else "",
        category_a,
        "未分类",
    )
    product_ownership = _text(row.get("product_ownership"), snapshot.get("product_ownership"))
    if product_ownership == "外购":
        product_ownership = "合作"
    elif product_ownership != "自有":
        product_ownership = "自有" if product_domain.startswith(("自制", "自有")) else "合作"

    if archive_product_id:
        product_key = f"archive:{archive_product_id}"
    elif mall_product_id:
        product_key = f"mall:{mall_product_id}"
    else:
        signature = "|".join((product_name, product_abbr, brand, model, kingdee_code, unit))
        product_key = f"snapshot:{hashlib.sha256(signature.encode('utf-8')).hexdigest()[:24]}"

    unit_quantity = _decimal(row.get("quantity"))
    effective_quantity = _decimal(row.get("effective_quantity"))
    if effective_quantity <= 0 and unit_quantity > 0:
        effective_quantity = unit_quantity
    unit_price = _decimal(row.get("unit_price"))
    salesperson_price = row.get("quote_unit_price")
    if salesperson_price in (None, ""):
        salesperson_price = row.get("actual_factory_unit_price")
    if salesperson_price in (None, ""):
        salesperson_price = row.get("dealer_unit_price")
    if salesperson_price in (None, ""):
        salesperson_price = row.get("unit_price")
    salesperson_price = _decimal(salesperson_price)
    quote_amount = row.get("quote_amount")
    discount = _decimal(row.get("discount"))
    if discount <= 0:
        discount = Decimal("1")
    lifecycle = _text(snapshot.get("lifecycle"), product.get("lifecycle"))
    status = _text(product.get("status"))

    return {
        "id": f"solution-item:{row.get('id')}",
        "solutionItemId": row.get("id"),
        "solutionId": solution.get("id") or row.get("solution_id"),
        "solutionName": _text(row.get("solution_name"), solution.get("name")),
        "opportunityId": str(opportunity_id or "").strip(),
        "productKey": product_key,
        "productId": archive_product_id,
        "mallProductId": mall_product_id,
        "label": product_name,
        "productName": product_name,
        "abbr": product_abbr,
        "productAbbr": product_abbr,
        "brand": brand,
        "model": model,
        "productModel": model,
        "kingdeeCode": kingdee_code,
        "categoryA": category_a,
        "categoryB": category_b,
        "categoryPath": category_path or [product_domain],
        "productDomain": product_domain,
        "categoryLevel1": category_path[0] if category_path else product_domain,
        "categoryLevel2": category_path[1] if len(category_path) > 1 else "",
        "categoryLevel3": category_path[2] if len(category_path) > 2 else "",
        "productOwnership": product_ownership,
        "quantityUnit": unit,
        "unit": unit,
        "unitPrice": float(unit_price),
        "salespersonPrice": float(salesperson_price),
        "quantity": float(effective_quantity),
        "unitQuantity": float(unit_quantity),
        "classroomCount": max(1, int(row.get("classroom_count") or 1)),
        "classroomType": _text(row.get("classroom_type"), "未分组"),
        "lineAmount": float(
            _decimal(quote_amount).quantize(Decimal("0.01"))
            if quote_amount not in (None, "")
            else (salesperson_price * effective_quantity * discount).quantize(Decimal("0.01"))
        ),
        "productThumb": _text(product.get("image_preview_url"), product.get("image_url")),
        "isEliminated": status == "inactive" or "淘汰" in lifecycle,
        "description": _text(snapshot.get("description"), product.get("description")),
        "remark": _text(row.get("remark")),
        "snapshot": snapshot,
    }


def normalize_solution_product_records(records) -> list[dict]:
    result = []
    for record in records or []:
        if not isinstance(record, dict):
            continue
        opportunity_id = str(record.get("opportunityId") or "").strip()
        solution = _dict(record.get("solution"))
        for row in record.get("products") or []:
            if isinstance(row, dict):
                result.append(normalize_solution_product(
                    row,
                    opportunity_id=opportunity_id,
                    solution=solution,
                ))
    return result


def solution_products_by_opportunity(records) -> dict[str, list[dict]]:
    result = {}
    for row in normalize_solution_product_records(records):
        result.setdefault(row["opportunityId"], []).append(row)
    return result
