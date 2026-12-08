from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .region_directory import RegionDirectoryError, get_snapshot


@csrf_exempt
@require_http_methods(["GET", "POST"])
def crm_regions(request):
    from .views import _body, _crm_request_context, _ensure_crm_access, _ensure_crm_admin
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    refresh = request.method == "POST"
    if refresh:
        denied = _ensure_crm_admin(request)
        if denied is not None:
            return denied
        if _body(request) != {"refresh": True}:
            return JsonResponse({"error": "区域由后台管理统一提供，CRM 仅支持刷新快照"}, status=405)
    snapshot = get_snapshot(refresh=refresh)
    if request.GET.get("search") == "1":
        revision = request.GET.get("revision")
        if revision and revision != snapshot.revision:
            return JsonResponse({"error": "区域目录已更新，请重新加载", "code": "REGION_REVISION_CONFLICT",
                                 "revision": snapshot.revision}, status=409)
        level = request.GET.get("level", "")
        if level not in ("", "province", "city", "district"):
            raise RegionDirectoryError("区域层级不正确", status=400, code="INVALID_REGION")
        parent = request.GET.get("parentCode")
        if "city" in request.GET and "province" not in request.GET:
            raise RegionDirectoryError("按城市查询区县时必须提供省份", status=400, code="INVALID_REGION")
        # Names are resolved only within their supplied ancestor scope.
        if "province" in request.GET:
            province = snapshot.resolve(request.GET["province"], "province")
            if not province:
                raise RegionDirectoryError("省份不存在", status=404, code="REGION_NOT_FOUND")
            parent = province["code"]
            if "city" in request.GET:
                city = snapshot.resolve(request.GET["city"], "city", parent)
                if not city:
                    raise RegionDirectoryError("该省下不存在所选城市", status=404, code="REGION_NOT_FOUND")
                parent = city["code"]
            if request.GET.get("parentCode") and request.GET["parentCode"] != parent:
                raise RegionDirectoryError("上级区域与省市条件不一致", status=400, code="INVALID_REGION")
        if parent and parent not in snapshot.by_code:
            raise RegionDirectoryError("上级区域不存在", status=404, code="REGION_NOT_FOUND")
        keyword = request.GET.get("q", "").strip().casefold()
        compact = "".join(c for c in keyword if c not in " -'")
        rows = [row for row in snapshot.items if (not level or row["level"] == level)
                and (parent is None or row["parentCode"] == parent)
                and (not keyword or keyword in row["name"].casefold() or keyword in row["code"]
                     or (compact and compact.isascii()
                         and (compact in row["pinyin"] or compact in row["pinyinInitials"])))]
        return JsonResponse({"items": rows, "total": len(rows), "revision": snapshot.revision})
    return JsonResponse({"items": snapshot.compatibility_tree(), "revision": snapshot.revision,
                         "stats": snapshot.stats, "source": "auth", "canEdit": False,
                         "canRefresh": _crm_request_context(request)["is_admin"],
                         "fetchedAt": snapshot.fetched_at.isoformat(),
                         "checkedAt": snapshot.checked_at.isoformat()})
