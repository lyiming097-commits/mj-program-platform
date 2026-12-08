from __future__ import annotations

import json
import os
import re
import secrets

from django.core import signing
from django.http import Http404, JsonResponse, StreamingHttpResponse
from django.utils.http import content_disposition_header
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from ..shared.authentication import PlatformAuthentication
from ..shared.authentication import raw_request
from ..shared.exceptions import DomainError
from ..access.permission_service import scope_attachment_queryset
from ..shared.pagination import DomainPagination
from .permissions import AttachmentPermission
from .serializers import AttachmentLinkSerializer, AttachmentSerializer
from .services import AttachmentService
from .retention import VersionAttachmentRetentionService
from ..versions.main_access import protected_attachment_allowed, attachment_kinds
from .rate_limit import (
    TRANSFER_CHUNK_BYTES,
    attachment_bandwidth_limiter,
    install_attachment_upload_handler,
    transfer_user_id,
)


SCRIPT_TAG_PATTERN = re.compile(
    rb"<script\b(?P<attributes>[^>]*)>(?P<body>.*?)</script\s*>",
    re.IGNORECASE | re.DOTALL,
)
SCRIPT_SRC_PATTERN = re.compile(rb"(?:^|\s)src\s*=", re.IGNORECASE)
SCRIPT_TYPE_PATTERN = re.compile(
    rb"(?:^|\s)type\s*=\s*(?:([\"'])(.*?)\1|([^\s>]+))",
    re.IGNORECASE | re.DOTALL,
)
PREVIEW_SCRIPT_SIGNING_SALT = "dev-management.attachment-preview-script"
PREVIEW_SCRIPT_MAX_AGE_SECONDS = 300
HTML_PREVIEW_MAX_BYTES = 20 * 1024 * 1024


def is_html_attachment(attachment) -> bool:
    content_type = (attachment.content_type or "").split(";", 1)[0].strip().lower()
    return content_type == "text/html" or attachment.original_name.lower().endswith(
        (".htm", ".html")
    )


def executable_inline_scripts(payload: bytes):
    for match in SCRIPT_TAG_PATTERN.finditer(payload):
        attributes = match.group("attributes")
        if SCRIPT_SRC_PATTERN.search(attributes):
            continue
        type_match = SCRIPT_TYPE_PATTERN.search(attributes)
        script_type = (
            (type_match.group(2) or type_match.group(3)).decode("ascii", errors="ignore").lower()
            if type_match
            else ""
        )
        if script_type and script_type != "module" and "javascript" not in script_type and "ecmascript" not in script_type:
            continue
        yield match


def rewrite_inline_scripts(payload: bytes, attachment_id: int, actor_user_id: str = "") -> bytes:
    script_indexes = {match.start(): index for index, match in enumerate(executable_inline_scripts(payload))}

    def replace(match):
        index = script_indexes.get(match.start())
        if index is None:
            return match.group(0)
        token = signing.dumps(
            {"attachmentId": attachment_id, "index": index, "actorUserId": actor_user_id},
            salt=PREVIEW_SCRIPT_SIGNING_SALT,
            compress=True,
        )
        script_url = f"/api/dev-management/attachments/preview-assets/{token}.js"
        return (
            b"<script"
            + match.group("attributes")
            + f' src="{script_url}"></script>'.encode("ascii")
        )

    return SCRIPT_TAG_PATTERN.sub(replace, payload)


@require_GET
def attachment_preview_script_asset(request, token):
    try:
        descriptor = signing.loads(
            token,
            salt=PREVIEW_SCRIPT_SIGNING_SALT,
            max_age=PREVIEW_SCRIPT_MAX_AGE_SECONDS,
        )
        attachment_id = int(descriptor["attachmentId"])
        index = int(descriptor["index"])
        actor_user_id = str(descriptor.get("actorUserId") or "anonymous")
    except (KeyError, TypeError, ValueError, signing.BadSignature):
        raise Http404("预览脚本不存在")
    if attachment_id <= 0 or index < 0:
        raise Http404("预览脚本不存在")

    item = AttachmentService.queryset().filter(pk=attachment_id).first()
    if item is None or not is_html_attachment(item):
        raise Http404("预览脚本不存在")
    if item.development_material_links.exists():
        raise Http404("预览脚本不存在")
    if not protected_attachment_allowed(request, item):
        raise Http404("预览脚本不存在")
    if int(item.size_bytes or 0) > HTML_PREVIEW_MAX_BYTES:
        return JsonResponse(
            {"ok": False, "code": "ATTACHMENT_PREVIEW_TOO_LARGE", "error": "文件超过20MB，请下载后查看"},
            status=413,
        )
    try:
        file_handle = AttachmentService.open_file(item)
    except (FileNotFoundError, OSError):
        raise Http404("附件文件不存在")
    try:
        scripts = list(executable_inline_scripts(file_handle.read()))
    finally:
        file_handle.close()
    if index >= len(scripts):
        raise Http404("预览脚本不存在")

    payload = scripts[index].group("body")
    response = _streaming_response(
        _byte_chunks(payload),
        actor_user_id=actor_user_id,
        content_type="application/javascript; charset=utf-8",
        content_length=len(payload),
    )
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response


def _byte_chunks(payload: bytes):
    for offset in range(0, len(payload), TRANSFER_CHUNK_BYTES):
        yield payload[offset:offset + TRANSFER_CHUNK_BYTES]


def _file_chunks(file_handle):
    try:
        while True:
            chunk = file_handle.read(TRANSFER_CHUNK_BYTES)
            if not chunk:
                break
            yield chunk
    finally:
        file_handle.close()


def _throttled_chunks(chunks, *, actor_user_id: str):
    try:
        for chunk in chunks:
            attachment_bandwidth_limiter.throttle("download", actor_user_id, len(chunk))
            yield chunk
    finally:
        close = getattr(chunks, "close", None)
        if callable(close):
            close()


def _streaming_response(chunks, *, actor_user_id: str, content_type: str, content_length: int):
    response = StreamingHttpResponse(
        _throttled_chunks(chunks, actor_user_id=actor_user_id),
        content_type=content_type,
    )
    response["Content-Length"] = str(max(int(content_length or 0), 0))
    response["X-Accel-Buffering"] = "no"
    return response


def attachment_download_response(attachment, request):
    try:
        file_handle = AttachmentService.open_file(attachment)
    except (FileNotFoundError, OSError):
        raise Http404("附件文件不存在")
    response = _streaming_response(
        _file_chunks(file_handle),
        actor_user_id=transfer_user_id(request),
        content_type=attachment.content_type or "application/octet-stream",
        content_length=attachment.size_bytes,
    )
    response["Content-Disposition"] = content_disposition_header(True, attachment.original_name)
    return _private_attachment_response(response, attachment, request)


def _private_attachment_response(response, attachment, request):
    material_linked = attachment.development_material_links.filter(folder__deleted_at__isnull=True).exists()
    if attachment_kinds(request).get(attachment.pk) or material_linked or attachment.weekly_report_links.exists() or hasattr(attachment, "weekly_report_upload"):
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
    return response


def attachment_preview_response(attachment, request):
    is_html = is_html_attachment(attachment)
    protected = bool(attachment_kinds(request).get(attachment.pk)) or attachment.development_material_links.filter(folder__deleted_at__isnull=True).exists()
    protected = protected or attachment.weekly_report_links.exists() or hasattr(attachment, "weekly_report_upload")
    if is_html and int(attachment.size_bytes or 0) > HTML_PREVIEW_MAX_BYTES:
        raise DomainError(
            "文件超过20MB，请下载后查看",
            code="ATTACHMENT_PREVIEW_TOO_LARGE",
            status_code=413,
        )
    try:
        file_handle = AttachmentService.open_file(attachment)
    except (FileNotFoundError, OSError):
        raise Http404("附件文件不存在")

    if is_html:
        try:
            payload = file_handle.read()
        finally:
            file_handle.close()
        # Protected HTML is delivered in one authenticated response. Its scripts stay
        # inside the sandbox and never create public capability URLs.
        if not protected:
            payload = rewrite_inline_scripts(payload, attachment.pk, transfer_user_id(request))
        response = _streaming_response(
            _byte_chunks(payload),
            actor_user_id=transfer_user_id(request),
            content_type="text/html; charset=utf-8",
            content_length=len(payload),
        )
        response["Content-Disposition"] = content_disposition_header(
            False,
            attachment.original_name,
        )
    else:
        response = _streaming_response(
            _file_chunks(file_handle),
            actor_user_id=transfer_user_id(request),
            content_type=attachment.content_type or "application/octet-stream",
            content_length=attachment.size_bytes,
        )
        response["Content-Disposition"] = content_disposition_header(False, attachment.original_name)
    response["X-Content-Type-Options"] = "nosniff"
    response["Cross-Origin-Resource-Policy"] = "same-origin"
    if is_html:
        response["Content-Security-Policy"] = (
            "sandbox allow-scripts; default-src 'none'; "
            + ("script-src 'unsafe-inline'; " if protected else "script-src 'self'; ") +
            "style-src 'self' 'unsafe-inline' data: blob: https:; "
            "img-src 'self' data: blob: https:; font-src 'self' data: https:; "
            "media-src 'self' data: blob: https:; connect-src 'none'; "
            "frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'"
        )
    else:
        response["Content-Security-Policy"] = (
            "sandbox; default-src 'none'; img-src data: blob:; media-src data: blob:"
        )
    return _private_attachment_response(response, attachment, request)


class AttachmentViewSet(viewsets.ModelViewSet):
    authentication_classes = [PlatformAuthentication]
    permission_classes = [AttachmentPermission]
    pagination_class = DomainPagination
    serializer_class = AttachmentSerializer

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def initialize_request(self, request, *args, **kwargs):
        content_type = str(getattr(request, "content_type", "") or "").lower()
        if request.method == "POST" and content_type.startswith("multipart/form-data"):
            install_attachment_upload_handler(request)
        return super().initialize_request(request, *args, **kwargs)

    def get_queryset(self):
        return scope_attachment_queryset(
            raw_request(self.request),
            AttachmentService.queryset(self.request.query_params),
        )

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = AttachmentService.create(data=dict(serializer.validated_data), request=request)
        return Response(self.get_serializer(item).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        item = self.get_object()
        serializer = self.get_serializer(item, data=request.data, partial=kwargs.pop("partial", False))
        serializer.is_valid(raise_exception=True)
        item = AttachmentService.update(attachment=item, data=dict(serializer.validated_data), request=request)
        return Response(self.get_serializer(item).data)

    def destroy(self, request, *args, **kwargs):
        if request.data.get("entityType") == "developmentMaterialFolder":
            AttachmentService.unlink(attachment=self.get_object(), entity_type="developmentMaterialFolder", entity_id=request.data.get("entityId"), request=request)
            return Response({"ok": True, "deleted": True})
        AttachmentService.delete(attachment=self.get_object(), request=request)
        return Response({"ok": True, "deleted": True})

    @action(detail=True, methods=["post", "delete"])
    def link(self, request, pk=None):
        serializer = AttachmentLinkSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = self.get_object()
        data = serializer.validated_data
        if request.method == "POST":
            AttachmentService.link(
                item,
                entity_type=data["entityType"],
                entity_id=data["entityId"],
                request=request,
            )
        else:
            AttachmentService.unlink(attachment=item, entity_type=data["entityType"], entity_id=data["entityId"], request=request)
        return Response({"ok": True, "linked": request.method == "POST"})

    @action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        return attachment_download_response(self.get_object(), request)

    @action(detail=True, methods=["get"])
    def preview(self, request, pk=None):
        return attachment_preview_response(self.get_object(), request)


@csrf_exempt
def internal_version_attachment_purge(request):
    if request.method != "POST":
        return JsonResponse(
            {"ok": False, "code": "METHOD_NOT_ALLOWED", "error": "仅支持 POST"},
            status=405,
        )
    expected = os.getenv("DEV_MANAGEMENT_MAINTENANCE_TOKEN", "").strip()
    provided = str(request.headers.get("X-Dev-Management-Maintenance-Token") or "").strip()
    if not expected or not provided or not secrets.compare_digest(expected, provided):
        return JsonResponse(
            {"ok": False, "code": "INVALID_INTERNAL_MAINTENANCE_TOKEN", "error": "内部维护凭据无效"},
            status=403,
        )
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
        batch_size = int(payload.get("batchSize") or VersionAttachmentRetentionService.PURGE_BATCH_SIZE)
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return JsonResponse(
            {"ok": False, "code": "INVALID_PURGE_REQUEST", "error": "清理请求格式错误"},
            status=400,
        )
    result = VersionAttachmentRetentionService.purge_batch(batch_size=batch_size)
    return JsonResponse({"ok": True, **result})
