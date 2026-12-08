from django.db import connection
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, JsonResponse


def health(_request):
    return JsonResponse({"ok": True})


def health_live(_request):
    return JsonResponse({"ok": True})


def health_ready(_request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        return JsonResponse({
            "ok": False,
            "code": "DATABASE_UNAVAILABLE",
            "database": "unavailable",
        }, status=503)
    return JsonResponse({"ok": True, "database": "ok"})


def session(request):
    return JsonResponse({
        "ok": True,
        "userId": request.auth_user_id,
        "name": request.auth_user_name,
        "actorUserId": request.auth_actor_user_id,
        "actorName": request.auth_actor_name,
        "isProxying": request.auth_is_proxy,
        "canUseSystemAdmin": request.auth_can_use_system_admin,
    })


def media_file(_request, path):
    root = Path(settings.MEDIA_ROOT).resolve()
    candidate = (root / path).resolve()
    # Word originals, metadata and derived PDFs require object-level access.
    if candidate.is_relative_to(root / "solution-word-attachments"):
        return JsonResponse({"success": False, "detail": "文件不存在"}, status=404)
    if not candidate.is_relative_to(root) or not candidate.is_file():
        return JsonResponse({"success": False, "detail": "文件不存在"}, status=404)
    return FileResponse(candidate.open("rb"))
