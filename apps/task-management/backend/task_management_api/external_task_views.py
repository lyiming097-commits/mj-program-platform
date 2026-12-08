"""Authenticated API facade for the external-task foundation."""
from functools import wraps

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from . import external_tasks as service, external_task_provider as transport
from .models import ExternalTaskSyncState, ExternalTaskAccess, ExternalTaskOperation
from .request_json import read_object
from .task_permissions import TaskDomainError
from .archive_snapshots import archive_file_scope


def endpoint(methods):
    def decorate(function):
        @csrf_exempt
        @require_http_methods(methods)
        @archive_file_scope
        @wraps(function)
        def view(request, *args, **kwargs):
            try:
                transport.context(request)  # trusted platform middleware identity
                payload = read_object(request) if request.method == "POST" else {}
                result = function(request, payload, *args, **kwargs)
                return JsonResponse({"ok": True, **result})
            except ValueError:
                return JsonResponse({"ok": False, "code": "INVALID_REQUEST", "message": "请求格式错误"}, status=400)
            except TaskDomainError as exc:
                return JsonResponse({"ok": False, "code": exc.code, "message": exc.message}, status=exc.status)
        return view
    return decorate


@endpoint(["GET"])
def sources(request, payload):
    who = transport.context(request)
    states = {row.app_id: row for row in ExternalTaskSyncState.objects.filter(
        user_id=who["userId"], actor_id=who["actorId"])}
    return {"protocolVersion": 1, "sources": [{"appId": app, "name": config.get("name", app),
        "syncedAt": states[app].synced_at.isoformat() if app in states and states[app].synced_at else None}
        for app, config in transport.providers().items() if isinstance(config, dict) and config.get("enabled", True)]}


@endpoint(["POST"])
def sync(request, payload, app_id):
    if set(payload) - {"reset"} or type(payload.get("reset", False)) is not bool:
        raise ValueError()
    return service.sync(request, app_id, reset=payload.get("reset", False))


@endpoint(["POST"])
def lookup(request, payload, app_id):
    if set(payload) != {"ids"}:
        raise ValueError()
    bindings = service.lookup(request, app_id, payload["ids"])
    return {"items": [{"sourceTaskId": row.external_id, "taskId": str(row.task_id)} for row in bindings
                      if service.access_for(request, row.task)]}


@endpoint(["GET"])
def cached_tasks(request, payload, app_id):
    from . import task_views as api
    transport.provider(app_id)
    after = int(request.GET.get("after", "0"))
    if after < 0 or after >= 2**63:
        raise ValueError()
    ids = [pk for pk, grant in service.grants(request).items() if grant.binding.app_id == app_id and pk > after]
    tasks = list(api._task_queryset().filter(pk__in=ids).order_by("pk")[:101])
    return {"items": [api._serialize_task(task, request, include_legacy_structure=False) for task in tasks[:100]],
            "hasMore": len(tasks) > 100, "nextAfter": str(tasks[99].pk) if len(tasks) > 100 else None}


@endpoint(["POST"])
def renew(request, payload, app_id):
    """Renew only this exact caller's previously discovered source identities.

    Expired grants cannot read cached content, but must still be refreshable.
    Incremental sync alone cannot renew an unchanged source task.
    """
    transport.provider(app_id)
    who = transport.context(request)
    after = payload.get("after", "0")
    if set(payload) - {"after"} or not isinstance(after, str) or not after.isascii() or not after.isdigit() or len(after) > 19 or int(after) >= 2**63:
        raise ValueError()
    rows = list(ExternalTaskAccess.objects.filter(user_id=who["userId"], actor_id=who["actorId"],
        binding__app_id=app_id, binding__deleted=False, binding_id__gt=int(after))
        .order_by("binding_id").values("binding_id", "binding__external_id")[:101])
    if rows:
        service.lookup(request, app_id, [row["binding__external_id"] for row in rows[:100]])
    return {"hasMore": len(rows) > 100, "nextAfter": str(rows[99]["binding_id"]) if len(rows) > 100 else None,
            **service.refresh_metadata(request)}


@endpoint(["POST"])
def command(request, payload, task_id):
    if set(payload) != {"operationId", "expectedVersion", "command"}:
        raise ValueError()
    return service.execute(request, task_id, payload["operationId"], payload["expectedVersion"], payload["command"])


@endpoint(["POST"])
def operation(request, payload, operation_id):
    if payload:
        raise ValueError()
    return service.operation_result(request, operation_id)


@endpoint(["GET"])
def pending_operations(request, payload, task_id):
    who = transport.context(request)
    # Receipts belong to the exact user/actor, even if a successful source
    # reassignment removed visibility before its response reached the browser.
    rows = ExternalTaskOperation.objects.filter(binding__task_id=task_id,
        user_id=who["userId"], actor_id=who["actorId"], state="pending").order_by("created_at")[:100]
    return {"items": [service.operation_payload(row) for row in rows]}


@endpoint(["POST"])
def locate(request, payload, task_id):
    if payload:
        raise ValueError()
    return service.locate(request, task_id)
