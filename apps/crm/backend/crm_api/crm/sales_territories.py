"""Person-owned sales coverage using the platform's province/city/district codes."""
from copy import deepcopy

from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from ..models import CrmAdministrativeRegionSnapshot, CrmOrganizationSyncState, CrmSalesOrgSetting, Employee
from .region_directory import get_snapshot, local_snapshot

SETTING_KEY = 'sales-territories'
REVISION_KEY = 'sales-territories'


def ancestors(code, directory):
    row = directory.by_code.get(code)
    result = []
    while row and row['parentCode']:
        result.append(row['parentCode'])
        row = directory.by_code.get(row['parentCode'])
    return result


def normalize_codes(codes, directory):
    if not isinstance(codes, list) or len(codes) > 5000:
        raise ValueError('区域必须是代码列表，最多5000项')
    if any(not isinstance(code, str) or code not in directory.by_code for code in codes):
        raise ValueError('存在失效或不属于后台目录的区域，请刷新区域后重新选择')
    selected = set(codes)
    # Do not collapse manually selected siblings: explicit full coverage includes
    # future descendants, whereas individually selected areas do not.
    return sorted(code for code in selected if not selected.intersection(ancestors(code, directory)))


def legacy_map(items, directory):
    result = {}
    for region in items:
        for department in region.get('departments', []):
            for user_id, provinces in department.get('memberPlannedRegions', {}).items():
                codes = result.setdefault(str(user_id), set())
                for province in provinces:
                    row = directory.resolve(province, 'province')
                    if row:
                        codes.add(row['code'])
    return {user_id: sorted(codes) for user_id, codes in result.items()}


def assignment_map(directory=None):
    setting = CrmSalesOrgSetting.objects.filter(setting_key=SETTING_KEY).first()
    if setting is not None:
        return {row['userId']: list(row['regionCodes']) for row in setting.items}
    return {}


def assigned_provinces(user_id, *, directory=None, assignments=None):
    """Province-level procurement scope; callers enforce user eligibility.

    Partial city/district assignments contribute their province only for
    procurement matching. Customer access keeps its original fine-grained scope.
    """
    directory = directory or get_snapshot()
    assignments = assignment_map(directory) if assignments is None else assignments
    codes = {
        row['provinceCode'] for code in assignments.get(str(user_id), [])
        if (row := directory.by_code.get(code))
    }
    return [directory.by_code[code] for code in sorted(codes)]


def coverage_label(code, directory):
    row = directory.by_code.get(code)
    if not row:
        return f'区域已失效（{code}）'
    suffix = {'province': ' · 全省', 'city': ' · 全市', 'district': ''}[row['level']]
    return row['path'] + suffix


def project_legacy_settings(items):
    """Old clients can display full provinces without widening finer coverage."""
    from .permissions import build_crm_sales_org_scope
    directory = local_snapshot()
    assignments = assignment_map(directory)
    scope = build_crm_sales_org_scope()
    result = deepcopy(items)
    for region in result:
        for department in region.get('departments', []):
            dept_id = scope['department_id_by_key'].get(department['id'])
            members = set(scope['department_user_ids'].get(dept_id, set()))
            department['memberPlannedRegions'] = {}
            department['memberPlannedRegionCodes'] = {}
            department['memberTerritorySummaries'] = {}
            for user_id in members:
                codes = assignments.get(user_id, []) if directory else []
                provinces = [directory.by_code[code] for code in codes if code in directory.by_code and directory.by_code[code]['level'] == 'province']
                if provinces:
                    department['memberPlannedRegions'][user_id] = [row['name'] for row in provinces]
                    department['memberPlannedRegionCodes'][user_id] = [row['code'] for row in provinces]
                if codes:
                    department['memberTerritorySummaries'][user_id] = [coverage_label(code, directory) for code in codes]
    return result


def validate_legacy_region_edit(incoming, previous, *, preserved_department_keys=None):
    directory = get_snapshot()
    projected = project_legacy_settings(previous)
    before = legacy_map(projected, directory)
    # Scoped organization saves leave other departments verbatim. An unchanged
    # legacy field is not an attempt to overwrite the independent territory plan.
    old_depts = {d['id']: d for r in previous for d in r.get('departments', [])}
    projected_depts = {d['id']: d for r in projected for d in r.get('departments', [])}
    effective = deepcopy(incoming)
    for region in effective:
        for dept in region.get('departments', []):
            old = old_depts.get(dept['id'])
            if dept['id'] in (preserved_department_keys or set()) and old is not None and dept.get('memberPlannedRegions', {}) == old.get('memberPlannedRegions', {}):
                dept['memberPlannedRegions'] = projected_depts[dept['id']].get('memberPlannedRegions', {})
    after = legacy_map(effective, directory)
    # Removing a member or department does not remove their independent plan.
    for user_id, codes in after.items():
        if codes != before.get(user_id, []):
            raise ValueError('规划区域已独立，请在桌面端「设置 → 区域分配」中修改')
    incoming_ids = {user_id for region in incoming for dept in region.get('departments', [])
                    for user_id in dept.get('memberLevels', {})}
    for user_id in incoming_ids & before.keys():
        if before[user_id] and after.get(user_id, []) != before[user_id]:
            raise ValueError('规划区域已独立，请在桌面端「设置 → 区域分配」中修改')


def territory_paths(user_ids):
    """Effective, authoritative (province, city, district) coverage paths."""
    from .permissions import get_crm_sales_org_user_ids_for_department_ids
    directory = local_snapshot()
    if directory is None:
        return frozenset()
    candidate_ids = set(user_ids) & get_crm_sales_org_user_ids_for_department_ids()
    active_ids = set(Employee.objects.filter(user_id__in=candidate_ids,
        status=Employee.STATUS_ACTIVE, account_status=Employee.ACCOUNT_ENABLED).values_list('user_id', flat=True))
    assignments = assignment_map(directory)
    codes = {code for uid in active_ids for code in assignments.get(uid, [])}
    paths = set()
    for code in codes:
        row = directory.by_code.get(code)
        if not row:
            continue
        paths.add((row['provinceCode'], row['cityCode'] if row['level'] in ('city', 'district') else '',
                   code if row['level'] == 'district' else ''))
    return frozenset(paths)


def territory_query(user_ids=(), *, prefix='', paths=None):
    """Unknown lower-level geography never grants broader customer access."""
    paths = territory_paths(user_ids) if paths is None else paths
    query = Q(pk__in=[])
    for province, city, district in sorted(paths):
        condition = Q(**{prefix + 'province_code': province})
        if city:
            condition &= Q(**{prefix + 'city_code': city})
        if district:
            condition &= Q(**{prefix + 'district_code': district})
        query |= condition
    return query


def related_users_for_regions(province='', city='', district='', *, directory=None, assignments=None, employees=None):
    from .permissions import get_crm_sales_org_user_ids_for_department_ids
    directory = directory or local_snapshot()
    if directory is None:
        return []
    refs = directory.reference(province, city, district)
    codes = {row['code'] for row in refs.values() if row}
    assignments = assignment_map(directory) if assignments is None else assignments
    if employees is None:
        employees = Employee.objects.filter(user_id__in=get_crm_sales_org_user_ids_for_department_ids(), status=Employee.STATUS_ACTIVE, account_status=Employee.ACCOUNT_ENABLED)
    return [{'userId': employee.user_id, 'name': employee.name} for employee in employees
            if codes.intersection(assignments.get(employee.user_id, []))]


def _payload(org_revision, directory, management):
    from . import views
    # Read versions before the data they protect. A concurrent write then
    # causes a conservative conflict, never stale data with a newer version.
    sales_org_revision = views._configuration_revision_value(views.CRM_CONFIGURATION_SALES_ORG)
    revision = views._configuration_revision_value(REVISION_KEY)
    employees = views._serialize_employee_profiles_for_crm(
        list(Employee.objects.filter(user_id__in=management['userIds'], status=Employee.STATUS_ACTIVE,
                                     account_status=Employee.ACCOUNT_ENABLED).order_by('name', 'user_id')),
        management['departmentIds'],
    )
    assignments = assignment_map(directory)
    return {
        'employees': employees,
        'items': [{'userId': employee['userId'], 'regionCodes': assignments.get(employee['userId'], [])} for employee in employees],
        'revision': revision,
        'salesOrgRevision': sales_org_revision,
        'orgRevision': str(org_revision), 'regionRevision': directory.revision,
        'regions': directory.compatibility_tree(),
    }


@csrf_exempt
@require_http_methods(['GET', 'POST'])
def sales_territories(request):
    from . import views
    from .permissions import build_crm_sales_org_scope, invalidate_crm_sales_org_scope_cache
    from .sales_management import management_scope, deny_unless_manager
    management = management_scope(request)
    denied = deny_unless_manager(management)
    if denied is not None:
        return denied
    try:
        if request.method == 'POST':
            org_revision = views.refresh_auth_organization_snapshot(force=True)['orgRevision']
            invalidate_crm_sales_org_scope_cache()
            if hasattr(request, '_crm_request_context'):
                del request._crm_request_context
            management = management_scope(request)
            denied = deny_unless_manager(management)
            if denied is not None:
                return denied
        else:
            _, _, org_revision = views.get_auth_organization_snapshot()
    except views.AuthOrgClientError as exc:
        return JsonResponse({'error': str(exc)}, status=exc.status_code)
    directory = get_snapshot()
    if request.method == 'GET':
        management = management_scope(request)
        denied = deny_unless_manager(management)
        return denied if denied is not None else JsonResponse(_payload(org_revision, directory, management))
    data = views._body(request)
    conflict = views._org_revision_conflict(data, org_revision)
    if conflict is not None:
        return conflict
    if data.get('regionRevision') != directory.revision:
        return JsonResponse({'error': '区域目录已更新，请重新加载后核对', 'code': 'REGION_REVISION_CONFLICT'}, status=409)
    raw_items = data.get('items')
    if not isinstance(raw_items, list) or len(raw_items) > 5000:
        return JsonResponse({'error': '人员区域数据格式错误'}, status=400)
    with transaction.atomic():
        # Match the organisation synchroniser's lock order, then recheck the
        # version in case another worker synced while this request was waiting.
        sync_state = CrmOrganizationSyncState.objects.select_for_update().first()
        if sync_state is not None:
            conflict = views._org_revision_conflict(data, sync_state.org_revision)
            if conflict is not None:
                return conflict
        invalidate_crm_sales_org_scope_cache()
        org_state, conflict = views._lock_configuration_revision({'revision': data.get('salesOrgRevision')}, views.CRM_CONFIGURATION_SALES_ORG, '销售组织')
        if conflict is not None:
            return conflict
        invalidate_crm_sales_org_scope_cache()
        management = management_scope(request)
        denied = deny_unless_manager(management)
        if denied is not None:
            return denied
        current_directory = CrmAdministrativeRegionSnapshot.objects.select_for_update().get(pk='auth')
        if current_directory.revision != directory.revision:
            return JsonResponse({'error': '区域目录已更新，请重新加载后核对', 'code': 'REGION_REVISION_CONFLICT'}, status=409)
        state, conflict = views._lock_configuration_revision(data, REVISION_KEY, '区域分配')
        if conflict is not None:
            return conflict
        valid_ids = set(build_crm_sales_org_scope()['user_ids']) & set(Employee.objects.filter(status=Employee.STATUS_ACTIVE, account_status=Employee.ACCOUNT_ENABLED).values_list('user_id', flat=True))
        updates = {}
        try:
            for row in raw_items:
                if not isinstance(row, dict) or not isinstance(row.get('userId'), str) or row['userId'] not in valid_ids or row['userId'] in updates:
                    raise ValueError('包含重复、离职或不属于当前销售组织的人员，请刷新后核对')
                if row['userId'] not in management['userIds']:
                    return JsonResponse({'error': '只能修改所管理部门人员的区域分配'}, status=403)
                updates[row['userId']] = normalize_codes(row.get('regionCodes'), directory)
        except ValueError as exc:
            return JsonResponse({'error': str(exc)}, status=400)
        assignments = assignment_map(directory)
        before = deepcopy(assignments)
        assignments.update(updates)
        setting, _ = CrmSalesOrgSetting.objects.select_for_update().get_or_create(setting_key=SETTING_KEY)
        setting.items = [{'userId': uid, 'regionCodes': codes, 'regionRevision': directory.revision} for uid, codes in sorted(assignments.items())]
        setting.updated_by = views._actor(request)
        setting.save()
        for uid, codes in updates.items():
            if before.get(uid, []) != codes:
                views._record_crm_history(request, 'sales_territory', uid, Employee.objects.get(pk=uid).name, 'update',
                    '调整负责区域\n原区域：' + ('、'.join(coverage_label(c, directory) for c in before.get(uid, [])) or '未分配')
                    + '\n新区域：' + ('、'.join(coverage_label(c, directory) for c in codes) or '未分配'))
        views._advance_configuration_revision(state)
        views._advance_configuration_revision(org_state)
    views._bump_crm_default_cache_versions()
    return JsonResponse(_payload(org_revision, directory, management))
