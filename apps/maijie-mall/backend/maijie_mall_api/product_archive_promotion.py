from __future__ import annotations

import json
import mimetypes
import socket
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from django.conf import settings


class ProductArchivePromotionError(RuntimeError):
    def __init__(self, message, *, status=503, code="PRODUCT_ARCHIVE_UNAVAILABLE"):
        super().__init__(message)
        self.status = status
        self.code = code


class _MultipartBody:
    def __init__(self, segments):
        self.segments = list(segments)
        self.content_length = sum(
            len(value) if kind == "bytes" else value.stat().st_size
            for kind, value in self.segments
        )

    def __iter__(self):
        for kind, value in self.segments:
            if kind == "bytes":
                yield value
                continue
            with value.open("rb") as source:
                while True:
                    chunk = source.read(64 * 1024)
                    if not chunk:
                        break
                    yield chunk

    def __len__(self):
        return self.content_length


def _catalog_settings():
    return settings.PRODUCT_ARCHIVE_CATALOG


def _create_url():
    base_url = str(_catalog_settings().get("BASE_URL") or "").strip().rstrip("/") + "/"
    if not base_url.strip("/"):
        raise ProductArchivePromotionError(
            "产品档案内部地址未配置",
            code="PRODUCT_ARCHIVE_NOT_CONFIGURED",
        )
    path = str(_catalog_settings().get("PRODUCTS_PATH") or "products/").strip()
    return urllib.parse.urljoin(base_url, path.lstrip("/"))


def _request_headers(idempotency_key):
    service_name = str(getattr(settings, "SERVICE_NAME", "") or "maijie-mall-backend").strip()
    secret = str(getattr(settings, "AUTH_SERVICE_INTROSPECTION_SECRET", "") or "").strip()
    if not service_name or not secret:
        raise ProductArchivePromotionError(
            "商城内部服务凭据未配置",
            code="PRODUCT_ARCHIVE_AUTH_NOT_CONFIGURED",
        )
    return {
        "Accept": "application/json",
        "X-Internal-Service": service_name,
        "X-Internal-Auth-Secret": secret,
        "X-Request-Id": uuid.uuid4().hex,
        "Idempotency-Key": idempotency_key,
    }


def _timeout_seconds():
    try:
        return max(float(_catalog_settings().get("CREATE_TIMEOUT_SECONDS", 120)), 1.0)
    except (TypeError, ValueError):
        return 120.0


def _category_names(snapshot):
    classification = snapshot.get("classification") if isinstance(snapshot, dict) else None
    target = classification.get("targetCategory") if isinstance(classification, dict) else None
    names = target.get("names") if isinstance(target, dict) else None
    if not isinstance(names, list):
        names = []
    normalized = [str(name or "").strip() for name in names]
    if len(normalized) not in (3, 4) or not all(normalized):
        raise ProductArchivePromotionError(
            "转正申请缺少完整的一、二、三级产品分类",
            status=422,
            code="CONVERSION_CATEGORY_REQUIRED",
        )
    return normalized


def _parameter_rows(product):
    rows = product.get("archiveParameters")
    if rows in (None, ""):
        return []
    if not isinstance(rows, list):
        raise ProductArchivePromotionError(
            "转正申请的产品参数格式无效",
            status=422,
            code="CONVERSION_PARAMETERS_INVALID",
        )
    normalized = []
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise ProductArchivePromotionError(
                f"转正申请的第 {index} 项产品参数格式无效",
                status=422,
                code="CONVERSION_PARAMETERS_INVALID",
            )
        item = {
            key: str(row.get(key) or "").strip()
            for key in ("bid", "tender", "scheme", "tag", "note")
        }
        if not any(item.values()):
            continue
        if not item["bid"] or not item["tender"]:
            raise ProductArchivePromotionError(
                f"转正申请的第 {index} 项参数必须同时填写招标参数和投标参数",
                status=422,
                code="CONVERSION_PARAMETERS_INCOMPLETE",
            )
        normalized.append({key: value for key, value in item.items() if value})
    return normalized


def build_product_archive_payload(conversion_request):
    snapshot = conversion_request.snapshot if isinstance(conversion_request.snapshot, dict) else {}
    product = snapshot.get("product") if isinstance(snapshot.get("product"), dict) else {}
    category_names = _category_names(snapshot)
    optional_ids = product.get("optionalProductIds") or []
    if not isinstance(optional_ids, list):
        raise ProductArchivePromotionError(
            "转正申请的选配件格式无效",
            status=422,
            code="CONVERSION_OPTIONAL_PRODUCTS_INVALID",
        )
    try:
        optional_ids = [int(value) for value in optional_ids]
    except (TypeError, ValueError) as exc:
        raise ProductArchivePromotionError(
            "转正申请的选配件编号无效",
            status=422,
            code="CONVERSION_OPTIONAL_PRODUCTS_INVALID",
        ) from exc
    if any(value <= 0 for value in optional_ids):
        raise ProductArchivePromotionError(
            "转正申请的选配件编号无效",
            status=422,
            code="CONVERSION_OPTIONAL_PRODUCTS_INVALID",
        )

    return {
        "schemaVersion": 1,
        "product": {
            "kingdeeCode": str(product.get("kingdeeCode") or "").strip(),
            "name": str(product.get("fullName") or product.get("name") or "").strip(),
            "shortName": str(product.get("name") or "").strip(),
            "model": str(product.get("model") or "").strip(),
            "brand": str(product.get("brand") or "").strip(),
            "unit": str(product.get("unit") or "台").strip(),
            "productDomain": category_names[0],
            "levelTwo": category_names[1],
            "category": category_names[2],
            **({"levelFour": category_names[3]} if len(category_names) == 4 else {}),
            "status": "在售",
            "lifecycle": str(product.get("lifecycle") or "").strip(),
            "configInfo": str(product.get("configurationInfo") or "").strip(),
            "packageInfo": str(product.get("packagingMethod") or "").strip(),
            "packageSize": product.get("packageSize") or {},
            "grossWeight": product.get("grossWeight") or "",
            "optionalProductIds": optional_ids,
        },
        "parameters": {
            "unique": _parameter_rows(product),
            "shared": [],
        },
    }


def _local_media_files(conversion_request):
    snapshot = conversion_request.snapshot if isinstance(conversion_request.snapshot, dict) else {}
    media = snapshot.get("media")
    if media in (None, ""):
        return []
    if not isinstance(media, list):
        raise ProductArchivePromotionError(
            "转正申请的图片清单格式无效",
            status=422,
            code="CONVERSION_MEDIA_INVALID",
        )

    media_url_path = urllib.parse.urlsplit(str(settings.MEDIA_URL or "/maijie-mall-media/")).path
    media_url_path = "/" + media_url_path.strip("/") + "/"
    media_root = Path(settings.MEDIA_ROOT).resolve()
    files = []
    for position, entry in enumerate(media):
        source_url = str(entry.get("sourceUrl") or "").strip() if isinstance(entry, dict) else ""
        source_path = urllib.parse.unquote(urllib.parse.urlsplit(source_url).path)
        if not source_path.startswith(media_url_path):
            raise ProductArchivePromotionError(
                f"第 {position + 1} 张图片不是商城管理的本地图片，请重新上传",
                status=422,
                code="CONVERSION_MEDIA_NOT_LOCAL",
            )
        relative_path = source_path[len(media_url_path):].lstrip("/")
        candidate = (media_root / relative_path).resolve()
        if not candidate.is_relative_to(media_root) or not candidate.is_file():
            raise ProductArchivePromotionError(
                f"第 {position + 1} 张图片不存在，请重新上传后再审核",
                status=422,
                code="CONVERSION_MEDIA_NOT_FOUND",
            )
        files.append({
            "path": candidate,
            "content_type": mimetypes.guess_type(candidate.name)[0] or "application/octet-stream",
        })
    return files


def _multipart_body(payload, files):
    boundary = f"----maijie-mall-{uuid.uuid4().hex}"
    boundary_bytes = boundary.encode("ascii")
    payload_bytes = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    segments = [
        ("bytes", b"--" + boundary_bytes + b"\r\n"),
        ("bytes", b'Content-Disposition: form-data; name="payload"\r\n'),
        ("bytes", b"Content-Type: application/json; charset=utf-8\r\n\r\n"),
        ("bytes", payload_bytes + b"\r\n"),
    ]
    for index, file_info in enumerate(files, start=1):
        content_type = str(file_info["content_type"] or "application/octet-stream").encode("ascii")
        filename = f"image-{index}{file_info['path'].suffix.lower()}".encode("ascii", "ignore")
        segments.extend([
            ("bytes", b"--" + boundary_bytes + b"\r\n"),
            (
                "bytes",
                b'Content-Disposition: form-data; name="images"; filename="'
                + filename
                + b'"\r\n',
            ),
            ("bytes", b"Content-Type: " + content_type + b"\r\n\r\n"),
            ("file", file_info["path"]),
            ("bytes", b"\r\n"),
        ])
    segments.append(("bytes", b"--" + boundary_bytes + b"--\r\n"))
    return boundary, _MultipartBody(segments)


def _error_payload(raw_body):
    try:
        payload = json.loads(raw_body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}, ""
    if not isinstance(payload, dict):
        return {}, ""
    return payload, str(payload.get("error") or payload.get("message") or "").strip()


def submit_conversion_to_product_archive(conversion_request):
    payload = build_product_archive_payload(conversion_request)
    files = _local_media_files(conversion_request)
    boundary, request_body = _multipart_body(payload, files)
    idempotency_key = f"mall-conversion-{conversion_request.request_id}-r{conversion_request.revision}"
    headers = _request_headers(idempotency_key)
    headers.update({
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "Content-Length": str(request_body.content_length),
    })
    request = urllib.request.Request(
        _create_url(),
        data=request_body,
        method="POST",
        headers=headers,
    )
    try:
        with urllib.request.urlopen(request, timeout=_timeout_seconds()) as response:
            raw_body = response.read()
            status = response.status
    except urllib.error.HTTPError as exc:
        raw_body = exc.read()
        error_payload, message = _error_payload(raw_body)
        raise ProductArchivePromotionError(
            message or f"产品档案拒绝了转正请求（HTTP {exc.code}）",
            status=exc.code,
            code=str(error_payload.get("code") or "PRODUCT_ARCHIVE_REJECTED"),
        ) from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
        raise ProductArchivePromotionError("产品档案暂时不可用，请稍后重试") from exc

    response_payload, message = _error_payload(raw_body)
    if status not in {200, 201} or response_payload.get("ok") is not True:
        raise ProductArchivePromotionError(
            message or "产品档案返回了失败结果",
            status=status if status >= 400 else 502,
            code=str(response_payload.get("code") or "PRODUCT_ARCHIVE_INVALID_RESPONSE"),
        )
    product = response_payload.get("product")
    try:
        archive_product_id = int(product.get("id")) if isinstance(product, dict) else 0
    except (TypeError, ValueError):
        archive_product_id = 0
    if archive_product_id <= 0:
        raise ProductArchivePromotionError(
            "产品档案未返回有效的产品编号",
            status=502,
            code="PRODUCT_ARCHIVE_INVALID_RESPONSE",
        )
    return response_payload, idempotency_key
