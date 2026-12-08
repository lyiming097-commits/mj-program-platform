import logging
import uuid
from functools import wraps

from django.http import JsonResponse
from django.utils.http import content_disposition_header
from django.views.decorators.csrf import csrf_exempt

from ..attachments.services import AttachmentService
from ..attachments.views import _file_chunks, _streaming_response
from ..shared.exceptions import DomainError
from ..shared.service_auth import InternalServiceAuthError, validate_internal_service_request
from .internal_services import product_version_attachment, product_versions


logger = logging.getLogger(__name__)
ALLOWED_INTERNAL_SERVICES = ("product-archive-backend",)


def _failure(request, message, status, code):
    return JsonResponse({
        "ok": False, "code": code, "error": message,
        "requestId": request.internal_request_id,
    }, status=status)


def version_internal_api(view):
    @wraps(view)
    @csrf_exempt
    def wrapped(request, *args, **kwargs):
        request.internal_request_id = str(request.headers.get("X-Request-Id") or "").strip()[:64] or uuid.uuid4().hex
        request.META["HTTP_X_REQUEST_ID"] = request.internal_request_id
        # HttpRequest.headers is cached; Auth must see the same generated trace ID.
        request.__dict__.pop("headers", None)
        try:
            request.internal_service = validate_internal_service_request(
                request, allowed_services=ALLOWED_INTERNAL_SERVICES,
            )
            if request.method != "GET":
                response = _failure(request, "仅支持 GET 读取", 405, "METHOD_NOT_ALLOWED")
                response["Allow"] = "GET"
            else:
                response = view(request, *args, **kwargs)
        except InternalServiceAuthError as exc:
            request.internal_request_id = exc.request_id or request.internal_request_id
            response = _failure(request, str(exc), exc.status_code, exc.code)
        except DomainError as exc:
            response = _failure(request, exc.message, exc.status_code, exc.code)
        except Exception:
            logger.exception("Internal product version read failed: %s (%s)", request.path, request.internal_request_id)
            response = _failure(request, "Internal server error", 500, "INTERNAL_SERVER_ERROR")
        response["X-Request-Id"] = request.internal_request_id
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response

    return wrapped


@version_internal_api
def product_version_list(request, product_archive_id, main_kind=None):
    return JsonResponse({
        "ok": True,
        "data": product_versions(product_archive_id, request.GET, main_kind=main_kind),
        "requestId": request.internal_request_id,
    })


def _attachment_response(request, product_archive_id, version_id, attachment_id, *, download, main_kind=None):
    attachment = product_version_attachment(product_archive_id, version_id, attachment_id, main_kind=main_kind)
    try:
        file_handle = AttachmentService.open_file(attachment)
    except (FileNotFoundError, OSError) as exc:
        raise DomainError("附件文件不存在", code="ATTACHMENT_NOT_FOUND", status_code=404) from exc
    try:
        response = _streaming_response(
            _file_chunks(file_handle),
            actor_user_id=f"service:{request.internal_service['serviceName']}",
            content_type=attachment.content_type or "application/octet-stream",
            content_length=attachment.size_bytes,
        )
        response["Content-Disposition"] = content_disposition_header(download, attachment.original_name)
        response["Cross-Origin-Resource-Policy"] = "same-origin"
        if not download:
            response["X-Frame-Options"] = "SAMEORIGIN"
        response["Content-Security-Policy"] = (
            "sandbox; default-src 'none'; style-src 'unsafe-inline'; "
            "img-src data: blob:; media-src data: blob:; "
            "object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
        )
        # Closing a response without consuming its generator must close storage too.
        response._resource_closers.append(file_handle.close)
        return response
    except Exception:
        file_handle.close()
        raise


@version_internal_api
def product_attachment_preview(request, product_archive_id, version_id, attachment_id, main_kind=None):
    return _attachment_response(request, product_archive_id, version_id, attachment_id, download=False, main_kind=main_kind)


@version_internal_api
def product_attachment_download(request, product_archive_id, version_id, attachment_id, main_kind=None):
    return _attachment_response(request, product_archive_id, version_id, attachment_id, download=True, main_kind=main_kind)
