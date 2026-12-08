"""App-local department availability; Auth remains the organization authority."""
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .access import is_admin, user_id
from .models import ExpenseConfiguration
from .org_client import AuthOrgClientError, get_auth_organization_snapshot

CONFIG_KEY = 'department-status'


def disabled_department_ids():
    data = ExpenseConfiguration.objects.filter(key=CONFIG_KEY).values_list('data', flat=True).first()
    return set(data.get('disabledIds', [])) if isinstance(data, dict) else set()


def directory_with_department_status(departments):
    disabled = disabled_department_ids()
    return [{**row, 'expenseEnabled': str(row.get('deptId') or row.get('id')) not in disabled} for row in departments]


def department_items(departments, employees, disabled):
    rows = {str(row.get('deptId') or row.get('id')): row for row in departments}
    people = {str(row.get('userId') or row.get('id')): row for row in employees}
    result = []
    for dept_id, department in rows.items():
        cursor, seen, ancestors, managers = dept_id, set(), [], None
        while cursor in rows and cursor not in seen:
            seen.add(cursor)
            node = rows[cursor]
            ancestors.insert(0, str(node.get('name') or cursor))
            ids = node.get('managerUserIds') or ([node['managerUserId']] if node.get('managerUserId') else [])
            if managers is None and ids:
                managers = [str(people[str(uid)].get('name') or uid) for uid in ids if str(uid) in people]
            cursor = str(node.get('parentDeptId') or '')
        result.append({'id': dept_id, 'name': str(department.get('name') or dept_id),
            'parentId': str(department.get('parentDeptId') or ''), 'parentPath': ' / '.join(ancestors[:-1]),
            'path': ' / '.join(ancestors), 'managerNames': managers or [],
            'pinyin': str(department.get('pinyin') or ''), 'pinyinInitials': str(department.get('pinyinInitials') or ''),
            'enabled': dept_id not in disabled})
    return sorted(result, key=lambda row: (row['path'], row['id']))


@csrf_exempt
@require_http_methods(['GET', 'PUT'])
def department_settings(request):
    from .views import _error, _json_body
    try:
        if not is_admin(request):
            return _error('只有报销管理员可以管理部门', status=403, code='SYSTEM_ADMIN_REQUIRED')
        departments, employees, org_revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        return _error(str(exc), status=exc.status_code, code='AUTH_ORG_UNAVAILABLE')
    if request.method == 'PUT':
        payload = _json_body(request)
        if (not isinstance(payload, dict) or any(type(payload.get(key)) is not int or payload[key] < 0 for key in ('revision', 'orgRevision'))
                or not isinstance(payload.get('changes'), list) or len(payload['changes']) > 5000):
            return _error('部门配置格式或版本无效，请重新加载', status=400, code='INVALID_DEPARTMENT_STATUS')
        if payload['orgRevision'] != org_revision:
            return _error('组织架构已更新，请重新加载后核对，未保存的修改仍保留', status=409, code='ORG_REVISION_CONFLICT')
        ids = {str(row.get('deptId') or row.get('id')) for row in departments}
        changes, seen = [], set()
        for row in payload['changes']:
            if (not isinstance(row, dict) or not isinstance(row.get('id'), str) or row['id'] not in ids
                    or row['id'] in seen or type(row.get('enabled')) is not bool):
                return _error('请选择当前组织目录中的部门，状态必须为启用或停用且部门不能重复', status=400, code='INVALID_DEPARTMENT_STATUS')
            seen.add(row['id'])
            changes.append({'id': row['id'], 'enabled': row['enabled']})
        with transaction.atomic():
            # Serialize against application/reviewer edits, so disabled selections
            # cannot commit from a concurrent stale configuration read.
            guard, _ = ExpenseConfiguration.objects.get_or_create(key='claim-write-lock', defaults={'data': {}})
            ExpenseConfiguration.objects.select_for_update().get(pk=guard.pk)
            state = ExpenseConfiguration.objects.select_for_update().filter(key=CONFIG_KEY).first()
            revision = state.revision if state else 0
            if payload['revision'] != revision:
                return _error('部门配置已被其他管理员修改，请重新加载后核对，未保存的修改仍保留', status=409, code='DEPARTMENT_REVISION_CONFLICT')
            disabled = set((state.data or {}).get('disabledIds', [])) if state else set()
            applied = [row for row in changes if row['enabled'] != (row['id'] not in disabled)]
            if applied:
                before = sorted(disabled)
                for row in applied:
                    if row['enabled']: disabled.discard(row['id'])
                    else: disabled.add(row['id'])
                state = state or ExpenseConfiguration(key=CONFIG_KEY)
                state.revision = revision + 1
                state.data = {'disabledIds': sorted(disabled)}
                state.updated_by = user_id(request)
                state.save()
                # Keep immutable configuration-version audit snapshots separately
                # from mutable state; the generic config API cannot edit these keys.
                ExpenseConfiguration.objects.create(key=f'department-status-audit:{state.revision}', data={
                    'revision': state.revision, 'orgRevision': org_revision, 'beforeDisabledIds': before,
                    'afterDisabledIds': sorted(disabled), 'changes': applied,
                    'userId': user_id(request), 'userName': str(getattr(request, 'auth_user_name', '') or user_id(request)),
                    'actorId': str(getattr(request, 'auth_actor_user_id', '') or user_id(request)),
                    'actorName': str(getattr(request, 'auth_actor_name', '') or getattr(request, 'auth_user_name', '') or user_id(request)),
                    'time': timezone.now().isoformat(),
                }, updated_by=user_id(request))
    else:
        state = ExpenseConfiguration.objects.filter(key=CONFIG_KEY).first()
        disabled = set((state.data or {}).get('disabledIds', [])) if state else set()
    return JsonResponse({'ok': True, 'departmentStatusVersion': 1, 'items': department_items(departments, employees, disabled),
        'revision': state.revision if state else 0, 'orgRevision': org_revision,
        'updatedAt': state.updated_at.isoformat() if state else '', 'updatedBy': state.updated_by if state else ''})
