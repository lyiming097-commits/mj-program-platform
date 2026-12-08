from __future__ import annotations

import hashlib
import logging
import os
import threading
import time

from django.conf import settings
from django.core.files.uploadhandler import FileUploadHandler

from ..shared.authentication import principal_from_request

try:
    import redis as redis_lib
except ImportError:  # The in-process limiter remains available without Redis.
    redis_lib = None


logger = logging.getLogger(__name__)

TRANSFER_CHUNK_BYTES = 256 * 1024
REDIS_RETRY_SECONDS = 30
REDIS_EXPIRY_GRACE_MILLISECONDS = 60_000
REDIS_BUCKET_PREFIX = "dev-management:attachment-bandwidth:v1"

_RESERVE_SCRIPT = """
local now = redis.call('TIME')
local now_us = (tonumber(now[1]) * 1000000) + tonumber(now[2])
local next_us = tonumber(redis.call('GET', KEYS[1])) or now_us
if next_us < now_us then
    next_us = now_us
end
local wait_us = next_us - now_us
local duration_us = math.ceil((tonumber(ARGV[1]) * 1000000) / tonumber(ARGV[2]))
local reserved_until_us = next_us + duration_us
local ttl_ms = math.ceil((reserved_until_us - now_us) / 1000) + tonumber(ARGV[3])
redis.call('SET', KEYS[1], tostring(reserved_until_us), 'PX', ttl_ms)
return wait_us
"""

_REDIS_CLIENT = None
_REDIS_RETRY_AT = 0.0
_REDIS_STATE_LOCK = threading.Lock()
_LAST_WARNING_AT = 0.0

_LOCAL_BUCKETS: dict[str, float] = {}
_LOCAL_BUCKETS_LOCK = threading.Lock()


def _configured_rate() -> int:
    return max(
        int(getattr(settings, "DEV_MANAGEMENT_ATTACHMENT_TRANSFER_RATE_BYTES_PER_SECOND", 10 * 1024 * 1024)),
        1,
    )


def transfer_user_id(request) -> str:
    principal = principal_from_request(request)
    if principal is None:
        return "anonymous"
    return str(principal.actor_user_id or principal.user_id or "anonymous")


def _bucket_key(direction: str, user_id: str) -> str:
    normalized_direction = "upload" if direction == "upload" else "download"
    digest = hashlib.sha256(str(user_id).encode("utf-8")).hexdigest()[:32]
    return f"{REDIS_BUCKET_PREFIX}:{normalized_direction}:{digest}"


def _warn_fallback(now: float, error: Exception | None = None) -> None:
    global _LAST_WARNING_AT
    with _REDIS_STATE_LOCK:
        if _LAST_WARNING_AT and now < _LAST_WARNING_AT + REDIS_RETRY_SECONDS:
            return
        _LAST_WARNING_AT = now
    detail = f": {error}" if error else ""
    logger.warning("附件带宽限速 Redis 不可用，已降级为单进程限速%s", detail)


def _mark_redis_unavailable(now: float, error: Exception | None = None) -> None:
    global _REDIS_CLIENT, _REDIS_RETRY_AT
    with _REDIS_STATE_LOCK:
        _REDIS_CLIENT = None
        _REDIS_RETRY_AT = now + REDIS_RETRY_SECONDS
    _warn_fallback(now, error)


def _attachment_redis_client():
    global _REDIS_CLIENT, _REDIS_RETRY_AT
    with _REDIS_STATE_LOCK:
        if _REDIS_CLIENT is not None:
            return _REDIS_CLIENT
        now = time.monotonic()
        if now < _REDIS_RETRY_AT:
            return None
        redis_url = os.getenv("REDIS_URL", "").strip()
        if not redis_url or redis_lib is None:
            _REDIS_RETRY_AT = now + REDIS_RETRY_SECONDS
            should_warn = True
        else:
            should_warn = False
    if should_warn:
        _warn_fallback(now)
        return None
    try:
        client = redis_lib.Redis.from_url(
            redis_url,
            socket_connect_timeout=0.5,
            socket_timeout=2,
            decode_responses=True,
        )
        client.ping()
    except Exception as exc:
        _mark_redis_unavailable(time.monotonic(), exc)
        return None
    with _REDIS_STATE_LOCK:
        _REDIS_CLIENT = client
        _REDIS_RETRY_AT = 0.0
    return client


def _reset_rate_limit_state() -> None:
    global _REDIS_CLIENT, _REDIS_RETRY_AT, _LAST_WARNING_AT
    with _REDIS_STATE_LOCK:
        _REDIS_CLIENT = None
        _REDIS_RETRY_AT = 0.0
        _LAST_WARNING_AT = 0.0
    with _LOCAL_BUCKETS_LOCK:
        _LOCAL_BUCKETS.clear()


class AttachmentBandwidthLimiter:
    def __init__(
        self,
        *,
        rate_bytes_per_second: int | None = None,
        clock=time.monotonic,
        sleeper=time.sleep,
        redis_client_getter=_attachment_redis_client,
        local_buckets=None,
        local_lock=None,
    ):
        self.rate_bytes_per_second = rate_bytes_per_second
        self.clock = clock
        self.sleeper = sleeper
        self.redis_client_getter = redis_client_getter
        self.local_buckets = _LOCAL_BUCKETS if local_buckets is None else local_buckets
        self.local_lock = _LOCAL_BUCKETS_LOCK if local_lock is None else local_lock

    @property
    def rate(self) -> int:
        return max(int(self.rate_bytes_per_second or _configured_rate()), 1)

    def reserve(self, direction: str, user_id: str, byte_count: int) -> float:
        size = max(int(byte_count or 0), 0)
        if size == 0:
            return 0.0
        key = _bucket_key(direction, user_id)
        client = self.redis_client_getter()
        if client is not None:
            try:
                wait_microseconds = client.eval(
                    _RESERVE_SCRIPT,
                    1,
                    key,
                    size,
                    self.rate,
                    REDIS_EXPIRY_GRACE_MILLISECONDS,
                )
                return max(float(wait_microseconds or 0) / 1_000_000, 0.0)
            except Exception as exc:
                _mark_redis_unavailable(time.monotonic(), exc)
        return self._reserve_local(key, size)

    def _reserve_local(self, key: str, byte_count: int) -> float:
        now = self.clock()
        with self.local_lock:
            if len(self.local_buckets) > 4096:
                stale_before = now - REDIS_EXPIRY_GRACE_MILLISECONDS / 1000
                stale_keys = [bucket for bucket, available_at in self.local_buckets.items() if available_at < stale_before]
                for bucket in stale_keys:
                    self.local_buckets.pop(bucket, None)
            available_at = max(float(self.local_buckets.get(key, now)), now)
            self.local_buckets[key] = available_at + (byte_count / self.rate)
        return max(available_at - now, 0.0)

    def throttle(self, direction: str, user_id: str, byte_count: int) -> float:
        wait_seconds = self.reserve(direction, user_id, byte_count)
        if wait_seconds > 0:
            self.sleeper(wait_seconds)
        return wait_seconds


attachment_bandwidth_limiter = AttachmentBandwidthLimiter()


class AttachmentBandwidthUploadHandler(FileUploadHandler):
    chunk_size = TRANSFER_CHUNK_BYTES

    def __init__(self, request, limiter=None):
        super().__init__(request)
        self.limiter = limiter or attachment_bandwidth_limiter
        self.user_id = transfer_user_id(request)

    def receive_data_chunk(self, raw_data, start):
        self.limiter.throttle("upload", self.user_id, len(raw_data))
        return raw_data

    def file_complete(self, file_size):
        return None


def install_attachment_upload_handler(request) -> None:
    if getattr(request, "_dev_management_bandwidth_handler_installed", False):
        return
    handlers = request.upload_handlers
    for handler in handlers:
        handler.chunk_size = TRANSFER_CHUNK_BYTES
    handlers.insert(0, AttachmentBandwidthUploadHandler(request))
    request._dev_management_bandwidth_handler_installed = True
