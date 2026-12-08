from contextvars import ContextVar
from copy import deepcopy
import json
import os
from pathlib import Path
from time import monotonic
import urllib.error
import urllib.request

from .errors import HTTPException
from .performance import organization_timing

_snapshot = ContextVar('form_designer_organization', default=None)
# Process-local immutable copy. Every new request still reads departments from
# Auth and verifies orgRevision before reusing employees; failures never fall back.
_shared_snapshot = None
SNAPSHOT_MAX_AGE = 60


class SnapshotMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = _snapshot.set({})
        try:
            return self.get_response(request)
        finally:
            _snapshot.reset(token)


def post_internal(path, payload):
    with organization_timing():
        return _post_internal(path, payload)


def _post_internal(path, payload):
    secret_file = os.getenv('AUTH_SERVICE_INTROSPECTION_SECRET_FILE')
    secret = Path(secret_file).read_text(encoding='utf-8').strip() if secret_file else os.getenv('AUTH_SERVICE_INTROSPECTION_SECRET', '')
    if not secret:
        raise HTTPException(503, 'Auth 内部服务凭据尚未配置')
    base = os.getenv('AUTH_ORG_INTERNAL_URL', 'http://auth-backend:8000/api/internal/org').rstrip('/')
    request = urllib.request.Request(f'{base}/{path}', data=json.dumps(payload).encode(), method='POST', headers={
        'Content-Type': 'application/json',
        'X-Internal-Service': os.getenv('SERVICE_NAME', 'form-designer-backend'),
        'X-Internal-Auth-Secret': secret,
    })
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            data = json.load(response)
    except (OSError, ValueError, urllib.error.URLError) as exc:
        raise HTTPException(503, 'Auth 组织架构服务暂不可用') from exc
    if not isinstance(data, dict) or data.get('ok') is not True:
        raise HTTPException(503, 'Auth 组织架构响应无效')
    return data


def organization_snapshot(*, refresh=False):
    global _shared_snapshot
    cache = _snapshot.get()
    if cache is not None and cache.get('value') and not refresh:
        return cache['value']
    scope = (os.getenv('AUTH_ORG_INTERNAL_URL', 'http://auth-backend:8000/api/internal/org').rstrip('/'),
             os.getenv('SERVICE_NAME', 'form-designer-backend'))
    for _attempt in range(3):
        revision = None
        all_items = []
        consistent = True
        reused = False
        for endpoint in ['departments/search', 'users/search']:
            shared = _shared_snapshot
            if (endpoint == 'users/search' and not refresh and shared is not None
                    and shared[0] == scope and monotonic() - shared[1] < SNAPSHOT_MAX_AGE
                    and shared[2][2] == revision):
                all_items.append(deepcopy(shared[2][1]))
                reused = True
                continue
            items, offset = [], 0
            while True:
                data = post_internal(endpoint, {
                    'keyword': '', 'offset': offset, 'limit': 100,
                    'status': 'active', 'accountStatus': 'enabled',
                    'includeDepartments': True, 'includeDepartmentPath': True,
                })
                current = data.get('orgRevision')
                if isinstance(current, bool) or not isinstance(current, int) or current < 0:
                    raise HTTPException(503, 'Auth 未返回有效组织版本')
                if revision is not None and revision != current:
                    consistent = False
                    break
                revision = current
                page = data.get('items')
                if not isinstance(page, list):
                    raise HTTPException(503, 'Auth 组织目录格式错误')
                items.extend(page)
                offset += len(page)
                total = data.get('total')
                if total is not None:
                    if offset >= int(total):
                        break
                    if not page:
                        raise HTTPException(503, 'Auth 组织目录分页不完整')
                elif len(page) < 100:
                    break
                if offset > 100000:
                    raise HTTPException(503, 'Auth 组织目录超出读取范围')
            if not consistent:
                break
            all_items.append(items)
        if consistent:
            value = (*all_items, revision)
            if not reused:
                _shared_snapshot = (scope, monotonic(), deepcopy(value))
            if cache is not None:
                cache['value'] = value
                cache.pop('routing_users', None)
            return value
    raise HTTPException(503, '组织架构持续变化，请稍后重试')


def department_id(item):
    return str(item.get('deptId', item.get('id', '')))


def manager_ids(department):
    return [str(value) for value in (department.get('managerUserIds') or [department.get('managerUserId')]) if value]


def nearest_approval_managers(user_id, memberships, departments, active_user_ids):
    """Resolve each membership to its nearest valid level in the Auth snapshot."""
    result = []
    for membership in memberships:
        current, visited = membership, set()
        while current in departments and current not in visited:
            visited.add(current)
            department = departments[current]
            managers = [manager for manager in manager_ids(department)
                        if manager != user_id and manager in active_user_ids]
            if managers:
                result.extend(managers)
                break
            # Only follow published, enabled departments; never reconstruct a
            # missing ancestor from display paths or cross an incomplete chain.
            parent = department.get('parentDeptId')
            current = str(parent) if parent is not None else ''
    return list(dict.fromkeys(result))


def routing_users():
    departments, employees, _revision = organization_snapshot()
    cache = _snapshot.get()
    if cache is not None and 'routing_users' in cache:
        return deepcopy(cache['routing_users'])
    department_map = {department_id(item): item for item in departments}
    active_user_ids = {str(item.get('userId', item.get('id', ''))) for item in employees}
    users = []
    for employee in employees:
        user_id = str(employee.get('userId', employee.get('id', '')))
        memberships = [department_id(item) for item in employee.get('departments', [])]
        managers = list(dict.fromkeys(manager for dept in memberships for manager in manager_ids(department_map.get(dept, {})) if manager != user_id))
        is_manager = any(user_id in manager_ids(dept) for dept in departments)
        users.append({
            'username': user_id, 'userId': user_id,
            'displayName': employee.get('name') or user_id,
            'role': 'manager' if is_manager else 'employee',
            'department': '、'.join(department_map.get(dept, {}).get('name', dept) for dept in memberships),
            'departmentIds': memberships,
            'pinyin': employee.get('pinyin') or '',
            'pinyinInitials': employee.get('pinyinInitials') or '',
            'departments': [{
                'deptId': dept,
                'name': department_map.get(dept, {}).get('name') or dept,
                'pinyin': department_map.get(dept, {}).get('pinyin') or '',
                'pinyinInitials': department_map.get(dept, {}).get('pinyinInitials') or '',
                'departmentPathText': department_map.get(dept, {}).get('departmentPathText') or '',
            } for dept in memberships],
            'managerUsername': str(employee.get('managerUserId') or (managers[0] if managers else '')) or None,
            'managerUserIds': managers,
            'approvalManagerUserIds': nearest_approval_managers(user_id, memberships, department_map, active_user_ids),
        })
    if cache is not None:
        cache['routing_users'] = deepcopy(users)
    return users


def department_tree(departments):
    nodes = {department_id(item): {'id': department_id(item), 'name': item.get('name', ''), 'children': []} for item in departments}
    roots = []
    for item in departments:
        node = nodes[department_id(item)]
        parent = str(item.get('parentDeptId') or '')
        if parent in nodes and parent != node['id']:
            nodes[parent]['children'].append(node)
        else:
            roots.append(node)
    return roots
