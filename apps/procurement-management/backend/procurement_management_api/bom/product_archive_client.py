"""Read-only client for the product archive's internal product/BOM APIs."""

from __future__ import annotations

import json
import os
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from hashlib import sha256
from typing import Any


@dataclass(frozen=True)
class ProductArchiveSnapshot:
    payload: dict[str, Any]
    cache_status: str

    @property
    def stale(self) -> bool:
        return self.cache_status == "stale"


class ProductArchiveClientError(Exception):
    def __init__(self, message: str, *, code: str = "PRODUCT_ARCHIVE_UNAVAILABLE", status: int = 503):
        super().__init__(message)
        self.code = code
        self.status = status


_CACHE: dict[str, tuple[float, float, dict[str, Any]]] = {}
_CACHE_LOCK = threading.RLock()


def _base_url() -> str:
    return os.getenv(
        "PRODUCT_ARCHIVE_INTERNAL_URL",
        "http://product-archive-backend:8000/api/internal/product-catalog",
    ).strip().rstrip("/")


def _timeout_seconds() -> float:
    try:
        return max(float(os.getenv("PRODUCT_ARCHIVE_TIMEOUT_SECONDS", "5")), 0.5)
    except (TypeError, ValueError):
        return 5.0


def _cache_ttl() -> float:
    try:
        return max(float(os.getenv("PRODUCT_ARCHIVE_BOM_CACHE_TTL_SECONDS", "300")), 1.0)
    except (TypeError, ValueError):
        return 300.0


def _stale_ttl() -> float:
    try:
        return max(float(os.getenv("PRODUCT_ARCHIVE_BOM_STALE_TTL_SECONDS", "86400")), 1.0)
    except (TypeError, ValueError):
        return 86400.0


def _service_name() -> str:
    return os.getenv("SERVICE_NAME", "procurement-management-backend").strip() or "procurement-management-backend"


def _secret() -> str:
    return os.getenv("AUTH_SERVICE_INTROSPECTION_SECRET", "").strip()


def _cache_key(path: str, params: dict[str, Any]) -> str:
    identity = json.dumps(
        {"base": _base_url(), "path": path, "params": params},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return sha256(identity.encode("utf-8")).hexdigest()


def _cached(key: str, *, allow_expired: bool) -> ProductArchiveSnapshot | None:
    now = time.monotonic()
    with _CACHE_LOCK:
        entry = _CACHE.get(key)
        if entry is None:
            return None
        fetched_at, expires_at, payload = entry
        if expires_at > now:
            return ProductArchiveSnapshot(payload, "fresh")
        if now - fetched_at <= _stale_ttl():
            if allow_expired:
                return ProductArchiveSnapshot(payload, "stale")
            # Keep a still-usable stale entry available for the transport
            # fallback below. A fresh lookup must not evict it before the
            # request has had a chance to fail.
            return None
        _CACHE.pop(key, None)
        return None


def _store(key: str, payload: dict[str, Any]) -> None:
    now = time.monotonic()
    with _CACHE_LOCK:
        _CACHE[key] = (now, now + _cache_ttl(), payload)


def _error_message(raw: bytes) -> str:
    try:
        payload = json.loads(raw.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return ""
    return str(payload.get("error") or payload.get("message") or "").strip() if isinstance(payload, dict) else ""


def _validate_response(path: str, payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        message = str(payload.get("error") or "产品档案返回失败").strip() if isinstance(payload, dict) else ""
        raise ProductArchiveClientError(
            message or "产品档案返回了无效数据",
            code="PRODUCT_ARCHIVE_INVALID_RESPONSE",
        )

    items = payload.get("items")
    valid_items = isinstance(items, list) and all(isinstance(item, dict) for item in items)
    if valid_items and path == "products/":
        valid_items = all(item.get("id") not in (None, "") for item in items)
    elif valid_items and path == "boms/":
        valid_items = all(
            isinstance(item.get("product"), dict)
            and item["product"].get("id") not in (None, "")
            and "bom" in item
            and (
                item.get("bom") is None
                or (
                    isinstance(item.get("bom"), dict)
                    and isinstance(item["bom"].get("treeRows"), list)
                )
            )
            for item in items
        )
    if not valid_items:
        raise ProductArchiveClientError(
            "产品档案返回了无效数据",
            code="PRODUCT_ARCHIVE_INVALID_RESPONSE",
        )
    return payload


def _request(path: str, params: dict[str, Any], *, fresh_only: bool = False) -> ProductArchiveSnapshot:
    normalized = {key: str(value) for key, value in params.items() if value not in (None, "")}
    key = _cache_key(path, normalized)
    fresh = None if fresh_only else _cached(key, allow_expired=False)
    if fresh is not None:
        return fresh

    secret = _secret()
    if not secret:
        stale = None if fresh_only else _cached(key, allow_expired=True)
        if stale is not None:
            return stale
        raise ProductArchiveClientError("产品档案内部服务凭据未配置", code="PRODUCT_ARCHIVE_AUTH_NOT_CONFIGURED", status=503)

    query = urllib.parse.urlencode(normalized)
    url = f"{_base_url()}/{path.lstrip('/')}"
    if query:
        url = f"{url}?{query}"
    request = urllib.request.Request(
        url,
        method="GET",
        headers={
            "Accept": "application/json",
            "X-Internal-Service": _service_name(),
            "X-Internal-Auth-Secret": secret,
            "X-Request-Id": uuid.uuid4().hex,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=_timeout_seconds()) as response:
            payload = json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        message = _error_message(exc.read()) or "产品档案拒绝了采购 BOM 请求"
        status = exc.code if exc.code in {400, 401, 403, 404} else 503
        error = ProductArchiveClientError(
            message,
            code="PRODUCT_ARCHIVE_FORBIDDEN" if exc.code == 403 else "PRODUCT_ARCHIVE_REQUEST_FAILED",
            status=status,
        )
        if exc.code in {400, 401, 403, 404}:
            raise error
        stale = None if fresh_only else _cached(key, allow_expired=True)
        if stale is not None:
            return stale
        raise error
    except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
        stale = None if fresh_only else _cached(key, allow_expired=True)
        if stale is not None:
            return stale
        raise ProductArchiveClientError("产品档案内部服务暂时不可用") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        # A malformed response is a contract failure, rather than a transient
        # transport outage.  Do not silently turn it into a stale read because
        # callers must be able to distinguish an unavailable service from an
        # invalid product archive response.
        raise ProductArchiveClientError(
            "产品档案返回了无效数据",
            code="PRODUCT_ARCHIVE_INVALID_RESPONSE",
        ) from exc

    payload = _validate_response(path, payload)
    if not fresh_only:
        _store(key, payload)
    return ProductArchiveSnapshot(payload, "fresh")


class ProductArchiveClient:
    def list_products(self, params: dict[str, Any] | None = None) -> ProductArchiveSnapshot:
        return _request("products/", params or {})

    def get_boms(
        self,
        *,
        product_ids: list[int] | None = None,
        kingdee_codes: list[str] | None = None,
        fresh_only: bool = False,
    ) -> ProductArchiveSnapshot:
        params: dict[str, Any] = {}
        if product_ids:
            params["productIds"] = ",".join(str(value) for value in product_ids)
        if kingdee_codes:
            params["kingdeeCodes"] = ",".join(sorted({str(value).strip() for value in kingdee_codes if str(value).strip()}))
        if not params:
            raise ProductArchiveClientError("产品档案 BOM 查询缺少产品标识", code="PRODUCT_IDENTITY_REQUIRED", status=400)
        return _request("boms/", params, fresh_only=fresh_only)


    def get_products_sync(self, params=None):
        return _request("products/sync/", params or {}, fresh_only=True)

    def get_materials(self, params: dict[str, Any] | None = None) -> ProductArchiveSnapshot:
        snapshot = _request("materials/", params or {}, fresh_only=True)
        from ..material_sync.writer import validate_envelope
        for row in snapshot.payload["items"]:
            validate_envelope(row)
        from django.utils.dateparse import parse_datetime
        from django.utils import timezone
        try:
            until = parse_datetime(snapshot.payload["syncUntil"])
            cursor = snapshot.payload["nextCursor"]
            if until is None or timezone.is_naive(until) or (cursor is not None and (not isinstance(cursor, str) or not cursor)):
                raise ValueError()
        except (KeyError, TypeError, ValueError):
            raise ProductArchiveClientError("物料分页响应无效", code="PRODUCT_ARCHIVE_INVALID_RESPONSE") from None
        return snapshot
