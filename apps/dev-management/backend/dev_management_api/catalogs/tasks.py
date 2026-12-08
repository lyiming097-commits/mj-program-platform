from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.request

from celery import shared_task
from celery.signals import worker_ready


def _refresh_url() -> str:
    return os.getenv(
        "DEV_MANAGEMENT_CATALOG_REFRESH_URL",
        "http://dev-management-backend:8000/internal/dev-management/product-catalog/refresh",
    ).strip()


def _request_backend_refresh() -> dict:
    secret = os.getenv("DEV_MANAGEMENT_CATALOG_REFRESH_TOKEN", "").strip()
    if not secret:
        raise RuntimeError("产品目录内部刷新凭据未配置")
    request = urllib.request.Request(
        _refresh_url(),
        data=b"{}",
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-Dev-Management-Catalog-Refresh-Token": secret,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=108) as response:
            payload = json.loads(response.read().decode("utf-8") or "{}")
    except (urllib.error.HTTPError, urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
        raise RuntimeError("产品目录定时刷新失败") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("产品目录刷新入口返回无效数据") from exc
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise RuntimeError(str(payload.get("error") or "产品目录定时刷新失败"))
    return payload


@shared_task(
    bind=True,
    name="dev_management.refresh_product_catalog",
    autoretry_for=(RuntimeError,),
    retry_backoff=10,
    retry_backoff_max=60,
    retry_jitter=True,
    max_retries=3,
    acks_late=True,
    reject_on_worker_lost=True,
)
def refresh_product_catalog_task(_self) -> dict:
    return _request_backend_refresh()


@worker_ready.connect
def enqueue_initial_product_catalog_refresh(**_kwargs) -> None:
    if os.getenv("DEV_MANAGEMENT_RUNTIME_ROLE", "").strip().casefold() != "catalog-worker":
        return
    refresh_product_catalog_task.apply_async(queue="dev_management_catalog")
