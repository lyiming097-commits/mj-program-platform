"""CRM's versioned country snapshot. Auth remains the only master-data owner."""
import re
from datetime import timedelta

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

from ..models import CrmAdministrativeRegionSnapshot
from .region_directory import RegionDirectoryError, query_platform_regions

SOURCE = "auth-countries"


def validate_snapshot(row):
    items = row.items if row else None
    if (not row or not row.revision or not isinstance(items, list) or not items
            or any(not isinstance(item, dict) for item in items)):
        raise RegionDirectoryError("国家目录尚未就绪，请重新加载国家目录")
    codes = set()
    for item in items:
        code = item.get("code")
        if (not isinstance(code, str) or not re.fullmatch(r"[A-Z]{2}", code)
                or code in codes or code in {"CN", "HK", "MO", "TW"}
                or any(not isinstance(item.get(key), str) or not item[key]
                       for key in ("name", "englishName", "alpha3", "pinyin", "pinyinInitials"))):
            raise RegionDirectoryError("国家目录记录不完整")
        codes.add(code)
    return row


def get_country_snapshot():
    row = CrmAdministrativeRegionSnapshot.objects.filter(pk=SOURCE).first()
    if row and row.items and row.checked_at and row.checked_at > timezone.now() - timedelta(days=1):
        return validate_snapshot(row)
    with transaction.atomic():
        row, _ = CrmAdministrativeRegionSnapshot.objects.get_or_create(pk=SOURCE)
        row = CrmAdministrativeRegionSnapshot.objects.select_for_update().get(pk=SOURCE)
        if row.items and row.checked_at and row.checked_at > timezone.now() - timedelta(days=1):
            return validate_snapshot(row)
        previous = (row.items, row.revision, row.fetched_at)
        try:
            data = query_platform_regions({"ifRevision": row.revision} if row.revision else {}, countries=True)
            if data.get("notModified"):
                if data["revision"] != row.revision:
                    raise RegionDirectoryError("国家目录版本不一致")
            else:
                row.items, row.revision = data.get("items"), data["revision"]
                if not isinstance(row.items, list) or data.get("total") != len(row.items):
                    raise RegionDirectoryError("国家目录数量不完整")
                row.fetched_at = timezone.now()
            validate_snapshot(row)
            row.checked_at = timezone.now()
        except RegionDirectoryError:
            row.items, row.revision, row.fetched_at = previous
            validate_snapshot(row)  # No valid snapshot means fail closed.
            row.checked_at = timezone.now() - timedelta(days=1) + timedelta(minutes=5)
        row.save()
    return row


def bind_customer_country(item, update_fields=None):
    fields = {"address_scope", "country_code", "country_name", "country_revision",
              "province", "city", "district", "province_code", "city_code", "district_code", "region_revision"}
    if update_fields is not None and not fields.intersection(update_fields):
        return update_fields
    if item.address_scope not in {"domestic", "overseas"}:
        raise RegionDirectoryError("请选择国内或国外", status=400, code="INVALID_ADDRESS_SCOPE")
    changed = {"country_code", "country_name", "country_revision"}
    if item.address_scope == "overseas":
        code = str(item.country_code or "").strip().upper()
        if not code:
            raise RegionDirectoryError("请选择国家", status=400, code="INVALID_COUNTRY")
        snapshot = validate_snapshot(CrmAdministrativeRegionSnapshot.objects.filter(pk=SOURCE).first())
        country = next((row for row in snapshot.items if row["code"] == code), None)
        if country is None:
            raise RegionDirectoryError("请选择后台国家目录中的国家", status=400, code="INVALID_COUNTRY")
        item.country_code, item.country_name, item.country_revision = code, country["name"], snapshot.revision
        for field in ("province", "city", "district", "province_code", "city_code", "district_code", "region_revision"):
            setattr(item, field, "")
            changed.add(field)
        item.location = {}
        changed.add("location")
    else:
        item.country_code = item.country_name = item.country_revision = ""
    return set(update_fields) | changed if update_fields is not None else None


@require_GET
def crm_countries(request):
    from .views import _ensure_crm_access
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    row = get_country_snapshot()
    return JsonResponse({"items": row.items, "revision": row.revision, "source": "auth",
                         "total": len(row.items), "canEdit": False})
