from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.request

from celery import shared_task


def _purge_url() -> str:
    return os.getenv(
        "DEV_MANAGEMENT_ATTACHMENT_PURGE_URL",
        "http://dev-management-backend:8000/internal/dev-management/version-attachments/purge",
    ).strip()


def _request_backend_purge() -> dict:
    secret = os.getenv("DEV_MANAGEMENT_MAINTENANCE_TOKEN", "").strip()
    if not secret:
        raise RuntimeError("版本附件维护凭据未配置")
    request = urllib.request.Request(
        _purge_url(),
        data=b'{"batchSize":100}',
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-Dev-Management-Maintenance-Token": secret,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=108) as response:
            payload = json.loads(response.read().decode("utf-8") or "{}")
    except (urllib.error.HTTPError, urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
        raise RuntimeError("版本附件异步清理失败") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("版本附件清理入口返回无效数据") from exc
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise RuntimeError(str(payload.get("error") or "版本附件异步清理失败"))
    return payload


@shared_task(
    bind=True,
    name="dev_management.purge_version_attachments",
    autoretry_for=(RuntimeError,),
    retry_backoff=10,
    retry_backoff_max=300,
    retry_jitter=True,
    max_retries=5,
    acks_late=True,
    reject_on_worker_lost=True,
)
def purge_version_attachments_task(_self) -> dict:
    payload = _request_backend_purge()
    if payload.get("hasMore"):
        purge_version_attachments_task.apply_async(
            queue="dev_management_maintenance",
            countdown=60 if payload.get("failed") else 0,
        )
    return payload
