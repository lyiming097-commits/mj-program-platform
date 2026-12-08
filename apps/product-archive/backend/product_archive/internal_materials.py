"""Read-only, resumable material replication for Procurement and Warehouse Management."""
from django.core import signing
from hashlib import sha256
from django.db.models import Q, Count, Max
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .internal_catalog import _json_response, _require_catalog_access
from .models import ProductArchiveBaseBomMaterial


CURSOR_SALT = "product-archive.procurement-materials.v1"
ALLOWED_SERVICES = ("procurement-management-backend", "warehouse-management-backend", "production-scheduling-backend")
FIELDS = ("id", "updated_at", "material_code", "material_name", "material_spec",
          "unit", "material_category", "supply_type", "material_status", "deleted_at")


def _date(value):
    parsed = parse_datetime(value)
    if parsed is None or timezone.is_naive(parsed):
        raise ValueError("A timezone-aware timestamp is required")
    return parsed


def product_catalog_materials(request):
    if request.method != "GET":
        return _json_response({"ok": False, "error": "Method not allowed"}, status=405)
    identity, denied = _require_catalog_access(request, allowed_services=ALLOWED_SERVICES)
    if denied is not None:
        return denied
    from . import bom_split
    if bom_split.external(request):
        return bom_split.relay(request, "/api/internal/material-catalog/materials/")
    warehouse = identity.get("serviceName") == "warehouse-management-backend"
    versioned = warehouse or identity.get("serviceName") == "production-scheduling-backend"
    facts = ProductArchiveBaseBomMaterial.objects.aggregate(count=Count("pk"), latest=Max("updated_at")) if versioned else None
    catalog_version = sha256(f"{facts['count']}:{facts['latest']}".encode()).hexdigest() if versioned else None
    try:
        if set(request.GET) - {"materialIds", "updatedSince", "syncUntil", "cursor", "limit"}:
            raise ValueError("Unknown query parameter")
        if any(len(request.GET.getlist(key)) != 1 for key in request.GET):
            raise ValueError("Repeated query parameter")
        limit = int(request.GET.get("limit", "500"))
        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        raw_ids = request.GET.get("materialIds", "")
        ids = []
        if raw_ids:
            parts = raw_ids.split(",")
            if len(parts) > 500 or any(not part.isdecimal() or not 0 < int(part) <= 9223372036854775807 for part in parts):
                raise ValueError("materialIds must contain 1–500 positive integer IDs")
            ids = sorted(set(map(int, parts)))
        since = _date(request.GET["updatedSince"]) if request.GET.get("updatedSince") else None
        until = _date(request.GET["syncUntil"]) if request.GET.get("syncUntil") else None
        scope = {"ids": ids, "since": since.isoformat() if since else None}
        after = None
        cursor_version = None
        if request.GET.get("cursor"):
            cursor = signing.loads(request.GET["cursor"], salt=CURSOR_SALT, max_age=86400)
            if cursor["scope"] != scope:
                raise ValueError("Cursor does not match the requested material scope")
            cursor_until = _date(cursor["until"])
            if until is not None and until != cursor_until:
                raise ValueError("Cursor does not match the requested time window")
            until = cursor_until
            after = (_date(cursor["after"][0]), int(cursor["after"][1]))
            cursor_version = cursor.get("catalogVersion")
        until = until or timezone.now()
        if until > timezone.now() or (since and since > until):
            raise ValueError("Invalid synchronization time window")
    except (ValueError, TypeError, KeyError, signing.BadSignature):
        return _json_response({"ok": False, "code": "INVALID_MATERIAL_QUERY",
                               "error": "物料同步参数、时间窗口或游标无效"}, status=400)
    if versioned and since is None and ((cursor_version is not None and cursor_version != catalog_version)
            or facts["latest"] and facts["latest"] > until):
        return _json_response({"ok": False, "code": "MATERIAL_CATALOG_CHANGED", "error": "物料目录在全量读取期间变化，请重新读取"}, status=409)
    query = ProductArchiveBaseBomMaterial.objects.filter(updated_at__lte=until)
    if ids:
        query = query.filter(pk__in=ids)
    if since:
        query = query.filter(updated_at__gte=since)
    if after:
        query = query.filter(Q(updated_at__gt=after[0]) | Q(updated_at=after[0], pk__gt=after[1]))
    fields = FIELDS + (("subject_level_one", "subject_level_two", "subject_level_three") if warehouse else ())
    rows = list(query.order_by("updated_at", "pk").values(*fields)[:limit + 1])
    page = rows[:limit]
    next_cursor = None
    if len(rows) > limit:
        last = page[-1]
        next_cursor = signing.dumps({"scope": scope, "until": until.isoformat(),
                                    "after": [last["updated_at"].isoformat(), last["id"]],
                                    **({"catalogVersion": catalog_version} if versioned else {})}, salt=CURSOR_SALT, compress=True)
    response = _json_response({"ok": True, "syncUntil": until.isoformat(), "nextCursor": next_cursor,
        **({"catalogVersion": catalog_version, "catalogCount": facts["count"]} if versioned else {}),
        "items": [{"id": row["id"], "updatedAt": row["updated_at"].isoformat(),
                   "materialCode": row["material_code"], "materialName": row["material_name"],
                   "materialSpec": row["material_spec"], "unit": row["unit"],
                   "materialCategory": row["material_category"], "supplyType": row["supply_type"],
                   "deleted": row["deleted_at"] is not None or row["material_status"] == "废弃",
                   **({"subjectLevelOne": row["subject_level_one"], "subjectLevelTwo": row["subject_level_two"],
                       "subjectLevelThree": row["subject_level_three"]} if warehouse else {})}
                  for row in page]})
    response["Cache-Control"] = "private, no-store"
    return response
