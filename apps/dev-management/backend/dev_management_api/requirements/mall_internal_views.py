from __future__ import annotations

import json
import logging
import uuid
from functools import wraps
from pathlib import Path

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from ..attachments.models import RequirementAttachment
from ..attachments.rate_limit import install_attachment_upload_handler, transfer_user_id
from ..attachments.services import AttachmentService
from ..attachments.views import _file_chunks, _streaming_response
from ..catalogs.product_archive_client import ProductCatalogError, query_product_catalog, product_catalog_taxonomy
from ..shared.exceptions import DomainError
from ..shared.integrations.org_client import AuthOrgClientError, get_auth_organization_snapshot
from ..shared.service_auth import InternalServiceAuthError, validate_internal_service_request
from .development_periods import selectable_development_periods
from .mall_services import (
    MallRequirementService,
    actual_actor,
    attachment_output,
    normalize_feedback_title_prefix,
    normalize_product_archive_id,
    normalize_source_id,
    normalize_proposal_scope,
    proposal_scope_identity,
    requirement_output,
)
from .models import DevelopmentRequirement


ALLOWED_INTERNAL_SERVICES = ("maijie-mall-backend",)
logger = logging.getLogger(__name__)
MALL_IMAGE_TYPES = frozenset({"image/jpeg", "image/png", "image/gif", "image/webp", "image/avif", "image/bmp"})
MALL_IMAGE_EXTENSIONS = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".gif": "image/gif", ".webp": "image/webp", ".avif": "image/avif", ".bmp": "image/bmp",
}


def _request_id(request) -> str:
    request_id = str(request.headers.get("X-Request-Id") or "").strip()[:64] or uuid.uuid4().hex
    request.internal_request_id = request_id
    request.META["HTTP_X_REQUEST_ID"] = request_id
    return request_id


def _success(request, data, *, status=200):
    response = JsonResponse({
        "ok": True,
        "data": data,
        "requestId": request.internal_request_id,
    }, status=status)
    response["X-Request-Id"] = request.internal_request_id
    return response


def _failure(request, message, status, code):
    response = JsonResponse({
        "ok": False,
        "code": code,
        "error": message,
        "requestId": request.internal_request_id,
    }, status=status)
    response["X-Request-Id"] = request.internal_request_id
    return response


def mall_internal_api(view):
    @wraps(view)
    @csrf_exempt
    def wrapped(request, *args, **kwargs):
        request_id = _request_id(request)
        try:
            request.internal_service = validate_internal_service_request(
                request,
                allowed_services=ALLOWED_INTERNAL_SERVICES,
            )
            return view(request, *args, **kwargs)
        except InternalServiceAuthError as exc:
            if exc.request_id:
                request.internal_request_id = exc.request_id
            return _failure(request, str(exc), exc.status_code, exc.code)
        except DomainError as exc:
            return _failure(request, exc.message, exc.status_code, exc.code)
        except ProductCatalogError as exc:
            return _failure(request, str(exc), exc.status_code, exc.code)
        except Exception:
            logger.exception(
                "Unhandled Mall requirement API error: %s %s (%s)",
                request.method,
                request.path,
                request_id,
            )
            return _failure(request, "Internal server error", 500, "INTERNAL_SERVER_ERROR")

    return wrapped


def _json_body(request):
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DomainError("请求正文必须为 JSON 对象", code="INVALID_JSON", status_code=400) from exc
    if not isinstance(payload, dict):
        raise DomainError("请求正文必须为 JSON 对象", code="INVALID_JSON", status_code=400)
    return payload


def _idempotency_key(request) -> str:
    value = str(request.headers.get("Idempotency-Key") or "").strip()
    if not value:
        raise DomainError("缺少 Idempotency-Key", code="IDEMPOTENCY_KEY_REQUIRED", status_code=422)
    if len(value) > 128 or any(ord(character) < 32 or ord(character) == 127 for character in value):
        raise DomainError("Idempotency-Key 无效", code="INVALID_IDEMPOTENCY_KEY", status_code=422)
    return value


def _source_ids(payload) -> list[str]:
    values = payload.get("sourceIds") if isinstance(payload, dict) else None
    if not isinstance(values, list) or not values:
        raise DomainError("sourceIds 必须为非空数组", code="INVALID_SOURCE_IDS", status_code=422)
    result = []
    seen = set()
    for value in values:
        source_id = normalize_source_id(value)
        if source_id in seen:
            continue
        seen.add(source_id)
        result.append(source_id)
    if len(result) > 500:
        raise DomainError("sourceIds 不能超过 500 个", code="SOURCE_IDS_LIMIT_EXCEEDED", status_code=422)
    return result


def _product_archive_ids(value, *, allow_empty=False) -> list[int]:
    values = value if isinstance(value, list) else str(value or "").split(",")
    result = []
    seen = set()
    for raw_value in values:
        text = str(raw_value).strip()
        if not text:
            continue
        try:
            product_id = int(text)
        except (TypeError, ValueError) as exc:
            raise DomainError(
                "productArchiveIds 必须为正整数列表",
                code="INVALID_PRODUCT_ARCHIVE_IDS",
                status_code=422,
            ) from exc
        if product_id <= 0:
            raise DomainError(
                "productArchiveIds 必须为正整数列表",
                code="INVALID_PRODUCT_ARCHIVE_IDS",
                status_code=422,
            )
        if product_id in seen:
            continue
        seen.add(product_id)
        result.append(product_id)
    if not result and not allow_empty:
        raise DomainError(
            "productArchiveIds 必须为非空正整数列表",
            code="INVALID_PRODUCT_ARCHIVE_IDS",
            status_code=422,
        )
    return result


def _source_scopes(payload) -> list[dict] | None:
    if "sources" not in payload:
        return None
    values = payload.get("sources")
    if not isinstance(values, list):
        raise DomainError("sources 必须为数组", code="INVALID_SOURCE_SCOPES", status_code=422)
    result = []
    indexes = {}
    for value in values:
        if not isinstance(value, dict):
            raise DomainError("sources 项必须为对象", code="INVALID_SOURCE_SCOPES", status_code=422)
        source_id = normalize_source_id(value.get("sourceId"))
        raw_product_ids = value.get("productArchiveIds")
        if not isinstance(raw_product_ids, list):
            raise DomainError(
                "sources.productArchiveIds 必须为数组",
                code="INVALID_SOURCE_SCOPES",
                status_code=422,
            )
        product_ids = _product_archive_ids(raw_product_ids, allow_empty=True)
        if source_id in indexes:
            target = result[indexes[source_id]]["productArchiveIds"]
            target.extend(product_id for product_id in product_ids if product_id not in target)
            continue
        indexes[source_id] = len(result)
        result.append({"sourceId": source_id, "productArchiveIds": product_ids})
    if len(result) > 500:
        raise DomainError("sources 不能超过 500 个", code="SOURCE_IDS_LIMIT_EXCEEDED", status_code=422)
    return result


@mall_internal_api
def mall_requirement_taxonomy(request):
    if request.method != "GET":
        return _failure(request, "Method not allowed", 405, "METHOD_NOT_ALLOWED")
    actual_actor(request)
    return _success(request, product_catalog_taxonomy(proposal_scopes=True))


@mall_internal_api
def mall_requirement_metadata(request):
    if request.method != "GET":
        return _failure(request, "Method not allowed", 405, "METHOD_NOT_ALLOWED")
    params = {
        key: request.GET.get(key)
        for key in ("productDomain", "categoryA", "categoryB", "levelFour", "q", "page", "pageSize")
        if request.GET.get(key) not in (None, "")
    }
    params["activeOnly"] = "1"
    return _success(request, query_product_catalog(params))


def _employee_option(item) -> dict | None:
    user_id = str(item.get("userId") or item.get("id") or "").strip()
    if not user_id:
        return None
    name = str(item.get("rawName") or item.get("name") or user_id).strip() or user_id
    departments = []
    for department in item.get("departments") if isinstance(item.get("departments"), list) else []:
        if not isinstance(department, dict):
            continue
        department_id = str(department.get("deptId") or department.get("id") or "").strip()
        department_name = str(department.get("name") or department_id).strip()
        if department_id or department_name:
            departments.append({"id": department_id, "name": department_name})
    return {
        "userId": user_id,
        "name": name,
        "pinyinInitials": str(item.get("pinyinInitials") or item.get("pinyin_initials") or "").strip(),
        "departments": departments,
        "departmentText": " / ".join(
            department["name"] for department in departments if department["name"]
        ),
    }


@mall_internal_api
def mall_requirement_form_options(request):
    if request.method != "GET":
        return _failure(request, "Method not allowed", 405, "METHOD_NOT_ALLOWED")
    actor_user_id, _actor_name = actual_actor(request)
    directory_error = ""
    org_revision = 0
    try:
        _departments, directory_rows, org_revision = get_auth_organization_snapshot()
        employees = [option for row in directory_rows if (option := _employee_option(row))]
        employees.sort(key=lambda item: (item["name"], item["userId"]))
    except AuthOrgClientError as exc:
        employees = []
        directory_error = str(exc) or "人员目录暂时不可用"

    development_periods = [
        {
            "value": f"{year}-{month:02d}",
            "label": f"{year}年{month:02d}月",
            "devYear": year,
            "devMonth": f"{month}月",
        }
        for year, month in selectable_development_periods()
    ]
    return _success(request, {
        "requirementTypes": [
            {"value": value, "label": value}
            for value in DevelopmentRequirement.REQUIREMENT_TYPE_CHOICES
        ],
        "priorities": [
            {"value": value, "label": label}
            for value, label in DevelopmentRequirement.PRIORITY_CHOICES
        ],
        "defaultPriority": DevelopmentRequirement._meta.get_field("priority").default,
        "developmentPeriods": development_periods,
        "employees": employees,
        "defaultOwnerUserId": (
            actor_user_id
            if any(item["userId"] == actor_user_id for item in employees)
            else ""
        ),
        "orgRevision": org_revision,
        "directoryError": directory_error,
    })


@mall_internal_api
def mall_requirement_title_sequence(request):
    if request.method != "POST":
        return _failure(request, "Method not allowed", 405, "METHOD_NOT_ALLOWED")
    actual_actor(request)
    payload = _json_body(request)
    scope_identity = proposal_scope_identity(normalize_proposal_scope(payload))
    title_prefix = normalize_feedback_title_prefix(payload.get("titlePrefix"))
    return _success(
        request,
        MallRequirementService.title_identity(scope_identity, title_prefix),
    )


@mall_internal_api
def mall_requirements(request):
    if request.method == "POST":
        origin, idempotent = MallRequirementService.create(
            payload=_json_body(request),
            idempotency_key=_idempotency_key(request),
            request=request,
        )
        return _success(
            request,
            requirement_output(
                origin.requirement,
                source_id=origin.source_id,
                idempotent=idempotent,
            ),
            status=200 if idempotent else 201,
        )
    if request.method == "GET":
        actor_user_id, _actor_name = actual_actor(request)
        source_id = normalize_source_id(request.GET.get("sourceId"))
        product_archive_ids = _product_archive_ids(
            request.GET.get("productArchiveIds"),
            allow_empty=True,
        )
        scope = str(request.GET.get("scope") or "mine").strip().lower()
        if scope not in {"mine", "all"}:
            raise DomainError("scope 仅支持 mine 或 all", code="INVALID_MALL_REQUIREMENT_SCOPE", status_code=422)
        rows = MallRequirementService.list(
            source_id=source_id,
            product_archive_ids=product_archive_ids,
            scope=scope,
            actor_user_id=actor_user_id,
        )
        return _success(request, {
            "items": [requirement_output(item, source_id=source_id) for item in rows],
        })
    return _failure(request, "Method not allowed", 405, "METHOD_NOT_ALLOWED")


@mall_internal_api
def mall_requirement_detail(request, requirement_id):
    if request.method not in {"GET", "DELETE"}:
        return _failure(request, "Method not allowed", 405, "METHOD_NOT_ALLOWED")
    actual_actor(request)
    source_id = normalize_source_id(request.GET.get("sourceId"))
    product_archive_ids = _product_archive_ids(request.GET.get("productArchiveIds"), allow_empty=True)
    if request.method == "DELETE":
        return _success(request, MallRequirementService.delete(
            requirement_id=requirement_id,
            source_id=source_id,
            product_archive_ids=product_archive_ids,
            request=request,
        ))
    item = MallRequirementService.detail(
        requirement_id=requirement_id, source_id=source_id, product_archive_ids=product_archive_ids,
    )
    return _success(request, requirement_output(item, source_id=source_id))


@mall_internal_api
def mall_requirement_resubmit(request, requirement_id):
    if request.method != "POST":
        return _failure(request, "Method not allowed", 405, "METHOD_NOT_ALLOWED")
    if not str(request.META.get("CONTENT_TYPE") or "").lower().startswith("multipart/form-data;"):
        raise DomainError("重提表单必须使用 multipart", code="INVALID_MALL_RESUBMISSION", status_code=422)
    try:
        content_length = int(request.META.get("CONTENT_LENGTH") or 0)
    except (ValueError, TypeError) as exc:
        raise DomainError("请求长度无效", code="INVALID_MALL_RESUBMISSION", status_code=422) from exc
    if content_length <= 0:
        raise DomainError("请求长度无效", code="INVALID_MALL_RESUBMISSION", status_code=422)
    if content_length > 200 * 1024 * 1024:
        raise DomainError("重提附件总量不能超过 200 MiB", code="MALL_RESUBMISSION_TOO_LARGE", status_code=413)
    install_attachment_upload_handler(request)
    if set(request.POST) != {"payload"} or len(request.POST.getlist("payload")) != 1 or set(request.FILES) - {"file"}:
        raise DomainError("重提表单格式无效", code="INVALID_MALL_RESUBMISSION", status_code=422)
    try:
        payload = json.loads(request.POST["payload"])
    except (ValueError, TypeError) as exc:
        raise DomainError("重提内容必须为 JSON 对象", code="INVALID_MALL_RESUBMISSION", status_code=422) from exc
    if not isinstance(payload, dict):
        raise DomainError("重提内容必须为 JSON 对象", code="INVALID_MALL_RESUBMISSION", status_code=422)
    source_id = normalize_source_id(request.GET.get("sourceId"))
    item = MallRequirementService.resubmit(
        requirement_id=requirement_id,
        source_id=source_id,
        product_archive_ids=_product_archive_ids(request.GET.get("productArchiveIds"), allow_empty=True),
        payload=payload,
        files=request.FILES.getlist("file"),
        request=request,
    )
    return _success(request, requirement_output(item, source_id=source_id))


@mall_internal_api
def mall_requirement_status_records(request):
    if request.method != "POST":
        return _failure(request, "Method not allowed", 405, "METHOD_NOT_ALLOWED")
    payload = _json_body(request)
    source_scopes = _source_scopes(payload)
    source_ids = (
        [scope["sourceId"] for scope in source_scopes]
        if source_scopes is not None
        else _source_ids(payload)
    )
    rows = MallRequirementService.status_records(source_ids, source_scopes)
    return _success(request, {"items": rows})


@mall_internal_api
def mall_requirement_attachments(request, requirement_id):
    if request.method != "POST":
        return _failure(request, "Method not allowed", 405, "METHOD_NOT_ALLOWED")
    install_attachment_upload_handler(request)
    files = request.FILES.getlist("file")
    if len(files) != 1 or len(request.FILES) != 1:
        raise DomainError("必须且只能上传一个 file 文件", code="ATTACHMENT_FILE_REQUIRED", status_code=422)
    attachment = MallRequirementService.upload_attachment(
        requirement_id=requirement_id,
        uploaded_file=files[0],
        request=request,
    )
    return _success(request, attachment_output(attachment), status=201)


@mall_internal_api
def mall_requirement_attachment_image(request, requirement_id, attachment_id):
    if request.method != "GET":
        return _failure(request, "Method not allowed", 405, "METHOD_NOT_ALLOWED")
    actual_actor(request)
    item = MallRequirementService.detail(
        requirement_id=requirement_id,
        source_id=normalize_source_id(request.GET.get("sourceId")),
        product_archive_ids=_product_archive_ids(request.GET.get("productArchiveIds"), allow_empty=True),
    )
    from .product_transfer import active_requirement
    item = active_requirement(item)
    attachment = item.attachment_links.select_related("attachment").filter(
        attachment_id=attachment_id, attachment__deleted_at__isnull=True,
    ).first()
    if attachment is None:
        raise DomainError("提议图片不存在", code="MALL_REQUIREMENT_IMAGE_NOT_FOUND", status_code=404)
    attachment = attachment.attachment
    content_type = (attachment.content_type or "").split(";", 1)[0].strip().lower()
    if content_type in {"", "application/octet-stream"}:
        content_type = MALL_IMAGE_EXTENSIONS.get(Path(attachment.original_name).suffix.lower(), "")
    if content_type not in MALL_IMAGE_TYPES:
        raise DomainError("提议图片不存在", code="MALL_REQUIREMENT_IMAGE_NOT_FOUND", status_code=404)
    try:
        file_handle = AttachmentService.open_file(attachment)
    except (FileNotFoundError, OSError) as exc:
        raise DomainError("提议图片不存在", code="MALL_REQUIREMENT_IMAGE_NOT_FOUND", status_code=404) from exc
    response = _streaming_response(
        _file_chunks(file_handle), actor_user_id=transfer_user_id(request),
        content_type=content_type, content_length=attachment.size_bytes,
    )
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response


__all__ = [
    "mall_requirement_attachment_image",
    "mall_requirement_attachments",
    "mall_requirement_detail",
    "mall_requirement_resubmit",
    "mall_requirement_form_options",
    "mall_requirement_metadata",
    "mall_requirement_status_records",
    "mall_requirement_title_sequence",
    "mall_requirements",
]
