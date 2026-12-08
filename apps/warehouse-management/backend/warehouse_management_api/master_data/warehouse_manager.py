"""Bind warehouse responsibility to an authoritative Auth identity, not a name."""
from django.conf import settings

from ..application.errors import DomainError
from ..platform_api.org_client import get_auth_employee, AuthOrgClientError


def validate_warehouse_manager(values, *, instance=None):
    if instance is not None and not {'manager_user_id', 'manager_name'}.intersection(values):
        return
    explicit_id = 'manager_user_id' in values
    user_id = values.get('manager_user_id') if explicit_id else getattr(instance, 'manager_user_id', None)
    if not explicit_id and not user_id and not settings.WAREHOUSE_MANAGER_AUTH_REQUIRED:
        # Temporary compatibility for the previous production frontend only.
        return
    if not isinstance(user_id, str) or not user_id.strip():
        raise DomainError('请从 Auth 人员名单选择负责人', code='WAREHOUSE_MANAGER_REQUIRED')
    employee, _revision = get_auth_employee(user_id)
    if employee is None:
        raise DomainError('所选负责人不存在、已离职、已停用或不在可见人员范围，请重新选择', code='WAREHOUSE_MANAGER_UNAVAILABLE')
    name = employee.get('name')
    if not isinstance(name, str) or not name.strip() or len(name) > 128:
        raise AuthOrgClientError('Auth 负责人姓名无效')
    values['manager_user_id'] = user_id
    values['manager_name'] = name
