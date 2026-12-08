"""Personal map display preferences for the existing company classification tree."""

from hashlib import sha256

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from ..models import CrmBusinessSettingVersion, CrmConfigurationRevision, CrmCustomerCategory, Employee


REQUIRED_CATEGORY_IDS = frozenset({
    "cat-school-undergraduate", "cat-school-vocational-college", "cat-school-open-university",
    "cat-school-senior-university", "cat-school-party-school", "cat-school-technician-college",
    "cat-school-technical-school", "cat-school-secondary-vocational", "cat-dealer-core",
    "cat-dealer-important", "cat-dealer-ordinary", "cat-terminal-school", "cat-terminal-state-owned",
    "cat-terminal-strategic-partner", "cat-terminal-custom-partner", "cat-channel-dealer", "cat-channel-integrator",
})


@csrf_exempt
@require_http_methods(["GET", "POST"])
def customer_map_category_preferences(request):
    from . import views

    denied = views._ensure_crm_access(request)
    if denied is not None:
        return denied
    actor = str(getattr(request, "auth_actor_user_id", "") or views._actor(request))
    if not actor:
        return JsonResponse({"error": "请先登录"}, status=401)
    key = "map-categories:" + sha256(actor.encode()).hexdigest()[:48]
    rows = CrmBusinessSettingVersion.objects.filter(key=key)
    optional = set(CrmCustomerCategory.objects.filter(parent__isnull=False).exclude(
        pk__in=REQUIRED_CATEGORY_IDS,
    ).values_list("pk", flat=True))
    actor_name = Employee.objects.filter(pk=actor).values_list("name", flat=True).first() or actor
    current = rows.first()
    if request.method == "POST":
        if len(request.body) > 65536:
            return JsonResponse({"error": "分类设置内容过多"}, status=400)
        body = views._body(request)
        revision = body.get("revision")
        raw_ids = body.get("disabledIds")
        if (
            type(revision) is not int or revision < 0 or not isinstance(raw_ids, list)
            or len(raw_ids) > len(optional)
            or any(not isinstance(id, str) or id not in optional for id in raw_ids)
        ):
            return JsonResponse({"error": "分类设置无效，公司规定分类需保留显示"}, status=400)
        settings = {"disabledIds": sorted(set(raw_ids))}
        with transaction.atomic():
            lock, _ = CrmConfigurationRevision.objects.select_for_update().get_or_create(key=key)
            current = rows.first()
            if revision != (current.revision if current else 0):
                return JsonResponse({"error": "设置已被更新，请重新读取后再保存"}, status=409)
            if settings["disabledIds"] != (current.settings.get("disabledIds", []) if current else []):
                current = rows.create(key=key, revision=revision + 1, settings=settings, updated_by=actor, updated_by_name=actor_name)
                lock.revision = current.revision
                lock.save(update_fields=["revision", "updated_at"])

    response = JsonResponse({
        "actorName": actor_name, "revision": current.revision if current else 0,
        "requiredIds": sorted(REQUIRED_CATEGORY_IDS),
        "disabledIds": [id for id in current.settings.get("disabledIds", []) if id in optional] if current else [],
    })
    response["Cache-Control"] = "private, no-store"
    return response
