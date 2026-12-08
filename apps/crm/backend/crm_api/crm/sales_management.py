"""Configuration authority, deliberately separate from business-data visibility."""
from copy import deepcopy

from django.http import JsonResponse

from ..models import Employee
from ..org.queries import get_request_permission_user_id, request_can_use_system_admin
from .permissions import (
    build_crm_sales_org_scope, crm_sales_org_source_memberships,
    get_crm_sales_org_setting_items, get_user_crm_scope,
    normalize_crm_sales_org_settings_items,
)


def management_scope(request, *, crm_context=None):
    uid = get_request_permission_user_id(request)
    if crm_context is None:
        crm_context = get_user_crm_scope(uid, system_admin_access=request_can_use_system_admin(request))
    org = build_crm_sales_org_scope()
    items = get_crm_sales_org_setting_items()
    admin = bool(crm_context['is_admin'])
    active = Employee.objects.filter(pk=uid, status=Employee.STATUS_ACTIVE,
                                     account_status=Employee.ACCOUNT_ENABLED).exists()
    regions = {r['id'] for r in items if admin or (active and r.get('supervisorUserId') == uid)}
    departments = set(org['department_ids']) if admin else (
        set(org['supervised_department_ids_by_user'].get(uid, set()))
        | set(org['leader_department_ids_by_user'].get(uid, set()))
    ) if active else set()
    keys = {key for key, value in org['department_id_by_key'].items() if value in departments}
    users = {user for dept in departments for user in org['department_user_ids'].get(dept, set())}
    return {'isAdmin': admin, 'regionIds': regions, 'departmentIds': departments,
            'departmentKeys': keys, 'userIds': users, 'canManage': admin or bool(regions or keys)}


def deny_unless_manager(scope):
    if not scope['canManage']:
        return JsonResponse({'error': '仅管理员、大区主管和部门组长可管理销售组织及区域分配'}, status=403)
    return None


def public_scope(scope):
    return {key: sorted(value) if isinstance(value, set) else value for key, value in scope.items()}


def visible_settings(scope):
    result = []
    for region in get_crm_sales_org_setting_items():
        departments = [d for d in region['departments'] if d['id'] in scope['departmentKeys']]
        if scope['isAdmin'] or region['id'] in scope['regionIds'] or departments:
            result.append({**region, 'departments': departments})
    return result


def member_candidates(scope, memberships):
    active = set(Employee.objects.filter(status=Employee.STATUS_ACTIVE,
        account_status=Employee.ACCOUNT_ENABLED).values_list('user_id', flat=True))
    if scope['isAdmin']:
        return active
    managed = {uid for key, users in memberships.items() if key in scope['departmentKeys'] for uid in users}
    assigned = {uid for users in memberships.values() for uid in users}
    return managed | (active - assigned)


def merge_settings(incoming, scope):
    """Merge a manager's partial document without replacing another team's settings."""
    if scope['isAdmin']:
        return incoming
    from .permissions import _crm_sales_org_items
    previous = get_crm_sales_org_setting_items()
    normalized_previous = normalize_crm_sales_org_settings_items(previous)
    submitted = normalize_crm_sales_org_settings_items(incoming)
    before_regions = {r['id']: r for r in normalized_previous}
    before_depts = {d['id']: (r['id'], d) for r in normalized_previous for d in r['departments']}
    expected_regions = {r['id'] for r in visible_settings(scope)}
    if {r['id'] for r in submitted} != expected_regions:
        raise PermissionError('只能编辑管理范围内的大区，不可新增或删除大区')
    memberships = crm_sales_org_source_memberships(previous)
    candidates = member_candidates(scope, memberships)
    new_memberships = crm_sales_org_source_memberships(submitted)
    replacements = {}
    for region in submitted:
        old = before_regions[region['id']]
        supervisor = region['id'] in scope['regionIds']
        if region['supervisorUserId'] != old['supervisorUserId']:
            raise PermissionError('大区主管由管理员设置')
        if not supervisor and region['name'] != old['name']:
            raise PermissionError('部门组长不能修改大区名称')
        expected_depts = {d['id'] for d in old['departments'] if d['id'] in scope['departmentKeys']}
        if not supervisor and {d['id'] for d in region['departments']} != expected_depts:
            raise PermissionError('部门组长只能维护本部门，不能新增或删除部门')
        for dept in region['departments']:
            key = dept['id']
            old_region, old_dept = before_depts.get(key, (None, {}))
            if old_region is not None and (old_region != region['id'] or key not in scope['departmentKeys']):
                raise PermissionError('不能移动或修改管理范围外的部门')
            if old_region is None and not supervisor:
                raise PermissionError('只有大区主管可以在本大区新增部门')
            # New sources cannot silently acquire another team's members. Existing
            # sources are retained even when the Auth directory has changed.
            old_sources = old_dept.get('sources', [])
            for source in dept['sources']:
                if source in old_sources:
                    continue
                source_members = crm_sales_org_source_memberships([{'departments': [{'id': key, 'sources': [source]}]}])[key]
                if source_members - candidates:
                    raise PermissionError('跨管理范围调入人员请由管理员操作')
            allowed_members = new_memberships[key] | memberships.get(key, set())
            for field in ('memberLevels', 'memberSalesGrades', 'memberMentors', 'memberBusinessUsers', 'memberPlannedRegions'):
                before = old_dept.get(field, {})
                for uid, value in dept[field].items():
                    if before.get(uid) != value and uid not in allowed_members:
                        raise PermissionError('不能修改不属于该部门的人员配置')
            if set(dept['excludedUserIds']) - allowed_members - set(old_dept.get('excludedUserIds', [])):
                raise PermissionError('不能修改不属于该部门的人员状态')
            if dept['historicalMembers'] != old_dept.get('historicalMembers', []):
                raise PermissionError('历史离职记录由管理员维护')
        replacements[region['id']] = region
    result = deepcopy(_crm_sales_org_items())
    for region in result:
        replacement = replacements.get(region['id'])
        if replacement is None:
            continue
        if region['id'] in scope['regionIds']:
            region['name'] = replacement['name']
            region['departments'] = replacement['departments']
        else:
            by_key = {d['id']: d for d in replacement['departments']}
            region['departments'] = [by_key.get(d['id'], d) for d in region['departments']]
    return result


def settings_payload(request, directory_snapshot=None):
    from . import views
    # Version before document: concurrent writes cause a conflict on save.
    revision = views._configuration_revision_value(views.CRM_CONFIGURATION_SALES_ORG)
    rows, people, org_revision = directory_snapshot or views.get_auth_organization_snapshot()
    scope = management_scope(request)
    settings = visible_settings(scope)
    # This directory is only a source selector. Configuration reads/writes are
    # scoped separately; existing references must still resolve to real names.
    directory = {'departments': views.build_auth_department_tree(rows), 'employees': [p for p in people
        if p.get('status') == Employee.STATUS_ACTIVE
        and (p.get('accountStatus') or p.get('account_status')) == Employee.ACCOUNT_ENABLED]}
    scope['memberCandidateIds'] = member_candidates(scope, crm_sales_org_source_memberships(get_crm_sales_org_setting_items())) if scope['canManage'] else set()
    if not scope['canManage']:
        directory = {'departments': [], 'employees': []}
    return {'salesOrgSettings': settings, 'salesOrgPeople': views._crm_sales_org_people_payload(settings),
            'salesOrgSettingsConfigured': views.crm_sales_org_is_configured(),
            'salesOrgRevision': revision, 'orgRevision': str(org_revision),
            'managementScope': public_scope(scope), 'directory': directory}
