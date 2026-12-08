"""Auth-owned country master data, shared by settings and internal consumers."""
import re

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from ..models import CountryDirectory
from .internal_views import _administrative_region_payload


def directory_payload(if_revision=None, keyword=""):
    directory = CountryDirectory.objects.filter(is_current=True).first()
    items = directory.items if directory else None
    if (not isinstance(items, list) or not items or len(items) != directory.country_count
            or any(not isinstance(row, dict) or not isinstance(row.get("code"), str)
                   or not re.fullmatch(r"[A-Z]{2}", row["code"])
                   or row.get("code") in {"CN", "HK", "MO", "TW"}
                   or any(not isinstance(row.get(key), str) or not row[key]
                          for key in ("name", "englishName", "alpha3", "pinyin", "pinyinInitials"))
                   for row in items)
            or len({row["code"] for row in items}) != len(items)):
        return JsonResponse({"error": "国家目录尚未就绪", "code": "COUNTRY_DIRECTORY_UNAVAILABLE"}, status=503)
    if if_revision == directory.revision:
        return JsonResponse({"ok": True, "revision": directory.revision, "notModified": True})
    query = keyword.strip().casefold()
    compact = re.sub(r"[\s\-']", "", query)
    matches = [row for row in items if not query or any(query in row[key].casefold()
        for key in ("name", "englishName", "code", "alpha3")) or
        (compact and any(compact in row[key] for key in ("pinyin", "pinyinInitials")))]
    return JsonResponse({"ok": True, "revision": directory.revision, "source": directory.source,
                         "total": len(items), "items": matches})


@require_GET
def countries(request):
    keyword = request.GET.get("keyword", "")
    if len(keyword) > 128:
        return JsonResponse({"error": "搜索内容过长"}, status=400)
    return directory_payload(keyword=keyword)


@csrf_exempt
@require_POST
def internal_countries(request):
    payload, error = _administrative_region_payload(request)
    if error is not None:
        return error
    if "ifRevision" in payload and not isinstance(payload["ifRevision"], str):
        return JsonResponse({"error": "ifRevision must be a string"}, status=400)
    return directory_payload(if_revision=payload.get("ifRevision"))
