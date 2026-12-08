from __future__ import annotations

import json

from django.core.exceptions import RequestDataTooBig
from django.db import connection, transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods

from .models import WorkspaceDocument
from .workspace_schema import (
    WORKSPACE_FIELDS,
    WORKSPACE_LIST_FIELDS,
    WORKSPACE_MAX_BYTES,
    WORKSPACE_MAX_DEPTH,
    WORKSPACE_NUMBER_FIELDS,
    WORKSPACE_OBJECT_FIELDS,
    WORKSPACE_SCHEMA_VERSION,
    default_workspace_data,
    normalize_workspace_data,
    validate_workspace_data,
    workspace_json_schema,
)


API_VERSION = "1"
WORKSPACE_KEY = "default"
POSTGRES_WORKSPACE_LOCK_ID = 7_052_111_001
WORKSPACE_ACTOR_MAX_LENGTH = int(
    WorkspaceDocument._meta.get_field("updated_by").max_length or 128
)


def _json_response(payload: dict, *, status: int = 200, revision=None) -> JsonResponse:
    response = JsonResponse(payload, status=status)
    response["Cache-Control"] = "no-store"
    if revision is not None:
        response["ETag"] = f'"{revision}"'
    return response


def _error(message: str, *, status: int, code: str, **extra) -> JsonResponse:
    payload = {"ok": False, "error": message, "code": code}
    payload.update(extra)
    return _json_response(payload, status=status, revision=extra.get("revision"))


def _workspace_too_large() -> JsonResponse:
    return _error(
        "工作区数据超过 8 MB 限制",
        status=413,
        code="WORKSPACE_TOO_LARGE",
    )


def _request_body(request) -> tuple[bytes | None, JsonResponse | None]:
    content_type = str(request.content_type or "").lower()
    if content_type != "application/json":
        return None, _error(
            "请求必须使用 application/json",
            status=415,
            code="UNSUPPORTED_MEDIA_TYPE",
        )
    try:
        content_length = int(request.META.get("CONTENT_LENGTH") or 0)
    except (TypeError, ValueError):
        content_length = 0
    if content_length > WORKSPACE_MAX_BYTES:
        return None, _workspace_too_large()
    try:
        body = request.body
    except RequestDataTooBig:
        return None, _workspace_too_large()
    if len(body) > WORKSPACE_MAX_BYTES:
        return None, _workspace_too_large()
    return body, None


def _json_object(body: bytes) -> dict | None:
    def reject_constant(value):
        raise ValueError(f"invalid JSON constant: {value}")

    try:
        payload = json.loads(
            body.decode("utf-8") or "{}",
            parse_constant=reject_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError):
        return None
    return payload if isinstance(payload, dict) else None


def _request_payload(request) -> tuple[dict | None, JsonResponse | None]:
    body, size_error = _request_body(request)
    if size_error:
        return None, size_error
    payload = _json_object(body or b"")
    if payload is None:
        return None, _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    return payload, None


def _expected_revision(payload: dict) -> tuple[int | None, JsonResponse | None]:
    value = payload.get("revision")
    if "revision" not in payload or value is None or value == "":
        return None, _error(
            "缺少工作区版本，请刷新后重试",
            status=400,
            code="REVISION_REQUIRED",
        )
    if isinstance(value, bool):
        return None, _error("工作区版本格式错误", status=400, code="INVALID_REVISION")
    try:
        revision = int(value)
    except (TypeError, ValueError):
        return None, _error("工作区版本格式错误", status=400, code="INVALID_REVISION")
    if revision < 0 or str(value).strip() != str(revision):
        return None, _error("工作区版本格式错误", status=400, code="INVALID_REVISION")
    return revision, None


def _normalized_actor_text(value) -> str:
    text = str(value or "").replace("\x00", "")
    text = text.encode("utf-8", errors="replace").decode("utf-8")
    return " ".join(text.split())[:WORKSPACE_ACTOR_MAX_LENGTH]


def _workspace_actor(request) -> str:
    for value in (
        getattr(request, "auth_actor_name", ""),
        getattr(request, "auth_user_name", ""),
        getattr(request, "auth_actor_user_id", ""),
        getattr(request, "auth_user_id", ""),
    ):
        actor = _normalized_actor_text(value)
        if actor:
            return actor
    return ""


def _can_reset_workspace(request) -> bool:
    return getattr(request, "auth_can_use_system_admin", False) is True


def _workspace_payload(document: WorkspaceDocument | None) -> dict:
    if document is None:
        return {
            "data": default_workspace_data(),
            "revision": "0",
            "schemaVersion": WORKSPACE_SCHEMA_VERSION,
            "updatedAt": "",
            "updatedBy": "",
        }
    return {
        "data": normalize_workspace_data(document.data),
        "revision": str(document.revision),
        "schemaVersion": document.schema_version,
        "updatedAt": document.updated_at.isoformat() if document.updated_at else "",
        "updatedBy": document.updated_by,
    }


def _workspace_response(document: WorkspaceDocument | None, *, ok=False) -> JsonResponse:
    payload = _workspace_payload(document)
    if ok:
        payload["ok"] = True
    return _json_response(payload, revision=payload["revision"])


def _validate_envelope(payload: dict, *, allowed_fields: set[str]) -> JsonResponse | None:
    unknown = sorted(set(payload) - allowed_fields)
    if not unknown:
        return None
    return _error(
        f"请求包含未知字段：{'、'.join(unknown[:5])}",
        status=400,
        code="INVALID_WORKSPACE",
    )


def _lock_workspace_row() -> WorkspaceDocument | None:
    # The advisory lock covers the initial write before a row exists. Once it
    # exists, select_for_update provides the normal row-level serialization.
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [POSTGRES_WORKSPACE_LOCK_ID])
    return WorkspaceDocument.objects.select_for_update().filter(key=WORKSPACE_KEY).first()


def _persist_workspace(request, *, expected_revision: int, data: dict) -> JsonResponse:
    with transaction.atomic():
        document = _lock_workspace_row()
        current_revision = document.revision if document else 0
        if expected_revision != current_revision:
            return _error(
                "工作区已被其他用户更新，请刷新后重试",
                status=409,
                code="REVISION_CONFLICT",
                revision=str(current_revision),
            )
        if document is None:
            document = WorkspaceDocument(key=WORKSPACE_KEY)
        document.schema_version = WORKSPACE_SCHEMA_VERSION
        document.revision = current_revision + 1
        document.data = data
        document.updated_by = _workspace_actor(request)
        document.save()
    return _workspace_response(document, ok=True)


def _replace_workspace(request, payload: dict) -> JsonResponse:
    envelope_error = _validate_envelope(payload, allowed_fields={"revision", "data"})
    if envelope_error:
        return envelope_error
    expected_revision, revision_error = _expected_revision(payload)
    if revision_error:
        return revision_error
    try:
        validated = validate_workspace_data(payload.get("data"), partial=False)
    except ValueError as exc:
        return _error(str(exc), status=400, code="INVALID_WORKSPACE")
    return _persist_workspace(
        request,
        expected_revision=expected_revision,
        data=normalize_workspace_data(validated),
    )


def _patch_workspace(request, payload: dict) -> JsonResponse:
    envelope_error = _validate_envelope(payload, allowed_fields={"revision", "data"})
    if envelope_error:
        return envelope_error
    expected_revision, revision_error = _expected_revision(payload)
    if revision_error:
        return revision_error
    try:
        changes = validate_workspace_data(payload.get("data"), partial=True)
    except ValueError as exc:
        return _error(str(exc), status=400, code="INVALID_WORKSPACE")

    with transaction.atomic():
        document = _lock_workspace_row()
        current_revision = document.revision if document else 0
        if expected_revision != current_revision:
            return _error(
                "工作区已被其他用户更新，请刷新后重试",
                status=409,
                code="REVISION_CONFLICT",
                revision=str(current_revision),
            )
        data = normalize_workspace_data(document.data if document else None)
        data.update(changes)
        try:
            data = normalize_workspace_data(validate_workspace_data(data))
        except ValueError as exc:
            return _error(str(exc), status=400, code="INVALID_WORKSPACE")
        if document is None:
            document = WorkspaceDocument(key=WORKSPACE_KEY)
        document.schema_version = WORKSPACE_SCHEMA_VERSION
        document.revision = current_revision + 1
        document.data = data
        document.updated_by = _workspace_actor(request)
        document.save()
    return _workspace_response(document, ok=True)


@require_GET
def health(_request):
    return _json_response({"ok": True})


@require_GET
def health_live(_request):
    return _json_response({"ok": True})


@require_GET
def health_ready(_request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        return _json_response(
            {
                "ok": False,
                "code": "DATABASE_UNAVAILABLE",
                "database": "unavailable",
            },
            status=503,
        )
    return _json_response({"ok": True, "database": "ok"})


@require_GET
def session(request):
    return _json_response({
        "ok": True,
        "userId": request.auth_user_id,
        "name": request.auth_user_name,
        "actorUserId": request.auth_actor_user_id,
        "actorName": request.auth_actor_name,
        "isProxying": request.auth_is_proxy,
        "canUseSystemAdmin": request.auth_can_use_system_admin,
    })


@require_GET
def bootstrap(request):
    document = WorkspaceDocument.objects.filter(key=WORKSPACE_KEY).first()
    workspace_payload = _workspace_payload(document)
    return _json_response(
        {
            "apiVersion": API_VERSION,
            "app": {
                "id": "production-order-new",
                "name": "商务管理系统",
            },
            "workspace": workspace_payload,
            "workspaceSchema": workspace_json_schema(),
            "capabilities": {
                "workspace": {
                    "put": True,
                    "patch": True,
                    "reset": _can_reset_workspace(request),
                },
            },
        },
        revision=workspace_payload["revision"],
    )


@require_GET
def workspace_schema(_request):
    return _json_response(
        {
            "apiVersion": API_VERSION,
            "schema": workspace_json_schema(),
            "defaults": default_workspace_data(),
            "limits": {
                "maxBytes": WORKSPACE_MAX_BYTES,
                "maxDepth": WORKSPACE_MAX_DEPTH,
            },
        },
    )


@csrf_exempt
@require_http_methods(["GET", "PUT", "PATCH"])
def workspace(request):
    if request.method == "GET":
        document = WorkspaceDocument.objects.filter(key=WORKSPACE_KEY).first()
        return _workspace_response(document)

    payload, payload_error = _request_payload(request)
    if payload_error:
        return payload_error
    if request.method == "PATCH":
        return _patch_workspace(request, payload)
    return _replace_workspace(request, payload)


@csrf_exempt
@require_http_methods(["POST"])
def workspace_reset(request):
    if not _can_reset_workspace(request):
        return _error(
            "仅非代理系统管理员可以重置工作区",
            status=403,
            code="WORKSPACE_RESET_FORBIDDEN",
        )
    payload, payload_error = _request_payload(request)
    if payload_error:
        return payload_error
    envelope_error = _validate_envelope(payload, allowed_fields={"revision"})
    if envelope_error:
        return envelope_error
    expected_revision, revision_error = _expected_revision(payload)
    if revision_error:
        return revision_error
    return _persist_workspace(
        request,
        expected_revision=expected_revision,
        data=default_workspace_data(),
    )
