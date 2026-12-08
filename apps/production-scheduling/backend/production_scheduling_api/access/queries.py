"""Effective Auth identity is the sole trial admission authority."""
from dataclasses import dataclass
from ..org_client import get_auth_organization_snapshot
from ..permissions import _employee_directory
from ..shared.authentication import raw_request
from ..shared.errors import require


@dataclass
class AccessContext:
    user_id: str
    actor_user_id: str
    is_proxy: bool
    departments: list
    employees: list
    org_revision: int
    roles: frozenset = frozenset({'admin'})
    is_system_admin: bool = True
    can_use_business: bool = True
    can_manage_settings: bool = True

    def require_business(self):
        require(self.can_use_business, '需要生产排程使用权限', status=403)

    def employee(self, user_id, **_kwargs):
        row = _employee_directory(self.employees).get(user_id)
        require(row is not None, '人员不存在、已离职或账号已停用')
        return row


def context(request):
    source = raw_request(request)
    if not hasattr(source, '_scheduling_context'):
        user_id = str(getattr(source, 'auth_user_id', '') or '')
        require(user_id, '请先登录', code='UNAUTHENTICATED', status=401)
        require(getattr(source, 'auth_can_use_system_admin', False) is True,
                '生产排程目前仅对白名单用户开放', code='APP_WHITELIST_REQUIRED', status=403)
        departments, employees, revision = get_auth_organization_snapshot()
        source._scheduling_context = AccessContext(user_id,
            str(getattr(source, 'auth_actor_user_id', '') or user_id),
            bool(getattr(source, 'auth_is_proxy', False)), departments, employees, revision)
    return source._scheduling_context


def require_admin(request):
    return context(request)
