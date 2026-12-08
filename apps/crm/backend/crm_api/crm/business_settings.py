"""Versioned CRM business settings. Each route owns its payload schema."""
from copy import deepcopy
import json

from django.db import transaction
from django.http import JsonResponse

from ..models import CrmBusinessSettingVersion, CrmConfigurationRevision


def read_business_setting(key, default=None):
    result = CrmBusinessSettingVersion.objects.filter(key=key).values_list("settings", flat=True).first()
    return result if result is not None else deepcopy(default or {})


def _payload(rows, current, default):
    history = [{"revision": row.revision, "reason": row.reason, "updatedBy": row.updated_by_name,
                "updatedAt": row.created_at.isoformat()}
               for row in rows.only("revision", "reason", "updated_by_name", "created_at")[:100]]
    return {"settings": current.settings if current else deepcopy(default),
            "revision": current.revision if current else 0, "history": history}


def business_setting_response(request, key, validate, default, *, prepare=None, extras=None):
    from . import views

    denied = check_business_settings_access(request)
    if denied is not None:
        return denied
    context = views._crm_request_context(request)
    rows = CrmBusinessSettingVersion.objects.filter(key=key)
    if request.method == "GET":
        if "version" in request.GET:
            try:
                revision = int(request.GET["version"])
            except ValueError:
                return JsonResponse({"error": "版本无效"}, status=400)
            current = rows.filter(revision=revision).first()
            if current is None:
                return JsonResponse({"error": "版本不存在"}, status=404)
        else:
            current = rows.first()
        return _response({**_payload(rows, current, default), **(extras or {})})

    try:
        body = views._body(request)
        value = body.get("settings")
        revision = body.get("revision")
        reason = body.get("reason", "")
        if not isinstance(value, dict) or type(revision) is not int or revision < 0 or not isinstance(reason, str) or len(reason) > 500:
            raise ValueError("设置内容、版本或修改原因有误")
        if len(request.body) > 1024 * 1024:
            raise ValueError("设置内容超过 1 MB")
        value = validate(value)
        json.dumps(value, allow_nan=False)
    except (TypeError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    with transaction.atomic():
        lock, _ = CrmConfigurationRevision.objects.select_for_update().get_or_create(key=f"business:{key}")
        current = rows.first()
        if revision != (current.revision if current else 0):
            return JsonResponse({"error": "设置已被更新，请重新读取后再保存"}, status=409)
        if prepare is not None:
            try:
                value = prepare(value, current.settings if current else deepcopy(default))
            except ValueError as exc:
                return JsonResponse({"error": str(exc)}, status=400)
        if not current or value != current.settings:
            current = rows.create(key=key, revision=revision + 1, settings=value, reason=reason.strip(),
                                  updated_by=context["user_id"], updated_by_name=views._actor_profile(request)[1][:128])
            lock.revision = current.revision
            lock.save(update_fields=["revision", "updated_at"])
    return _response({**_payload(rows, current, default), **(extras or {})})


def check_business_settings_access(request):
    from . import views

    denied = views._ensure_crm_access(request)
    if denied is not None:
        return denied
    if not views._crm_request_context(request)["is_admin"]:
        return JsonResponse({"error": "仅 CRM 管理员可维护此设置"}, status=403)
    return None


def _response(payload):
    response = JsonResponse(payload)
    response["Cache-Control"] = "private, no-store"
    return response
