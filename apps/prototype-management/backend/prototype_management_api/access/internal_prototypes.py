"""Department and personal project reading are independent of the App role."""
from .permission_service import get_request_app_permission
from ..shared.integrations.org_client import get_auth_user_department_scope, _search_all, AuthOrgRevisionChanged


def internal_scope(user_id):
    # Keep directory existence and membership at one organization revision. Deleted
    # departments cannot remain effective via an old user.departmentIds relation.
    for attempt in range(3):
        scope = get_auth_user_department_scope(user_id)
        try:
            rows, revision = _search_all('departments/search', {'keyword': '', 'includeDepartmentPath': True},
                                         expected_revision=scope['orgRevision'] if user_id else None)
            return {'departments': rows, 'department_ids': sorted(scope['ancestorDepartmentIds']),
                    'active': scope.get('personnelActive', bool(scope['directDepartmentIds'])) if user_id else True,
                    'org_revision': revision}
        except AuthOrgRevisionChanged:
            if attempt == 2:
                raise


def can_view_internal(request):
    if not getattr(request, 'auth_user_id', ''):
        return False
    permission = get_request_app_permission(request)
    if permission == 'admin':
        return True
    data = internal_scope(request.auth_user_id)
    valid = {str(row['deptId']) for row in data['departments']}
    if not data['active']:
        return False
    if set(data['department_ids']) & valid:
        return True
    # Probe the source through the existing trusted session. That request talks
    # directly to Auth; it must never call back into this waiting BFF worker.
    from ..school.views import forward
    from ..shared.integrations.org_client import AuthOrgClientError
    response = forward(request, 'session', 'internal-read', method='GET', include_query=False)
    if response.status_code in {401, 403}:
        return False
    if response.status_code != 200:
        raise AuthOrgClientError('内部原型服务暂不可用，请重试', 503)
    return True
