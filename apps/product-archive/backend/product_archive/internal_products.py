"""Procurement-only, read-only full reconciliation with signed fixed-window pages."""
import hashlib
import json

from django.core import signing
from django.utils import timezone

from .internal_catalog import _json_response, _require_catalog_access, _product_is_active
from .internal_materials import _date
from .models import ProductArchiveCategory, ProductArchiveProduct

SALT = "product-archive.procurement-products.v1"


def product_catalog_products_sync(request):
    if request.method != "GET":
        return _json_response({"ok": False, "error": "Method not allowed"}, status=405)
    _, denied = _require_catalog_access(request, allowed_services=("procurement-management-backend",))
    if denied is not None:
        return denied
    try:
        if set(request.GET) - {"cursor", "syncUntil", "limit"} or any(len(request.GET.getlist(k)) != 1 for k in request.GET):
            raise ValueError()
        limit = int(request.GET.get("limit", "500"))
        if not 1 <= limit <= 500:
            raise ValueError()
        until = _date(request.GET["syncUntil"]) if request.GET.get("syncUntil") else None
        after = 0
        if request.GET.get("cursor"):
            cursor = signing.loads(request.GET["cursor"], salt=SALT, max_age=86400)
            cursor_until = _date(cursor["until"])
            if until is not None and until != cursor_until:
                raise ValueError()
            until, after = cursor_until, int(cursor["after"])
            if after < 0:
                raise ValueError()
        until = until or timezone.now()
        if until > timezone.now():
            raise ValueError()
    except (ValueError, TypeError, KeyError, signing.BadSignature):
        return _json_response({"ok": False, "code": "INVALID_PRODUCT_SYNC_QUERY", "error": "产品同步时间窗口或签名游标无效"}, status=400)
    categories = {c.pk: c for c in ProductArchiveCategory.objects.all()}
    rows = list(ProductArchiveProduct.objects.filter(pk__gt=after, updated_at__lte=until).order_by("pk")[:limit + 1])
    items = []
    for product in rows[:limit]:
        path, visited, node = [], set(), categories.get(product.category_node_id)
        revision_time = product.updated_at
        while node is not None and node.pk not in visited:
            visited.add(node.pk)
            path.insert(0, {"id": node.pk, "name": node.name, "level": node.level})
            revision_time = max(revision_time, node.updated_at)
            node = categories.get(node.parent_id)
        # Concurrent edits are picked up next full reconciliation, never treated as deletion.
        if revision_time > until:
            continue
        row = {"id": product.pk, "updatedAt": revision_time.isoformat(),
               "code": (product.kingdee_code or "").strip(), "name": product.name,
               "shortName": product.short_name, "model": product.model, "brand": product.brand,
               "unit": product.unit, "status": product.status, "lifecycle": product.lifecycle,
               "active": _product_is_active(product), "deleted": product.deleted_at is not None,
               "categoryPath": path}
        row["revision"] = hashlib.sha256(json.dumps(row, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        items.append(row)
    next_cursor = signing.dumps({"until": until.isoformat(), "after": rows[limit - 1].pk}, salt=SALT, compress=True) if len(rows) > limit else None
    response = _json_response({"ok": True, "syncUntil": until.isoformat(), "nextCursor": next_cursor, "items": items})
    response["Cache-Control"] = "private, no-store"
    return response
