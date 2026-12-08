"""Project area performance, independent of financial confirmations.

Only authorized project rows enter totals. Configuration is opt-in, effective on
save, and never created by a GET. Allocations use integer 0.0001-area units.
"""
import csv
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_FLOOR, ROUND_HALF_UP, localcontext

from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.utils import timezone

from . import access, presales_tasks as tasks
from .models import PresalesAreaPerformance, ServiceProject
from .org_client import AuthOrgClientError, get_auth_organization_snapshot
from .presales_accounting import can_write, csv_cell
from .serializers import project_draft_version
from .services import create_audit_fields, touch_audit, record_project_event

UNIT = Decimal('0.0001')
ROLES = (
    ('spatial', '空间设计', None), ('modeling', '建模', '0.4'),
    ('rendering', '渲染', '0.8'), ('video', '视频', '0.6'),
    ('construction', '施工图', '0.7'), ('electrical', '强弱电', '0.6'),
    ('visual', '视觉设计', '0.3'),
)
COEFFICIENTS = ('difficulty', 'stage', 'result', 'spatial')
COEFFICIENT_RULES_VERSION = 1
COEFFICIENT_RULES = {
    'difficulty': (
        ('简单：复制的项目', '1.0'), ('中等：有部分难度项目', '1.2'),
        ('复杂：新品类项目、文化建设', '1.5'), ('难：全新品类且有难度的项目', '2.0'),
    ),
    'stage': (('概念方案', '0.2'), ('效果图', '0.4'), ('动画视频', '0.6'),
              ('视觉设计', '0.6'), ('工程量清单', '0.6'), ('施工图', '0.8'), ('竣工图', '1.0')),
    'result': (('停滞', '0.5'), ('中途终止', '0.5'), ('设计中', '0.6'),
               ('提交图纸/清单', '0.6'), ('投标失败', '0.7'), ('投标成功', '1.0')),
}


def coefficient_rules_json():
    return {'coefficientRulesVersion': COEFFICIENT_RULES_VERSION,
            'coefficientRules': {key: [{'name': name, 'coefficient': coefficient} for name, coefficient in rows]
                                 for key, rows in COEFFICIENT_RULES.items()}}


def historical_coefficient_fields(values):
    fields = []
    for key, rows in COEFFICIENT_RULES.items():
        name, coefficient = values[key + 'Name'], values[key + 'Coefficient']
        if not name and coefficient is None:
            continue
        expected = dict(rows).get(name)
        if expected is None or coefficient is None or Decimal(coefficient) != Decimal(expected):
            fields.append(key)
    return fields


def validated_coefficient(payload, key, before):
    name = payload[key + 'Name']
    if not isinstance(name, str) or len(name.strip()) > 100:
        tasks.fail('系数名称最多100字')
    name = name.strip()
    coefficient = decimal_value(payload[key + 'Coefficient'], '系数')
    previous = before[key + 'Coefficient']
    # A historical pair may survive unchanged; it cannot authorize a new custom
    # pair or a changed coefficient, including from an old client.
    if name == before[key + 'Name'] and coefficient == (Decimal(previous) if previous is not None else None):
        return name, coefficient
    if not name and coefficient is None:
        return name, coefficient
    expected = dict(COEFFICIENT_RULES[key]).get(name)
    if expected is None or coefficient is None or coefficient != Decimal(expected):
        tasks.fail('请选择固定计分选项并使用对应系数；历史配置只能原样保留', 'INVALID_COEFFICIENT_RULE')
    return name, coefficient


def decimal_value(raw, label, *, maximum=Decimal('1000'), places=6):
    if raw is None or raw == '':
        return None
    try:
        if not isinstance(raw, str) or len(raw) > 40:
            raise ValueError
        value = Decimal(raw)
        if not value.is_finite() or not 0 <= value <= maximum or value != value.quantize(Decimal(10) ** -places):
            raise ValueError
        return value
    except (ValueError, InvalidOperation):
        tasks.fail(f'{label}须为0至{maximum}、最多{places}位小数的字符串，或留空')


def text_area(value):
    return None if value is None else format(value.quantize(UNIT, rounding=ROUND_HALF_UP), 'f')


def allocate(total, people):
    """Largest remainders, with userId tie-breaking independent of input order."""
    units = int(total / UNIT)
    shares = [(person, Decimal(units) * Decimal(person['percent']) / 100) for person in people]
    bases = [int(raw.to_integral_value(rounding=ROUND_FLOOR)) for _, raw in shares]
    order = sorted(range(len(shares)), key=lambda i: (-(shares[i][1] - bases[i]), shares[i][0]['userId']))
    for i in order[:units - sum(bases)]:
        bases[i] += 1
    return [{**person, 'area': text_area(Decimal(bases[i]) * UNIT)} for i, (person, _) in enumerate(shares)]


def info(project):
    data = project.business_data if isinstance(project.business_data, dict) else {}
    value = data.get('projectInfo')
    return value if isinstance(value, dict) else {}


def config_values(config):
    values = {'roles': config.roles if config else {}}
    for prefix in COEFFICIENTS:
        value = getattr(config, prefix + '_coefficient') if config else None
        values[prefix + 'Coefficient'] = str(value) if value is not None else None
        if prefix != 'spatial':
            values[prefix + 'Name'] = getattr(config, prefix + '_name') if config else ''
    return values


def calculate(project, config):
    values = config_values(config)
    source = info(project)
    design = source.get('designArea')
    try:
        design = Decimal(str(design)) if design is not None and design != '' else None
        if design is not None and (not design.is_finite() or design < 0):
            design = None
    except InvalidOperation:
        design = None
    needed = [values[key + 'Coefficient'] for key in ('difficulty', 'stage', 'result')]
    named = all(values[key + 'Name'] for key in ('difficulty', 'stage', 'result'))
    with localcontext() as ctx:
        ctx.prec = 60
        performance = design if design is not None and named and all(v is not None for v in needed) else None
        if performance is not None:
            for coefficient in needed:
                performance *= Decimal(coefficient)
            performance = performance.quantize(UNIT, rounding=ROUND_HALF_UP)
        roles = []
        for key, label, fixed in ROLES:
            role = values['roles'].get(key, {})
            state = role.get('state', 'unconfigured')
            coefficient = fixed if fixed is not None else values['spatialCoefficient']
            amount = Decimal(0) if state == 'excluded' else (
                (performance * Decimal(coefficient)).quantize(UNIT, rounding=ROUND_HALF_UP)
                if state == 'participating' and performance is not None and coefficient is not None else None)
            participants = role.get('people', []) if state == 'participating' else []
            allocations = allocate(amount, participants) if amount is not None and participants else [
                {**person, 'area': None} for person in participants]
            roles.append({'key': key, 'label': label, 'state': state, 'coefficient': coefficient,
                          'area': text_area(amount), 'people': allocations})
    return {'id': project.pk, 'projectId': project.pk, 'name': project.name,
            'totalArea': source.get('totalArea'), 'designArea': None if design is None else str(design),
            **values, 'roles': roles, 'performanceArea': text_area(performance),
            'historicalCoefficientFields': historical_coefficient_fields(values),
            'pending': performance is None or any(r['state'] == 'unconfigured' or r['area'] is None for r in roles),
            'revision': config.revision if config else 0, 'designAreaSourceVersion': project_draft_version(project)}


def config_json(request, project):
    config = PresalesAreaPerformance.objects.filter(project=project).first()
    return {**calculate(project, config), **coefficient_rules_json(), 'config': config_values(config),
            'updatedAt': config.updated_at.isoformat() if config else None,
            'abilities': {'canWrite': bool(can_write(request) and access.can_manage_project(request, project)
                                          and not project.deleted_at)}}


def validate_roles(raw, previous):
    if not isinstance(raw, dict) or set(raw) != {key for key, _, _ in ROLES}:
        tasks.fail('须明确配置七类岗位')
    # No directory request is needed to clear all roles or retain historical people.
    old_by_role = {key: {p['userId']: p for p in role.get('people', [])} for key, role in previous.items()}
    newly_assigned = set()
    for key, role in raw.items():
        if not isinstance(role, dict) or set(role) != {'state', 'people'} or role['state'] not in {'unconfigured', 'participating', 'excluded'} or not isinstance(role['people'], list):
            tasks.fail('岗位须包含参与状态和人员分配')
        for p in role['people']:
            if not isinstance(p, dict) or set(p) != {'userId', 'percent'} or not isinstance(p['userId'], str) or not p['userId'] or len(p['userId']) > 64:
                tasks.fail('岗位人员必须使用真实 userId 和比例')
            if p['userId'] not in old_by_role.get(key, {}):
                newly_assigned.add(p['userId'])
    employees = {}
    if newly_assigned:
        _, rows, _ = get_auth_organization_snapshot()
        employees = {str(p.get('userId')): p for p in rows if p.get('active') is not False and p.get('enabled') is not False and p.get('isActive') is not False}
    result = {}
    for key, role in raw.items():
        state, people = role['state'], role['people']
        if state != 'participating' and people:
            tasks.fail('未配置或不参与的岗位不能保留人员分配')
        if state == 'participating' and (not people or len(people) > 100):
            tasks.fail('参与岗位须分配1至100名人员')
        seen, values = set(), []
        for person in people:
            uid = person['userId']
            percent = decimal_value(person['percent'], '人员比例', maximum=Decimal(100), places=4)
            if uid in seen or percent is None or percent <= 0:
                tasks.fail('同岗人员不能重复，比例必须大于0')
            seen.add(uid)
            employee = employees.get(uid) or old_by_role.get(key, {}).get(uid)
            if not employee:
                tasks.fail('人员不存在或已停用，请重新选择')
            values.append({'userId': uid, 'name': str(employee.get('name') or uid)[:128], 'percent': str(percent)})
        if state == 'participating' and sum((Decimal(p['percent']) for p in values), Decimal(0)) != 100:
            tasks.fail('同一岗位的分配比例合计必须为100%')
        result[key] = {'state': state, 'people': values}
    return result


@tasks.endpoint(['GET', 'PATCH'])
def configuration(request, project_id):
    if request.method == 'GET':
        return JsonResponse({'ok': True, 'item': config_json(request, tasks.project(request, project_id))})
    if not can_write(request):
        access.deny('只有应用系统管理员可以维护面积计分')
    payload = tasks.body(request)
    allowed = {key + 'Coefficient' for key in COEFFICIENTS} | {key + 'Name' for key in ('difficulty', 'stage', 'result')} | {'roles', 'expectedRevision', 'designAreaSourceVersion'}
    if set(payload) != allowed:
        tasks.fail('计分字段不完整或包含不支持的字段')
    with transaction.atomic():
        initial = tasks.project(request, project_id, write=True)
        project = ServiceProject.objects.select_for_update().get(pk=initial.pk)
        access.require_project(request, project, manage=True)
        if project.deleted_at:
            tasks.fail('项目已结束，不可维护计分', 'PROJECT_ENDED', 409)
        config = PresalesAreaPerformance.objects.filter(project=project).first()
        if type(payload['expectedRevision']) is not int or payload['expectedRevision'] != (config.revision if config else 0) or payload['designAreaSourceVersion'] != project_draft_version(project):
            tasks.fail('计分配置或设计面积来源已变化，请重新读取核对；当前输入已保留', 'REVISION_CONFLICT', 409)
        before = config_values(config)
        config = config or PresalesAreaPerformance(project=project, revision=0, **create_audit_fields(request))
        for prefix in COEFFICIENTS:
            if prefix == 'spatial':
                setattr(config, prefix + '_coefficient', decimal_value(payload[prefix + 'Coefficient'], '系数'))
            else:
                name, coefficient = validated_coefficient(payload, prefix, before)
                setattr(config, prefix + '_name', name)
                setattr(config, prefix + '_coefficient', coefficient)
        config.roles = validate_roles(payload['roles'], config.roles)
        config.revision += 1
        touch_audit(config, request)
        config.full_clean()
        config.save()
        record_project_event(request, project, event_type='presales_area_performance', title='保存面积绩效计分',
                             before=before, after={**config_values(config), 'revision': config.revision,
                             'designArea': info(project).get('designArea'), 'designAreaSourceVersion': project_draft_version(project)})
        return JsonResponse({'ok': True, 'item': config_json(request, project)})


def bounds(request):
    now = timezone.localtime(timezone.now(), timezone.get_fixed_timezone(480)).date()
    try:
        year = int(request.GET.get('year', now.year))
        if not 1900 <= year <= 9998:
            raise ValueError
    except (TypeError, ValueError):
        tasks.fail('年份无效')
    period = request.GET.get('period', 'year')
    if period == 'all':
        return year, period, None, None
    start, end = date(year, 1, 1), date(year + 1, 1, 1)
    if period == 'week':
        start = now - timedelta(days=now.weekday())
        end = start + timedelta(days=7)
    elif period == 'month':
        start, end = now.replace(day=1), date(now.year + (now.month == 12), now.month % 12 + 1, 1)
    elif period == 'quarter':
        month = (now.month - 1) // 3 * 3 + 1
        start, end = date(now.year, month, 1), date(now.year + (month == 10), (month + 2) % 12 + 1, 1)
    elif period != 'year':
        tasks.fail('周期无效')
    return year, period, start, end


def employee_departments(row):
    return {str(v) for v in row.get('departmentIds', [])} | {
        str(v.get('deptId') or v.get('id')) for v in row.get('departments', []) if isinstance(v, dict)}


def directory_summary(people, department):
    try:
        departments, employees, _ = get_auth_organization_snapshot()
    except AuthOrgClientError:
        return ([] if department else list(people.values())), [], '组织目录读取失败，部门占比暂不可用；所选部门的人员范围暂无法确定。', []
    ids = {str(d.get('deptId') or d.get('id')): d for d in departments}
    selected = set(ids) if not department else {department}
    if department and department not in ids:
        tasks.fail('部门不存在，请重新选择')
    while True:
        children = {key for key, d in ids.items() if str(d.get('parentId') or d.get('parentDeptId') or '') in selected}
        if children <= selected:
            break
        selected |= children
    members = {str(e.get('userId')): e for e in employees}
    unmatched, filtered = [], []
    for uid, person in people.items():
        employee = members.get(uid)
        direct = employee_departments(employee) if employee else set()
        person['departmentNames'] = list(dict.fromkeys(ids[d].get('name', d) for d in sorted(direct) if d in ids))
        if not direct.intersection(ids):
            unmatched.append({'userId': uid, 'name': person['name'], 'totalArea': person['totalArea']})
        if not department or direct & selected:
            filtered.append(person)
    denominator = sum((Decimal(p['totalArea']) for p in filtered if p['departmentNames'] and p['totalArea'] is not None), Decimal(0))
    for person in filtered:
        # Unknown membership is never presented as an organization percentage.
        person['sharePercent'] = str((Decimal(person['totalArea']) / denominator * 100).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)) if denominator and person['departmentNames'] and person['totalArea'] is not None else None
    return filtered, [{'value': key, 'label': str(d.get('name') or key), 'parentId': str(d.get('parentId') or d.get('parentDeptId') or '')} for key, d in ids.items()], '', unmatched


def report_data(request):
    with localcontext() as context:
        context.prec = 60
        return _report_data(request)


def _report_data(request):
    from .presales_start import project_start_fields, NOTE
    from .presales_statistics import area_totals
    from datetime import date
    year, period, start, end = bounds(request)
    projects = tasks.projects(request)
    search = request.GET.get('search', '').strip()[:200]
    if search:
        projects = projects.filter(name__icontains=search)
    configs = {c.project_id: c for c in PresalesAreaPerformance.objects.filter(project__in=projects)}
    rows, people = [], {}
    for project in projects.order_by('id'):
        started = project.actual_start_date or timezone.localtime(project.created_at, timezone.get_fixed_timezone(480)).date()
        unified = request.GET.get('startedAtBasis') == 'crmSchemePenetration'
        fields = project_start_fields(project)
        if unified:
            started = date.fromisoformat(fields['presalesStartedAt']) if fields['presalesStartedAt'] else None
        if start and (started is None or not start <= started < end):
            continue
        row = calculate(project, configs.get(project.pk))
        row['startedAt'] = started.isoformat() if started else None
        row.update(fields)
        row['abilities'] = {'canWrite': bool(can_write(request) and access.can_manage_project(request, project) and not project.deleted_at)}
        rows.append(row)
        for role in row['roles']:
            for allocation in role['people']:
                uid = allocation['userId']
                person = people.setdefault(uid, {'userId': uid, 'name': allocation['name'], 'departmentNames': [],
                    'roleAreas': {key: Decimal(0) for key, _, _ in ROLES}, 'rolePendingCounts': {key: 0 for key, _, _ in ROLES},
                    'roleKnownCounts': {key: 0 for key, _, _ in ROLES}, 'knownAreaCount': 0, 'totalArea': Decimal(0), 'pendingCount': 0,
                    'sharePercent': None, 'contributions': []})
                amount = Decimal(allocation['area']) if allocation['area'] is not None else None
                if amount is None:
                    person['pendingCount'] += 1
                    person['rolePendingCounts'][role['key']] += 1
                else:
                    person['knownAreaCount'] += 1
                    person['roleKnownCounts'][role['key']] += 1
                    person['roleAreas'][role['key']] += amount
                    person['totalArea'] += amount
                person['contributions'].append({'projectId': project.pk, 'projectName': project.name,
                    'role': role['label'], 'area': allocation['area']})
    for person in people.values():
        person['totalArea'] = text_area(person['totalArea']) if person['knownAreaCount'] or not person['pendingCount'] else None
        person['roleAreas'] = {key: None if person['rolePendingCounts'][key] and not person['roleKnownCounts'][key] else text_area(value) for key, value in person['roleAreas'].items()}
        del person['roleKnownCounts']
    persons, departments, error, unmatched = directory_summary(people, request.GET.get('departmentId', ''))
    totals = area_totals(rows)
    return {'ok': True, **coefficient_rules_json(), 'year': year, 'period': period, 'dateFrom': start.isoformat() if start else None,
            'dateToExclusive': end.isoformat() if end else None, 'dateBasis': 'projectStartedAt',
            'dateBasisNote': NOTE if request.GET.get('startedAtBasis') == 'crmSchemePenetration' else '项目实际启动日期；缺少时沿用项目创建日期（上海时区）',
            'supportedCapabilities': ['authoritativeStart', 'totalProjectArea'],
            'scopeLabel': '当前可见项目范围', 'unit': '㎡', 'roles': [{'key': k, 'label': label, 'coefficient': coefficient} for k, label, coefficient in ROLES],
            'summary': {**totals, 'missingTotalAreaCount': len(rows) - totals['knownTotalAreaCount'], 'projectCount': len(rows), 'pendingCount': sum(row['pending'] for row in rows),
                        'personalAreaTotal': text_area(sum((Decimal(p['totalArea']) for p in persons if p['totalArea'] is not None), Decimal(0)))},
            'items': rows, 'people': sorted(persons, key=lambda p: (p['name'], p['userId'])),
            'departments': departments, 'departmentDirectoryError': error, 'unmatchedPeople': unmatched,
            'abilities': {'canWrite': bool(can_write(request))}}


def csv_rows(data, kind):
    def value(raw, missing='待完善'):
        return missing if raw is None or raw == '' else raw

    if kind == 'person':
        yield ['人员', '部门'] + [label + '（㎡）' for _, label, _ in ROLES] + ['面积合计（㎡）', '部门占比（%）', '待完善项', '贡献项目']
        for p in data['people']:
            yield [p['name'], '读取失败' if data['departmentDirectoryError'] else ' / '.join(p['departmentNames']) or '未匹配部门'] + [v if v is not None else '待完善' for v in p['roleAreas'].values()] + [p['totalArea'] if p['totalArea'] is not None else '待完善', p['sharePercent'] or '—', p['pendingCount'], '；'.join(c['projectName'] + ' / ' + c['role'] + ' / ' + (c['area'] if c['area'] is not None else '待完善') for c in p['contributions'])]
    else:
        yield ['项目', '总面积（㎡）', '设计面积（㎡）', '难度', '难度系数', '最终设计阶段', '阶段系数', '项目结果', '结果系数', '绩效面积（㎡）'] + [part for _, label, _ in ROLES for part in (label + '人员', label + '计分面积（㎡）')]
        for row in data['items']:
            yield [row['name'], value(row['totalArea'], '未填写'), value(row['designArea'], '未填写')] + [value(row[key]) for key in ('difficultyName', 'difficultyCoefficient', 'stageName', 'stageCoefficient', 'resultName', 'resultCoefficient', 'performanceArea')] + [part for role in row['roles'] for part in ('；'.join(p['name'] + ' ' + p['percent'] + '%' + ('（待完善）' if p['area'] is None else ' / ' + p['area'] + '㎡') for p in role['people']) or {'unconfigured':'待完善', 'excluded':'不参与'}.get(role['state'], ''), role['area'] if role['area'] is not None else '待完善')]


@tasks.endpoint(['GET'])
def report(request):
    data = report_data(request)
    kind = request.GET.get('export')
    if kind:
        if kind not in {'area', 'person'}:
            tasks.fail('不支持的导出类型')
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="presales-area-{kind}.csv"'
        response.write('\ufeff')
        writer = csv.writer(response)
        writer.writerow(['年份', data['year'], '周期', data['period'], data['scopeLabel'], '单位：㎡', data['dateBasisNote']])
        writer.writerows([csv_cell(value) for value in row] for row in csv_rows(data, kind))
        if kind == 'area' and request.GET.get('startedAtBasis') == 'crmSchemePenetration':
            summary = data['summary']
            writer.writerow(['项目汇总', '项目数量', summary['projectCount'], '项目总面积（㎡）', summary['totalArea'],
                             '已填写数量', summary['knownTotalAreaCount'], '缺失数量', summary['missingTotalAreaCount']])
        return response
    page, size = tasks.views._page(request)
    data['total'] = len(data['items'])
    data['items'] = data['items'][(page - 1) * size:page * size]
    data.update(page=page, pageSize=size)
    return JsonResponse(data)
