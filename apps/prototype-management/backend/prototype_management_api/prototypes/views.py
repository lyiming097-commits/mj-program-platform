from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods
from ..access.permission_service import APP_PERMISSION_ADMIN
from ..shared.errors import domain_errors
from ..shared.http import _body, _error
from .permissions import _authorize
from .queries import _get_requirement, requirement_list
from .serializers import _detail_json, _requirement_json
from . import services, version_services, attachments


@csrf_exempt
@require_http_methods(["GET", "POST"])
@domain_errors
def requirements(request):
    deleted = request.GET.get("deleted") == "1"
    permission, denied = _authorize(request, edit=request.method == "POST", admin=deleted)
    if denied is not None:
        return denied
    if request.method == "POST":
        payload = _body(request)
        if payload is None:
            return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
        item = services.create_requirement(payload, request)
        return JsonResponse({"ok": True, "item": _detail_json(item, permission)}, status=201)
    rows, latest, pagination = requirement_list(request.GET, deleted=deleted)
    return JsonResponse({"items": [_requirement_json(row, latest=latest.get(row.latest_id),
                                                   version_count=row.version_count) for row in rows], **pagination})


@csrf_exempt
@require_http_methods(["GET", "PATCH", "DELETE"])
@domain_errors
def requirement_item(request, requirement_id):
    permission, denied = _authorize(request, edit=request.method == "PATCH", admin=request.method == "DELETE")
    if denied is not None:
        return denied
    if request.method == "GET":
        item = _get_requirement(requirement_id)
        if item is None or (item.deleted_at and permission != APP_PERMISSION_ADMIN):
            return _error("原型或版本不存在", status=404, code="NOT_FOUND")
        return JsonResponse({"item": _detail_json(item, permission)})
    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    item = services.change_requirement(requirement_id, payload, request)
    return JsonResponse({"ok": True, "item": _detail_json(item, permission)})


@csrf_exempt
@require_http_methods(["POST"])
@domain_errors
def requirement_restore(request, requirement_id):
    permission, denied = _authorize(request, admin=True)
    if denied is not None:
        return denied
    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    item = services.restore_requirement(requirement_id, payload, request)
    return JsonResponse({"ok": True, "item": _detail_json(item, permission)})


@csrf_exempt
@require_http_methods(["POST"])
@domain_errors
def version_create(request, requirement_id):
    permission, denied = _authorize(request, edit=True)
    if denied is not None:
        return denied
    item = version_services.version_create(request, requirement_id)
    return JsonResponse({"ok": True, "item": _detail_json(item, permission)}, status=201)


@csrf_exempt
@require_http_methods(["POST"])
@domain_errors
def version_update(request, requirement_id, version_id):
    permission, denied = _authorize(request, edit=True)
    if denied is not None:
        return denied
    item = version_services.version_update(request, requirement_id, version_id)
    return JsonResponse({"ok": True, "item": _detail_json(item, permission)})


@csrf_exempt
@require_http_methods(["POST"])
@domain_errors
def version_architecture_images(request, requirement_id, version_id):
    permission, denied = _authorize(request, edit=True)
    if denied is not None:
        return denied
    item = version_services.version_architecture_images(request, requirement_id, version_id)
    return JsonResponse({"ok": True, "item": _detail_json(item, permission)})


@csrf_exempt
@require_http_methods(["PATCH", "DELETE", "POST"])
@domain_errors
def version_item(request, requirement_id, version_id, *, restoring=False):
    if (request.method == "POST") != restoring:
        return _error("不支持此请求方法", status=405, code="METHOD_NOT_ALLOWED")
    permission, denied = _authorize(request, edit=request.method == "PATCH", admin=request.method != "PATCH")
    if denied is not None:
        return denied
    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    item = version_services.version_item(request, requirement_id, version_id, payload, restoring=restoring)
    return JsonResponse({"ok": True, "item": _detail_json(item, permission)})


@require_GET
@domain_errors
def attachment_download(request, attachment_id):
    _permission, denied = _authorize(request)
    return denied if denied is not None else attachments.download_attachment(attachment_id)
