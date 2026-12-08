"""Authenticated BFF; source school records and files remain in the source service."""
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from django.http import HttpResponse, JsonResponse, StreamingHttpResponse
from django.views.decorators.csrf import csrf_exempt
from platform_auth.client import extract_request_auth_token
from ..access.permission_service import get_request_app_permission, can_manage_linked_accounts
from ..shared.integrations.org_client import AuthOrgClientError
from ..shared.http import _error

UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
SUMMARY_ROUTES = {
    rf"projects/{UUID}/proposal-ai-summaries": {"GET", "POST"},
    rf"projects/{UUID}/proposal-ai-summaries/{UUID}": {"GET", "DELETE"},
    rf"projects/{UUID}/proposal-ai-summaries/{UUID}/revisions": {"GET", "POST"},
    rf"projects/{UUID}/proposal-ai-summaries/{UUID}/apply(?:/preview)?": {"POST"},
    rf"proposals/{UUID}/ai-rewrites": {"GET", "POST"},
    rf"proposals/{UUID}/ai-rewrites/{UUID}": {"GET", "DELETE"},
}
CHANGE_ROUND_ROUTES = {
    r"proposal-review/projects": {"GET"},
    rf"projects/{UUID}/proposal-review": {"GET", "PATCH"},
    rf"projects/{UUID}/proposal-review/start": {"POST"},
    rf"projects/{UUID}/proposal-review/summary-history(?:/{UUID}/result)?": {"GET"},
    rf"proposals/{UUID}/automatic-rewrite/retry": {"POST"},
    rf"projects/{UUID}/change-rounds": {"GET", "POST"},
    rf"projects/{UUID}/change-rounds/scope": {"GET"},
    rf"change-rounds/{UUID}": {"GET", "PATCH"},
    rf"change-rounds/{UUID}/(?:summarize|start|pause|retry|skip|cancel|accept|rebuild|deliver)": {"POST"},
}
BUILD_RESOURCES = rf"build-artifacts/{UUID}/files/(?:batch|{UUID}/content)"
BUILD_STREAM = rf"build-runs/{UUID}/stream"
PUBLIC_DATA = rf"(?:build-artifacts|attachments)/{UUID}/public-data"
BUILD_ROUTES = {
    rf"projects/{UUID}/build-sessions": {"GET", "POST"},
    rf"build-sessions/{UUID}": {"GET", "PATCH", "DELETE"},
    rf"build-sessions/{UUID}/(?:runs|discussions)": {"POST"},
    rf"build-runs/{UUID}": {"GET"},
    BUILD_STREAM: {"GET"},
    rf"build-runs/{UUID}/(?:cancel|retry|confirm|answers|steer)": {"POST"},
    rf"build-artifacts/{UUID}(?:/manifest)?": {"GET"},
    rf"build-artifacts/{UUID}/public-data": {"GET"},
    BUILD_RESOURCES: {"GET"},
    rf"build-deliveries/{UUID}": {"GET", "POST"},
}
ROUTES = [
    *BUILD_ROUTES.items(),
    (rf"attachments/{UUID}/public-data", {"GET"}),
    (rf"attachments/{UUID}/proposal-locations", {"GET"}),
    (rf"attachments/{UUID}/annotation-scenes", {"POST"}),
    (rf"annotation-scenes/{UUID}", {"GET", "DELETE"}),
    (rf"annotation-scenes/{UUID}/content", {"GET"}),
    (rf"projects/{UUID}/repository", {"GET", "PUT"}),
    (rf"projects/{UUID}/repository/(?:check|import)", {"POST"}),
    (rf"repository-operations/{UUID}", {"GET"}),
    (rf"repository-operations/{UUID}/(?:retry|cancel)", {"POST"}),
    (r'mcp-grants(?:/options)?', {'GET'}),
    (rf'mcp-grants/oauth-requests/{UUID}', {'GET', 'POST'}),
    (rf'mcp-grants/{UUID}', {'DELETE'}),
    (rf"attachments/{UUID}/thumbnail(?:/content)?", {"GET"}),
    (rf"attachments/{UUID}/thumbnail/retry", {"POST"}),
    (rf"projects/{UUID}/school-sharing", {"GET", "PUT"}),
    (rf"projects/{UUID}/proposal-settings", {"PUT"}),
    (rf"projects/{UUID}/iteration-workspace", {"GET"}),
    (rf"projects/{UUID}/iteration-proposals", {"GET", "POST"}),
    (rf"projects/{UUID}/collaboration-members", {"GET", "PUT"}),
    (rf"iteration-proposals/{UUID}", {"GET", "PATCH"}),
    (rf"iteration-proposals/{UUID}/activities", {"GET"}),
    (rf"iteration-proposals/{UUID}/(?:submit-review|review|generate-preview|cancel-preview|merge|archive|copy|sync)", {"POST"}),
    (r"proposals/batch", {"POST"}),
    (r"speech/transcriptions", {"POST"}),
    (rf"projects/{UUID}/prototype-folders", {"POST"}),
    (rf"prototype-folders/{UUID}", {"GET", "DELETE"}),
    (rf"prototype-folders/{UUID}/files", {"POST"}),
    (rf"attachments/{UUID}/manifest", {"GET"}),
    (rf"attachments/{UUID}/proposal-export", {"GET", "POST"}),
    (rf"attachments/{UUID}/files/batch", {"GET"}),
    (rf"attachments/{UUID}/files/{UUID}/content", {"GET"}),
    (r"linked-accounts|linked-accounts/mine", {"GET", "POST", "PATCH"}),
    (r"linked-accounts/mine/password", {"POST"}),
    (r"linked-accounts/people", {"GET"}),
    (rf"linked-accounts/{UUID}", {"GET", "PATCH"}),
    (rf"linked-accounts/{UUID}/reset-password", {"POST"}),
    (r"session|directory|directory/employees|directory/departments|directory/proposal-creators|directory/proposal-assignees|projects/options|proposals/summary", {"GET"}),
    (r"schools|accounts|projects|proposals", {"GET", "POST"}),
    (rf"(?:schools|accounts|projects)/{UUID}", {"GET", "PATCH"}),
    (rf"(?:proposals|attachments)/{UUID}", {"GET"}),
    (rf"versions/{UUID}", {"GET", "PATCH"}),
    (rf"projects/{UUID}/versions", {"GET", "POST"}),
    (rf"projects/{UUID}/(?:school-assignees|proposal-assignees)", {"GET"}),
    (rf"projects/{UUID}/(?:delete|restore|purge)", {"POST"}),
    (rf"versions/{UUID}/(?:delete|restore|purge)|accounts/{UUID}/reset-password", {"POST"}),
    (rf"proposals/{UUID}/(?:accept|assign|complete|confirm|reopen|return|resubmit|execution-revisions|delete)", {"POST"}),
    (rf"attachments/{UUID}/content", {"GET"}),
]


def _secret():
    path = os.getenv("AUTH_SERVICE_INTROSPECTION_SECRET_FILE", "")
    if path:
        try:
            with open(path, encoding="utf-8") as stream:
                return stream.read().strip()
        except OSError:
            return ""
    # The shared platform bootstrap materializes a Secret into process environment.
    return os.getenv("AUTH_SERVICE_INTROSPECTION_SECRET", "").strip()


def authorize(request):
    """Shared server-derived platform permission, including local integration metadata."""
    if not getattr(request, "auth_user_id", "") or not extract_request_auth_token(request):
        return None, _error("请先登录平台", status=401, code="UNAUTHORIZED")
    try:
        permission = get_request_app_permission(request)
    except AuthOrgClientError:
        return None, _error("暂时无法读取应用权限", status=503, code="AUTH_ORG_UNAVAILABLE")
    if permission != "admin":
        return None, _error("当前账号无权执行此操作", status=403, code="FORBIDDEN")
    return permission, None


def forward(request, resource, permission, *, method=None, include_query=True, query_params=None):
    """Forward with server credentials, also used to validate source project access."""
    method = method or request.method
    write = method not in {"GET", "HEAD", "OPTIONS"}
    annotation_scene = bool(re.fullmatch(rf"attachments/{UUID}/annotation-scenes|annotation-scenes/{UUID}(?:/content)?", resource))
    build = any(re.fullmatch(path, resource) for path in BUILD_ROUTES)
    change_round = any(re.fullmatch(path, resource) for path in CHANGE_ROUND_ROUTES)
    public_data = bool(re.fullmatch(PUBLIC_DATA, resource))

    def private_scene_response(response):
        if build or change_round or annotation_scene or public_data or resource.endswith("/proposal-locations") or any(re.fullmatch(path, resource) for path in SUMMARY_ROUTES):
            response["Cache-Control"] = "private, no-store"
        return response

    base = os.getenv("SCHOOL_PROPOSAL_API_BASE_URL", "http://school-proposal-backend:8000/api/internal/prototype-proposal/v1/").rstrip("/")
    parsed = urllib.parse.urlsplit(base)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.query or parsed.fragment:
        return _error("学校业务服务地址配置无效", status=503, code="SCHOOL_SERVICE_UNAVAILABLE")
    secret = _secret()
    if not secret:
        return _error("内部服务凭据未配置", status=503, code="SCHOOL_SERVICE_UNAVAILABLE")
    url = base + "/" + resource + "/"
    if query_params is not None:
        url += "?" + urllib.parse.urlencode(query_params)
    elif include_query and request.META.get("QUERY_STRING"):
        url += "?" + request.META["QUERY_STRING"]
    headers = {
        "Authorization": "Bearer " + extract_request_auth_token(request),
        "X-Internal-Service": os.getenv("SERVICE_NAME", "prototype-management-backend"),
        "X-Internal-Auth-Secret": secret,
        # Never read these values from browser-supplied headers or JSON.
        "X-Prototype-App-Permission": permission,
        "X-Prototype-Project-Type": "",
        "Accept": request.headers.get("Accept", "application/json"),
        "X-Request-Id": __import__("uuid").uuid4().hex,
    }
    if resource.startswith("linked-accounts") or resource == "session":
        try:
            manager = permission == "admin" or can_manage_linked_accounts(request.auth_user_id)
        except AuthOrgClientError:
            return _error("暂时无法读取关联账号管理权限", status=503, code="AUTH_ORG_UNAVAILABLE")
        headers["X-Prototype-Linked-Account-Manager"] = "true" if manager else "false"
    # Carry current rules on unified and compatibility routes; avoid source callbacks.
    from ..access.permission_service import list_app_permission_rules
    import base64, zlib
    rules = json.dumps([{k: r[k] for k in ('permission', 'scopeType', 'targetId')}
                        for r in list_app_permission_rules()], separators=(',', ':')).encode()
    encoded = base64.b64encode(zlib.compress(rules)).decode('ascii')
    chunks = [encoded[i:i + 3000] for i in range(0, len(encoded), 3000)]
    headers['X-Prototype-Rules-Count'] = str(len(chunks))
    headers.update({f'X-Prototype-Rules-{i}': value for i, value in enumerate(chunks)})
    data = None
    if write:
        content_length = request.META.get("CONTENT_LENGTH", "0")
        if resource == "speech/transcriptions" and (not content_length.isdigit() or int(content_length) > 6 * 1024 * 1024):
            return _error("录音上传不能超过 5 MB", status=413, code="PAYLOAD_TOO_LARGE")
        if build and (not content_length.isdigit() or int(content_length) > 22 * 1024 * 1024):
            return private_scene_response(_error("构建参考资料不能超过 20 MiB", status=413, code="PAYLOAD_TOO_LARGE"))
        if change_round and (not content_length.isdigit() or int(content_length) > 4 * 1024 * 1024):
            return private_scene_response(_error("本轮修改请求过大", status=413, code="PAYLOAD_TOO_LARGE"))
        if not content_length.isdigit() or int(content_length) > 2550 * 1024 * 1024:
            return _error("上传数据过大", status=413, code="PAYLOAD_TOO_LARGE")
        headers["Content-Type"] = request.content_type
        if request.META.get("CONTENT_TYPE"):
            headers["Content-Type"] = request.META["CONTENT_TYPE"]
        headers["Content-Length"] = content_length
        data = iter(lambda: request.read(64 * 1024), b"")
    call = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        upstream = urllib.request.urlopen(call, timeout=600 if write else 30)
    except urllib.error.HTTPError as exc:
        with exc:
            raw = exc.read(1024 * 1024)
        try:
            payload = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            if public_data:
                return private_scene_response(_error('公开数据服务暂不可用。', status=exc.code, code='PUBLIC_DATA_UNAVAILABLE'))
            if build:
                return private_scene_response(_error('在线构建接口暂不可用', status=exc.code, code='BUILD_UNAVAILABLE'))
            if change_round:
                return private_scene_response(_error('本轮修改接口暂不可用', status=exc.code, code='CHANGE_ROUND_UNAVAILABLE'))
            if resource.endswith('/proposal-locations'):
                # Old Django routers can return an HTML 404/405. Preserve the
                # status for capability fallback; likewise keep permission
                # failures explicit so the browser clears its memory snapshot.
                return private_scene_response(_error('标注位置读取失败', status=exc.code, code='PROPOSAL_LOCATIONS_UNAVAILABLE'))
            return _error("学校业务服务请求失败", status=502, code="SCHOOL_SERVICE_UNAVAILABLE")
        if isinstance(payload, dict):
            fields = {k: v for k, v in payload.items() if k != "detail"}
            def error_text(value):
                if isinstance(value, dict):
                    return "；".join(filter(None, (error_text(item) for key, item in value.items()
                        if key not in {"client_id", "request_id", "requestId", "code", "status", "ok"})))
                if isinstance(value, list):
                    return "；".join(filter(None, (error_text(item) for item in value)))
                return value.strip() if isinstance(value, str) else ""
            message = error_text(payload.get("detail")) or error_text(fields)
            payload.update(ok=False, error=message or "请求失败", fields=fields)
        return private_scene_response(JsonResponse(payload, status=exc.code, safe=isinstance(payload, dict)))
    except (OSError, ValueError):
        return _error("无法连接学校业务服务，请稍后重试", status=503, code="SCHOOL_SERVICE_UNAVAILABLE")
    if upstream.status == 204:
        upstream.close()
        return private_scene_response(HttpResponse(status=204))
    if re.fullmatch(BUILD_STREAM, resource):
        content_type = upstream.headers.get("Content-Type", "")
        if content_type.split(";", 1)[0].strip() != "text/event-stream":
            upstream.close()
            return private_scene_response(_error("实时订阅暂不可用", status=502, code="BUILD_STREAM_UNAVAILABLE"))
        response = StreamingHttpResponse(iter(lambda: upstream.read1(16 * 1024), b""), content_type=content_type)
        response._resource_closers.append(upstream.close)
        response["X-Accel-Buffering"] = "no"
        response["X-Content-Type-Options"] = "nosniff"
        return private_scene_response(response)
    if re.fullmatch(BUILD_RESOURCES, resource) or re.fullmatch(rf"annotation-scenes/{UUID}/content", resource) or resource.startswith("attachments/") and (resource.endswith("/content") or resource.endswith("/files/batch") or resource.endswith("/thumbnail/content") or resource.endswith("/proposal-export") and method == "POST"):
        def chunks():
            try:
                while block := upstream.read(64 * 1024):
                    yield block
            finally:
                upstream.close()
        response = StreamingHttpResponse(chunks(), content_type=upstream.headers.get("Content-Type", "application/octet-stream"))
        for header in ["Content-Disposition", "Content-Length", "X-Content-Type-Options"]:
            if upstream.headers.get(header):
                response[header] = upstream.headers[header]
        response["Cache-Control"] = "private, no-store"
        return response
    try:
        raw = upstream.read()
        payload = json.loads(raw)
        response = JsonResponse(payload, status=upstream.status, safe=isinstance(payload, dict))
        if upstream.headers.get("Cache-Control") == "private, no-store":
            response["Cache-Control"] = "private, no-store"
        return private_scene_response(response)
    except (OSError, ValueError):
        return _error("学校业务服务返回无效数据", status=502, code="SCHOOL_SERVICE_UNAVAILABLE")
    finally:
        upstream.close()


@csrf_exempt
def proxy(request, resource=""):
    request.internal_prototype_route = True
    resource = resource.strip("/")
    methods = next((methods for pattern, methods in ROUTES if re.fullmatch(pattern, resource)), None)
    if methods is None:
        return _error("学校业务接口不存在", status=404, code="NOT_FOUND")
    if request.method not in methods:
        return _error("不支持此操作", status=405, code="METHOD_NOT_ALLOWED")
    write = request.method not in {"GET", "HEAD", "OPTIONS"}
    linked = resource.startswith("linked-accounts")
    if linked:
        if not getattr(request, "auth_user_id", "") or not extract_request_auth_token(request):
            return _error("请先登录平台", status=401, code="UNAUTHORIZED")
        try:
            permission = get_request_app_permission(request)
            manager = permission == "admin" or can_manage_linked_accounts(request.auth_user_id)
        except AuthOrgClientError:
            return _error("暂时无法读取关联账号管理权限", status=503, code="AUTH_ORG_UNAVAILABLE")
        if not manager:
            return _error("缺少关联管理账号管理权限", status=403, code="FORBIDDEN")
        # A delegated account manager is not an application administrator.
        return forward(request, resource, "admin" if permission == "admin" else "identity-only")
    if write and "deleted" in request.GET.getlist("project_scope"):
        return _error("回收站上下文仅支持只读访问", status=403, code="FORBIDDEN")
    permission, denied = authorize(request)
    if denied is not None:
        return denied
    return forward(request, resource, permission)


@csrf_exempt
def internal_proxy(request, resource=""):
    """Narrow adapter: membership never grants school/settings/general app access."""
    resource = resource.strip("/")
    methods = next((methods for pattern, methods in ROUTES if re.fullmatch(pattern, resource)), None)
    if methods is None:
        return _error("原型接口不存在", status=404, code="NOT_FOUND")
    if request.method not in methods:
        return _error("不支持此操作", status=405, code="METHOD_NOT_ALLOWED")
    annotation_scene = bool(re.fullmatch(rf"attachments/{UUID}/annotation-scenes|annotation-scenes/{UUID}(?:/content)?", resource))
    derived_cover = bool(re.fullmatch(rf"attachments/{UUID}/thumbnail/retry", resource))
    collaboration = (any(re.fullmatch(path, resource) for path in BUILD_ROUTES)
        or resource.startswith('repository-operations/')
        or bool(re.fullmatch(rf'projects/{UUID}/(?:iteration-workspace|iteration-proposals|collaboration-members|repository(?:/check|/import)?)|iteration-proposals/{UUID}(?:/submit-review|/review|/generate-preview|/cancel-preview|/merge|/archive|/copy|/sync|/activities)?', resource)))
    picker = resource in {'schools', 'directory/employees', 'directory/departments'} and request.method == 'GET' and bool(re.fullmatch(UUID, request.GET.get('project', '')))
    project_operation = bool(re.fullmatch(rf'projects/{UUID}(?:/proposal-settings)?', resource)) and request.method in {'PATCH', 'PUT'}
    if not (picker or project_operation or annotation_scene or collaboration or re.fullmatch(PUBLIC_DATA, resource) or resource == "projects" or resource in {"session", "directory", "directory/employees", "directory/departments", "directory/proposal-creators", "directory/proposal-assignees", "projects/options", "proposals", "proposals/summary", "proposals/batch", "speech/transcriptions"}
            or re.fullmatch(rf"prototype-folders/{UUID}(?:/files)?|projects/{UUID}/prototype-folders|attachments/{UUID}/manifest|attachments/{UUID}/proposal-locations|attachments/{UUID}/proposal-export|attachments/{UUID}/files/batch|attachments/{UUID}/files/{UUID}/content|proposals/{UUID}(?:/accept|/assign|/complete|/confirm|/reopen|/return|/resubmit|/execution-revisions|/delete)?|projects/{UUID}(?:/versions|/proposal-assignees|/delete|/restore|/purge|/school-sharing|/proposal-settings)?|versions/{UUID}(?:/delete|/restore|/purge)?|attachments/{UUID}(?:/content|/thumbnail(?:/content|/retry)?)?", resource)):
        return _error("内部原型接口不存在", status=404, code="NOT_FOUND")
    if not getattr(request, "auth_user_id", "") or not extract_request_auth_token(request):
        return _error("请先登录平台", status=401, code="UNAUTHORIZED")
    from ..access.internal_prototypes import can_view_internal
    try:
        permission = get_request_app_permission(request)
        allowed = can_view_internal(request)
    except AuthOrgClientError:
        return _error("组织架构服务暂不可用，请重试", status=503, code="AUTH_ORG_UNAVAILABLE")
    if not allowed:
        return _error("无内部原型查看权限", status=403, code="FORBIDDEN")
    request.internal_prototype_route = True
    if permission:
        return proxy(request, resource)
    participate = bool(re.fullmatch(rf'attachments/{UUID}/proposal-export', resource)) or derived_cover or annotation_scene or collaboration or bool(re.fullmatch(rf'projects/{UUID}/prototype-folders|prototype-folders/{UUID}(?:/files)?', resource)) or resource == 'proposals' and request.method in {'GET', 'POST'} or resource.startswith('proposals/') or resource == 'speech/transcriptions' and request.method == 'POST'
    project_domain = (resource != 'projects' or request.method == 'GET') and bool(re.fullmatch(rf'projects(?:/{UUID}(?:/versions|/proposal-assignees|/delete|/restore|/purge|/school-sharing|/proposal-settings)?)?|versions/{UUID}(?:/delete|/restore|/purge)?', resource))
    if (request.method != 'GET' and not (participate or project_domain)) or resource == 'directory' or resource == 'directory/employees' and not picker or ((request.GET.get('scope', 'active') != 'active' or request.GET.get('project_scope', 'active') != 'active') and not (project_domain or collaboration or resource.startswith(('attachments/', 'proposals/')))):
        return _error("自动查看仅支持已发布内部原型的只读请求", status=403, code="FORBIDDEN")
    query = request.GET.copy()
    return forward(request, resource, "internal-read", query_params=query)


@csrf_exempt
def workspace_proxy(request, resource=""):
    """Unified app entry; scoped viewers retain only the narrow domain adapter."""
    summary_resource = resource.strip("/")
    round_methods = next((methods for pattern, methods in CHANGE_ROUND_ROUTES.items() if re.fullmatch(pattern, summary_resource)), None)
    if round_methods is not None:
        if request.method not in round_methods:
            return _error("不支持此操作", status=405, code="METHOD_NOT_ALLOWED")
        if not getattr(request, "auth_user_id", "") or not extract_request_auth_token(request):
            return _error("请先登录平台", status=401, code="UNAUTHORIZED")
        if request.method in {"POST", "PATCH"} and request.content_type != "application/json":
            return _error("请求格式必须为 JSON", status=415, code="INVALID_CONTENT_TYPE")
        try:
            permission = get_request_app_permission(request)
        except AuthOrgClientError:
            return _error("暂时无法读取应用权限", status=503, code="AUTH_ORG_UNAVAILABLE")
        response = forward(request, summary_resource, "admin" if permission == "admin" else "identity-only")
        response["Cache-Control"] = "private, no-store"
        return response
    summary_methods = next((methods for pattern, methods in SUMMARY_ROUTES.items() if re.fullmatch(pattern, summary_resource)), None)
    if summary_methods is not None:
        if request.method not in summary_methods:
            return _error("不支持此操作", status=405, code="METHOD_NOT_ALLOWED")
        if not getattr(request, "auth_user_id", "") or not extract_request_auth_token(request):
            return _error("请先登录平台", status=401, code="UNAUTHORIZED")
        if request.method == "POST" and request.content_type != "application/json":
            return _error("请求格式必须为 JSON", status=415, code="INVALID_CONTENT_TYPE")
        response = forward(request, summary_resource, "identity-only")
        response["Cache-Control"] = "private, no-store"
        return response
    if re.fullmatch(rf'mcp-grants/oauth-requests/{UUID}/?', resource):
        if request.method not in {'GET', 'POST'}:
            return _error('不支持此操作', status=405, code='METHOD_NOT_ALLOWED')
        if not getattr(request, 'auth_user_id', '') or not extract_request_auth_token(request):
            return _error('请先登录平台', status=401, code='UNAUTHORIZED')
        if request.method == 'POST' and (request.content_type != 'application/json'
                or request.headers.get('Sec-Fetch-Site') not in {None, 'same-origin'}
                or request.headers.get('Origin') != 'https://oa.hzmaijie.com:4433'):
            return _error('授权确认需要使用平台同源页面', status=403, code='INVALID_ORIGIN')
        response = forward(request, resource.strip('/'), 'identity-only')
        response['Cache-Control'] = 'private, no-store'
        response['Referrer-Policy'] = 'no-referrer'
        return response
    if re.fullmatch(rf'mcp-grants(?:/options|/{UUID})?/?', resource):
        resource = resource.strip('/')
        allowed = {'GET'} if resource in {'mcp-grants', 'mcp-grants/options'} else {'DELETE'}
        if request.method not in allowed:
            return _error('不支持此操作', status=405, code='METHOD_NOT_ALLOWED')
        if not getattr(request, 'auth_user_id', '') or not extract_request_auth_token(request):
            return _error('请先登录平台', status=401, code='UNAUTHORIZED')
        # Source grant management independently resolves explicit app/project
        # permissions. Do not borrow browser-only platform administrator grants.
        # This is transport identity only; each source grant action replaces it
        # with its live mcp-context result before reading or writing anything.
        return forward(request, resource, 'identity-only')
    if resource.strip('/').startswith('linked-accounts'):
        return proxy(request, resource)
    try:
        permission = get_request_app_permission(request)
    except AuthOrgClientError:
        return _error('暂时无法读取应用权限', status=503, code='AUTH_ORG_UNAVAILABLE')
    request.internal_prototype_route = True
    if permission == 'admin':
        return proxy(request, resource)
    return internal_proxy(request, resource)
