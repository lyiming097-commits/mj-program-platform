"""The existing worker delegates database work to the authenticated backend."""
import json
import os
import urllib.request
from celery import shared_task
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
import secrets


@shared_task(name="dev_management.maintain_weekly_reports", autoretry_for=(RuntimeError,), retry_backoff=10, max_retries=3)
def maintain_weekly_reports_task():
    url = os.getenv("DEV_MANAGEMENT_ATTACHMENT_PURGE_URL", "http://dev-management-backend:8000/internal/dev-management/version-attachments/purge").replace("/version-attachments/purge", "/weekly-reports/maintain")
    secret = os.getenv("DEV_MANAGEMENT_MAINTENANCE_TOKEN", "").strip()
    if not secret:
        raise RuntimeError("周报维护凭据未配置")
    request = urllib.request.Request(url, data=b"{}", headers={"Content-Type": "application/json", "X-Dev-Management-Maintenance-Token": secret}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=100) as response:
            result = json.load(response)
        if not result.get("ok"):
            raise RuntimeError("周报维护失败")
        return result
    except (OSError, ValueError) as error:
        raise RuntimeError("周报维护失败") from error


@csrf_exempt
def internal_weekly_reports_maintain(request):
    if request.method != "POST":
        return JsonResponse({"ok": False, "error": "仅支持POST"}, status=405)
    expected = os.getenv("DEV_MANAGEMENT_MAINTENANCE_TOKEN", "").strip()
    supplied = request.headers.get("X-Dev-Management-Maintenance-Token", "")
    if not expected or not supplied or not secrets.compare_digest(expected, supplied):
        return JsonResponse({"ok": False, "error": "内部维护凭据无效"}, status=403)
    from .weekly_reports import maintain
    return JsonResponse({"ok": True, **maintain()})
