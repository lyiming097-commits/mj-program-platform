"""Prevent cached clients from reviving retired structural tables."""
import re

from django.http import JsonResponse

from .request_json import read_object


def obsolete_write(path, method, body):
    path = path.rstrip("/").removeprefix("/api/task-management/")
    if method in {"GET", "HEAD", "OPTIONS"}:
        return False
    if (path.startswith(("task-nodes", "tree-nodes", "todo-timeline", "categories/"))
            or path == "settings/categories" or path.startswith("settings/categories/")):
        return True
    if path == "tasks" and method == "POST":
        return True
    if re.fullmatch(r"tasks/\d+/(?:move|todo-category)", path):
        return True
    if re.fullmatch(r"tasks/\d+", path) and method == "DELETE":
        return True
    if re.fullmatch(r"tasks/\d+", path) and method == "PATCH" and {
            "parentId", "parentTaskId", "categoryId", "classificationId", "displayType", "isTask"}.intersection(body):
        return True
    if path == "undo" and not str(body.get("token", "")).startswith("map:"):
        return True
    if path == "task-pool" and body.get("action") != "seen":
        return True
    return False


class DocumentStorageWriteGuard:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path.startswith("/api/task-management/") and request.method not in {"GET", "HEAD", "OPTIONS"}:
            try:
                body = read_object(request) if request.content_type == "application/json" else {}
            except ValueError:
                return JsonResponse({"ok": False, "error": "请求 JSON 格式错误",
                    "message": "请求 JSON 格式错误", "code": "INVALID_JSON"}, status=400)
            if obsolete_write(request.path, request.method, body):
                from .task_document_workspace import enabled
                if enabled():
                    return JsonResponse({"ok": False, "error": "任务脑图已升级，请重新打开页面后再操作",
                        "message": "任务脑图已升级，请重新打开页面后再操作", "code": "DOCUMENT_CLIENT_REQUIRED"}, status=409)
        return self.get_response(request)
