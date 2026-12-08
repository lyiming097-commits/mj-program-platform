"""Name-first catalogue selection and idempotent Excel temporary products."""

import hashlib
import json
import re
from decimal import Decimal

from .api_utils import ApiError, permission_codes
from .models import TempProduct


def identity_normalize(value):
    # Model punctuation is significant: A-01 must never become A01.
    return re.sub(r"\s+", " ", str(value or "").replace("\u3000", " ").strip()).casefold()


class ImportProductMatcher:
    def __init__(self, products, temp_products):
        self.indices = []
        for rows in (products, temp_products):
            names, models = {}, {}
            for product in rows:
                for name in {product.name, product.full_name}:
                    key = identity_normalize(name)
                    if key:
                        names.setdefault(key, {})[product.pk] = product
                model = identity_normalize(product.model)
                if model:
                    models.setdefault(model, {})[product.pk] = product
            self.indices.append((names, models))

    def match(self, name, model):
        name, model = identity_normalize(name), identity_normalize(model)
        for method, key, index in (("name", name, 0), ("model", model, 1)):
            if not key:
                continue
            # “定制” describes a custom build, not a model identity. Binding
            # unrelated names by it replaced a stand with renovation work.
            if method == "model" and key == "定制":
                continue
            for source, indices in zip(("product", "temp"), self.indices):
                candidates = list(indices[index].get(key, {}).values())
                if not candidates:
                    continue
                if method == "name" and len(candidates) > 1 and model:
                    narrowed = [row for row in candidates if identity_normalize(row.model) == model]
                    if narrowed:
                        candidates = narrowed
                # A non-unique name does not justify binding a different product
                # with the same model. Keep this row's Excel identity instead.
                return candidates, source, method
        return [], None, None


def _fingerprint_value(value):
    if isinstance(value, dict):
        return {key: _fingerprint_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_fingerprint_value(item) for item in value]
    if isinstance(value, str) and any(folder in value for folder in ("/products/temp/", "/solutions/customization/")):
        # Media URLs contain a fresh batch suffix on every upload; content
        # digests are stable and let the same embedded image reuse its product.
        return re.sub(r"([0-9a-f]{64})-[0-9a-f]{32}(?=\.)", r"\1", value)
    return value


def link_import_temp_products(items, user):
    """Called inside the import transaction, after all rows have been parsed.

    Generated temporary products are reused by their complete import identity,
    so repeated imports retain the Excel prices, parameters and missing cells.
    Quantities and classroom/quote adjustments belong to the scheme row.
    """
    from .views_workflow import _apply_temp

    existing = {
        row.import_fingerprint: row
        for row in TempProduct.objects.filter(created_by=user, converted=False)
        .exclude(conversion_status="converted").exclude(import_fingerprint="")
    }
    created, reused = [], 0
    can_create = None
    for row in items:
        snapshot = row["snapshot_json"]
        if not snapshot.get("import_unmatched"):
            continue
        metadata = snapshot["_excel_import"]
        image = snapshot.get("image_url") or ""
        parameters = snapshot.get("archive_parameters") or []
        payload = {
            "name": snapshot["name"], "full_name": snapshot.get("full_name") or "",
            "model": snapshot.get("model") or "", "brand": snapshot.get("brand") or "",
            "unit": snapshot.get("unit") or "台", "kingdee_code": snapshot.get("kingdee_code") or "",
            "archive_parameters": parameters,
            "specs": "\n".join(str(item.get("scheme") or "") for item in parameters),
            "image_url": json.dumps([image], ensure_ascii=False) if image else "[]",
            "cost_price": row.get("a1_unit_price"),
            "guide_price": row.get("actual_factory_unit_price")
            if row.get("actual_factory_unit_price") is not None else row.get("dealer_unit_price"),
        }
        identity = {
            **payload,
            "name": identity_normalize(payload["name"]),
            "full_name": identity_normalize(payload["full_name"]),
            "model": identity_normalize(payload["model"]),
            "recommended_price": row.get("dealer_unit_price"),
            "actual_price": row.get("actual_factory_unit_price"),
            "customization": snapshot.get("quote_customization"),
        }
        fingerprint = hashlib.sha256(json.dumps(
            _fingerprint_value(identity), ensure_ascii=False, sort_keys=True,
            separators=(",", ":"),
        ).encode()).hexdigest()
        temporary = existing.get(fingerprint)
        if temporary is None:
            if can_create is None:
                codes = set(permission_codes(user))
                can_create = "*" in codes or "temp_product.edit" in codes
            if not can_create:
                raise ApiError("无权创建临时产品，请联系管理员分配临时产品录入权限", 403, "FORBIDDEN")
            temporary = TempProduct(created_by=user)
            _apply_temp(temporary, payload)
            for field in ("cost_price", "guide_price"):
                value = getattr(temporary, field)
                if value is not None:
                    if value < 0:
                        raise ApiError(f"临时产品“{temporary.name}”的价格不能小于 0", 422, "VALIDATION_ERROR")
                    setattr(temporary, field, value.quantize(Decimal("0.01")))
            temporary.import_fingerprint = fingerprint
            temporary.full_clean()
            temporary.save()
            existing[fingerprint] = temporary
            created.append(temporary.id)
        else:
            reused += 1
        snapshot.update({
            "temp_product_id": temporary.id,
            "temp_product_type": temporary.product_type,
            "import_match_status": "temporary",
            "import_match_method": "temporary",
            "import_unmatched": False,
        })
        metadata.update({"matched": True, "auto_temp_product": True})
    return created, reused
