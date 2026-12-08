"""Historical business snapshot: live authorization, no import or business writes."""
import json
import logging
import os
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

from django.apps import AppConfig
from django.http import JsonResponse

logger = logging.getLogger('history.audit')
OLD_API = '/api/after-sales/'
API = '/__preview/after-sales-history/api/'
WRITE_CAPABILITIES = {'canEdit', 'canAssign', 'canManage', 'canDelete', 'canSettle',
                      'canCreateProjects', 'canUpload', 'canApprove', 'canReview',
                      'canSubmit', 'canRemind', 'canPublish', 'canWithdraw', 'canTransition', 'canProcess', 'canMessage', 'canManageSettings'}


def rewrite(value):
    if isinstance(value, dict):
        return {key: False if key in WRITE_CAPABILITIES else rewrite(item) for key, item in value.items()}
    if isinstance(value, list):
        return [rewrite(item) for item in value]
    if isinstance(value, str) and value.startswith(OLD_API):
        return API + value[len(OLD_API):]
    return value


def visible_ids(request):
    from after_sales_api import crm_source
    # Request-local only: never reuse another request's revoked CRM scope.
    if not hasattr(request, '_after_sales_crm_ids'):
        request._after_sales_crm_ids = [str(row['id']) for row in crm_source.crm_opportunities(request)]
    return request._after_sales_crm_ids


def authorize_without_sync(request, *, background=False, force=False):
    ids = visible_ids(request)
    request._after_sales_crm_scope_ready = True
    return ids


def refresh_without_write(request, project):
    from after_sales_api.crm_source import assert_crm_project_access
    assert_crm_project_access(request, project)
    return project


def sync_status(request):
    return {'crmSyncing': False, 'crmSyncedAt': '', 'crmSyncError': '',
            'crmScopeReady': True, 'crmScopeExpiresAt': '', 'historicalReadOnly': True}


def permission_snapshot():
    from after_sales_api.models import AppConfigurationRevision, AppPermissionRule
    from after_sales_api.permissions import serialize_app_permission_rule
    state = AppConfigurationRevision.objects.filter(key='permissions').first()
    return ([serialize_app_permission_rule(row) for row in AppPermissionRule.objects.all().order_by('sort_order', 'id')],
            str(state.revision if state else 0))


class HistoryConfig(AppConfig):
    name = 'history_runtime'
    path = os.path.dirname(__file__)

    def ready(self):
        # Install before URL modules import these functions by value.
        from after_sales_api import crm_source
        crm_source.sync_crm_presales = authorize_without_sync
        crm_source.refresh_crm_project = refresh_without_write
        crm_source.crm_visible_ids = visible_ids
        crm_source.crm_sync_status = sync_status
        from after_sales_api import views
        views.sync_crm_presales = authorize_without_sync
        views.refresh_crm_project = refresh_without_write
        views.crm_sync_status = sync_status
        views._permission_configuration_snapshot = permission_snapshot


def current_app_access(request):
    headers = {'Accept': 'application/json'}
    if request.META.get('HTTP_COOKIE'):
        headers['Cookie'] = request.META['HTTP_COOKIE']
    if request.META.get('HTTP_AUTHORIZATION'):
        headers['Authorization'] = request.META['HTTP_AUTHORIZATION']
    try:
        with urlopen(Request('http://history-egress:8080/api/after-sales-2/session/', headers=headers), timeout=8) as response:
            payload = json.load(response)
        if not isinstance(payload, dict) or payload.get('userId') != request.auth_user_id or payload.get('canManageApp') is not True:
            return JsonResponse({'ok': False, 'code': 'APP_ACCESS_DENIED', 'error': '当前账号没有迈杰服务使用权限'}, status=403)
    except HTTPError as exc:
        return JsonResponse({'ok': False, 'code': 'AUTHORIZATION_UNAVAILABLE'}, status=exc.code if exc.code in (401, 403) else 503)
    except (URLError, OSError, ValueError, TypeError):
        return JsonResponse({'ok': False, 'code': 'AUTHORIZATION_UNAVAILABLE'}, status=503)
    return None


class HistoryReadOnlyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path in {'/api/health/live', '/api/health/ready'}:
            return self.get_response(request)
        if not request.path.startswith(OLD_API):
            return JsonResponse({'ok': False, 'code': 'HISTORY_ROUTE_NOT_FOUND'}, status=404)
        if not getattr(request, 'auth_user_id', ''):
            return JsonResponse({'ok': False, 'code': 'MISSING_AUTH_TOKEN'}, status=401)
        from after_sales_api import access
        from after_sales_api.org_client import AuthOrgClientError
        try:
            allowed = access.can_use_management(request)
        except AuthOrgClientError:
            return JsonResponse({'ok': False, 'code': 'AUTH_ORG_UNAVAILABLE'}, status=503)
        if not allowed:
            return JsonResponse({'ok': False, 'code': 'APP_ACCESS_DENIED'}, status=403)
        denial = current_app_access(request)
        if denial is not None:
            return denial
        if request.method not in {'GET', 'HEAD', 'OPTIONS'}:
            response = JsonResponse({'ok': False, 'code': 'HISTORICAL_READ_ONLY',
                                     'error': '旧版历史对比仅供查看，不能保存或执行业务操作'}, status=403)
        else:
            response = self.get_response(request)
            if not response.streaming and response.get('Content-Type', '').startswith('application/json'):
                payload = rewrite(json.loads(response.content))
                if isinstance(payload, dict):
                    payload['historicalReadOnly'] = True
                response.content = json.dumps(payload, ensure_ascii=False).encode()
                response['Content-Length'] = len(response.content)
        response['Cache-Control'] = 'no-store'
        response['X-Historical-Read-Only'] = '1'
        logger.warning('history_access user=%s actor=%s method=%s path=%s status=%s',
                       request.auth_user_id, getattr(request, 'auth_actor_user_id', ''),
                       request.method, request.path, response.status_code)
        return response
