"""Audited performance values. All monetary calculations are server-side Decimal."""
import csv
import uuid
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.utils import timezone

from . import access, presales_tasks as tasks
from .models import PresalesAccounting, PresalesValueConfirmation, ServiceProject
from .permissions import APP_PERMISSION_ADMIN
from .org_client import AuthOrgClientError, get_auth_organization_snapshot
from .services import create_audit_fields, touch_audit, record_project_event, request_identity

ITEMS = [
    ('d1', '空间规划与方案确认', 'designFee', 30),
    ('d2', '效果图与设计方案交付', 'designFee', 30),
    ('d3', '施工图（含智能化）交付', 'designFee', 30),
    ('d4', '中标回款或施工配合完成', 'designFee', 10),
    ('q1', '需求调研', 'grossProfit', 2),
    ('q2', '方案制作', 'grossProfit', 2),
    ('q3', '招投标配合', 'grossProfit', 6),
]
ITEM_MAP = {key: (label, basis, percent) for key, label, basis, percent in ITEMS}
CENT = Decimal('0.01')


def can_write(request):
    return access.management_user(request) and access.has_permission(request, APP_PERMISSION_ADMIN)


def require_admin(request):
    if not can_write(request):
        access.deny('只有应用系统管理员可以维护核算和确认产值')


def request_key(raw):
    try:
        return str(uuid.UUID(str(raw)))
    except (ValueError, AttributeError, TypeError):
        tasks.fail('请求编号必须为 UUID')


def check_keys(payload, allowed, required=()):
    if set(payload) - set(allowed) or not set(required) <= set(payload):
        tasks.fail('请求字段不完整或包含不支持的字段')


def money(raw, nonnegative=False):
    if raw is None:
        return None
    if not isinstance(raw, str):
        tasks.fail('金额必须使用元为单位的小数字符串或 null')
    try:
        value = Decimal(raw)
        if not value.is_finite() or abs(value) >= Decimal('100000000000000') or value != value.quantize(CENT) or (nonnegative and value < 0):
            raise ValueError
        return value.quantize(CENT)
    except (ValueError, InvalidOperation):
        tasks.fail('金额最多两位小数，设计费不得为负，金额绝对值须小于一百万亿元')


def iso_date(raw):
    try:
        if not isinstance(raw, str) or len(raw) != 10:
            raise ValueError
        return date.fromisoformat(raw)
    except ValueError:
        tasks.fail('确认日期须为 YYYY-MM-DD')


def current_config(project):
    return PresalesAccounting.objects.filter(project=project).first()


def expected(config, payload):
    revision = config.revision if config else 0
    if type(payload.get('expectedRevision')) is not int or payload['expectedRevision'] != revision:
        tasks.fail('核算资料已变化，请重新读取后核对', 'REVISION_CONFLICT', 409)


def record_json(row):
    return {'id': row.pk, 'itemKey': row.item_key, 'label': ITEM_MAP[row.item_key][0],
            'basis': str(row.basis), 'percent': row.percent, 'amount': str(row.amount),
            'ownerUserId': row.owner_user_id, 'ownerName': row.owner_name,
            'confirmedDate': row.confirmed_date.isoformat(), 'createdBy': row.created_by,
            'createdAt': row.created_at.isoformat(), 'revokedAt': row.revoked_at.isoformat() if row.revoked_at else None,
            'revokedBy': row.revoked_by, 'revokeReason': row.revoke_reason,
            'operator': row.operator_snapshot, 'revokeOperator': row.revoke_operator_snapshot}


def config_json(request, project):
    config = current_config(project)
    return {'projectId': project.pk, 'projectName': project.name, 'revision': config.revision if config else 0,
            'designFee': str(config.design_fee) if config and config.design_fee is not None else None,
            'grossProfit': str(config.gross_profit) if config and config.gross_profit is not None else None,
            'owners': config.owners if config else {},
            'items': [{'key': key, 'label': label, 'basisField': basis, 'percent': percent} for key, label, basis, percent in ITEMS],
            'confirmations': [record_json(r) for r in project.value_confirmations.all()],
            'abilities': {'canWrite': can_write(request)}}


def audit(request, project, action, **details):
    record_project_event(request, project, event_type='presales_accounting', title='产值核算：' + action, after=details)


def locked_project(request, project_id):
    initial = tasks.project(request, project_id, write=True)
    ServiceProject.objects.select_for_update().get(pk=initial.pk)
    return tasks.project(request, project_id, write=True)


@tasks.endpoint(['GET', 'PATCH'])
def accounting(request, project_id):
    if request.method == 'GET':
        return JsonResponse({'ok': True, 'item': config_json(request, tasks.project(request, project_id))})
    require_admin(request)
    payload = tasks.body(request)
    check_keys(payload, ['expectedRevision', 'designFee', 'grossProfit', 'owners'], ['expectedRevision'])
    with transaction.atomic():
        project = locked_project(request, project_id)
        config = current_config(project)
        expected(config, payload)
        active = list(project.value_confirmations.filter(revoked_at__isnull=True))
        config = config or PresalesAccounting(project=project, **create_audit_fields(request))
        before = {'designFee': str(config.design_fee) if config.design_fee is not None else None,
                  'grossProfit': str(config.gross_profit) if config.gross_profit is not None else None, 'owners': config.owners.copy()}
        for field, attr in [('designFee', 'design_fee'), ('grossProfit', 'gross_profit')]:
            if field in payload:
                value = money(payload[field], field == 'designFee')
                if value != getattr(config, attr) and any(ITEM_MAP[r.item_key][1] == field for r in active):
                    tasks.fail('对应金额已有确认，请先填写原因撤销相关确认', 'ACCOUNTING_LOCKED', 409)
                setattr(config, attr, value)
        if 'owners' in payload:
            owners = payload['owners']
            if not isinstance(owners, dict) or set(owners) - ITEM_MAP.keys() or any(not isinstance(v, str) or len(v) > 64 for v in owners.values()):
                tasks.fail('归属人须使用核算项和员工 userId')
            updated = config.owners.copy()
            changed = {key: uid for key, uid in owners.items() if uid != updated.get(key, {}).get('userId', '')}
            if any(r.item_key in changed for r in active):
                tasks.fail('该项已确认，请先撤销后更换归属人', 'ACCOUNTING_LOCKED', 409)
            if changed:
                _, employees, _ = get_auth_organization_snapshot()
                directory = {str(p.get('userId')): p for p in employees if isinstance(p, dict)
                             and str(p.get('status', 'active')).lower() in {'active', '在职', ''}
                             and str(p.get('accountStatus', 'enabled')).lower() in {'enabled', '启用', ''}}
                for key, uid in changed.items():
                    if not uid:
                        updated.pop(key, None)
                    else:
                        if uid not in directory:
                            tasks.fail('归属人必须是有效钉钉员工', 'INVALID_EMPLOYEE')
                        updated[key] = {'userId': uid, 'name': directory[uid].get('name') or uid}
            config.owners = updated
        if config.pk:
            touch_audit(config, request)
            config.revision += 1
        config.full_clean()
        config.save()
        audit(request, project, '维护资料', before=before, revision=config.revision)
        return JsonResponse({'ok': True, 'item': config_json(request, project)})


@tasks.endpoint(['POST'])
def confirm(request, project_id):
    require_admin(request)
    payload = tasks.body(request)
    check_keys(payload, ['expectedRevision', 'itemKey', 'confirmedDate', 'requestKey'], ['expectedRevision', 'itemKey', 'confirmedDate', 'requestKey'])
    key = payload['itemKey']
    if not isinstance(key, str) or key not in ITEM_MAP:
        tasks.fail('核算项无效')
    day, token = iso_date(payload['confirmedDate']), request_key(payload['requestKey'])
    with transaction.atomic():
        project = locked_project(request, project_id)
        old = project.value_confirmations.filter(created_by=request.auth_user_id, request_key=token).first()
        if old:
            if old.item_key != key or old.confirmed_date != day:
                tasks.fail('请求编号已用于其他确认', 'IDEMPOTENCY_CONFLICT', 409)
            return JsonResponse({'ok': True, 'item': config_json(request, project), 'confirmation': record_json(old)})
        config = current_config(project)
        expected(config, payload)
        label, basis_field, percent = ITEM_MAP[key]
        basis = getattr(config, 'design_fee' if basis_field == 'designFee' else 'gross_profit', None)
        owner = config.owners.get(key, {}) if config else {}
        if basis is None or not owner.get('userId'):
            tasks.fail('请先保存金额及该项归属人')
        if project.value_confirmations.filter(item_key=key, revoked_at__isnull=True).exists():
            tasks.fail('该项已确认', 'ALREADY_CONFIRMED', 409)
        row = PresalesValueConfirmation.objects.create(project=project, item_key=key, basis=basis, percent=percent,
            amount=(basis * Decimal(percent) / 100).quantize(CENT, rounding=ROUND_HALF_UP),
            owner_user_id=owner['userId'], owner_name=owner['name'], confirmed_date=day, request_key=token,
            operator_snapshot=request_identity(request), **create_audit_fields(request))
        touch_audit(config, request)
        config.revision += 1
        config.save()
        audit(request, project, '确认' + label, confirmationId=row.pk, **record_json(row))
        return JsonResponse({'ok': True, 'item': config_json(request, project), 'confirmation': record_json(row)}, status=201)


@tasks.endpoint(['POST'])
def revoke(request, project_id, confirmation_id):
    require_admin(request)
    payload = tasks.body(request)
    check_keys(payload, ['expectedRevision', 'reason', 'requestKey'], ['expectedRevision', 'reason', 'requestKey'])
    reason = payload['reason']
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 10000:
        tasks.fail('撤销必须填写原因，最多一万字')
    token = request_key(payload['requestKey'])
    with transaction.atomic():
        project = locked_project(request, project_id)
        row = project.value_confirmations.filter(pk=confirmation_id).first()
        if not row:
            tasks.fail('确认记录不存在', 'CONFIRMATION_NOT_FOUND', 404)
        if row.revoked_at:
            if row.revoke_request_key == token and row.revoked_by == request.auth_user_id and row.revoke_reason == reason.strip():
                return JsonResponse({'ok': True, 'item': config_json(request, project)})
            tasks.fail('该确认已撤销，请刷新', 'ALREADY_REVOKED', 409)
        config = current_config(project)
        expected(config, payload)
        row.revoked_at, row.revoked_by = timezone.now(), request.auth_user_id
        row.revoked_actor_id = getattr(request, 'auth_actor_user_id', '') or request.auth_user_id
        row.revoke_reason, row.revoke_request_key = reason.strip(), token
        row.revoke_operator_snapshot = request_identity(request)
        touch_audit(row, request)
        row.save()
        config.revision += 1
        touch_audit(config, request)
        config.save()
        audit(request, project, '撤销确认', confirmationId=row.pk, reason=row.revoke_reason, revision=config.revision)
        return JsonResponse({'ok': True, 'item': config_json(request, project)})


def report_departments(persons):
    """Enrich only report participants; organization outages do not hide values."""
    if not persons:
        return ''
    try:
        departments, employees, _ = get_auth_organization_snapshot()
    except AuthOrgClientError:
        return '部门目录读取失败，产值金额不受影响，请稍后刷新。'
    names = {str(row.get('deptId') or row.get('id')): row.get('name', '') for row in departments}
    for employee in employees:
        person = persons.get(str(employee.get('userId', '')))
        if person is None:
            continue
        direct = list(employee.get('departmentIds') or [])
        embedded = employee.get('departments') or []
        embedded_names = {str(row.get('deptId') or row.get('id')): row.get('name', '')
                          for row in embedded if isinstance(row, dict)}
        direct.extend(embedded_names)
        person['departmentNames'] = list(dict.fromkeys(
            name for key in direct if (name := names.get(str(key)) or embedded_names.get(str(key)))
        ))
    return ''


def report_data(request):
    now = timezone.localtime(timezone.now(), timezone.get_fixed_timezone(480)).date()
    try:
        year = int(request.GET.get('year', now.year))
        if not 1900 <= year <= 9998:
            raise ValueError
    except (ValueError, TypeError):
        tasks.fail('年份无效')
    period = request.GET.get('period', 'year')
    if period not in {'week', 'month', 'quarter', 'year', 'all'}:
        tasks.fail('周期无效')
    start, end = date(year, 1, 1), date(year + 1, 1, 1)
    from datetime import timedelta
    if period == 'week':
        start = now - timedelta(days=now.weekday())
        end = start + timedelta(days=7)
    elif period == 'month':
        start = now.replace(day=1)
        end = date(now.year + (now.month == 12), now.month % 12 + 1, 1)
    elif period == 'quarter':
        month = (now.month - 1) // 3 * 3 + 1
        start = date(now.year, month, 1)
        end = date(now.year + (month == 10), (month + 2) % 12 + 1, 1)
    visible = tasks.projects(request)
    name = request.GET.get('search', '').strip()[:200]
    if name:
        visible = visible.filter(name__icontains=name)
    events = PresalesValueConfirmation.objects.filter(project__in=visible, revoked_at__isnull=True)
    if period != 'all':
        events = events.filter(confirmed_date__gte=start, confirmed_date__lt=end)
    events = list(events.select_related('project'))
    grouped, persons = {}, {}
    total_d = total_p = Decimal(0)
    for event in events:
        amount = event.amount
        is_design = event.item_key.startswith('d')
        total_d += amount if is_design else 0
        total_p += 0 if is_design else amount
        grouped.setdefault(event.project_id, []).append(event)
        person = persons.setdefault(event.owner_user_id, {'userId': event.owner_user_id, 'name': event.owner_name,
                    'designValue': Decimal(0), 'presalesValue': Decimal(0), 'contributions': []})
        person['designValue' if is_design else 'presalesValue'] += amount
        person['contributions'].append({'projectId': event.project_id, 'projectName': event.project.name, **record_json(event)})
    total = total_d + total_p
    for person in persons.values():
        person['totalValue'] = person['designValue'] + person['presalesValue']
        person['sharePercent'] = str((person['totalValue'] / total * 100).quantize(
            Decimal('0.1'), rounding=ROUND_HALF_UP)) if total else None
        person['departmentNames'] = []
        for key in ['designValue', 'presalesValue', 'totalValue']:
            person[key] = str(person[key].quantize(CENT))
    department_error = report_departments(persons)
    configs = {r.project_id: r for r in PresalesAccounting.objects.filter(project__in=visible)}
    rows = []
    for project in visible.order_by('id'):
        config = configs.get(project.pk)
        confirmations = grouped.get(project.pk, [])
        rows.append({'id': project.pk, 'name': project.name,
                     'designFee': str(config.design_fee) if config and config.design_fee is not None else None,
                     'grossProfit': str(config.gross_profit) if config and config.gross_profit is not None else None,
                     'designValue': str(sum((r.amount for r in confirmations if r.item_key.startswith('d')), Decimal(0)).quantize(CENT)),
                     'presalesValue': str(sum((r.amount for r in confirmations if r.item_key.startswith('q')), Decimal(0)).quantize(CENT)),
                     'confirmations': [record_json(r) for r in confirmations]})
    design_fees = [r.design_fee for r in configs.values() if r.design_fee is not None]
    return {'ok': True, 'year': year, 'period': period, 'dateFrom': None if period == 'all' else start.isoformat(),
            'dateToExclusive': None if period == 'all' else end.isoformat(), 'dateBasis': 'confirmedDate',
            'scopeLabel': '当前用户可见项目', 'currency': 'CNY',
            'summary': {'designValue': str(total_d.quantize(CENT)), 'presalesValue': str(total_p.quantize(CENT)),
                        'totalValue': str((total_d + total_p).quantize(CENT)), 'eventCount': len(events), 'projectCount': len(grouped),
                        'designContractAmount': str(sum(design_fees, Decimal(0)).quantize(CENT)) if design_fees else None,
                        'knownDesignFeeCount': len(design_fees)},
            'projects': rows, 'people': sorted(persons.values(), key=lambda p: (-Decimal(p['totalValue']), p['userId'])),
            'departmentDirectoryError': department_error,
            'abilities': {'canWrite': can_write(request)}}


@tasks.endpoint(['GET'])
def output_report(request):
    return JsonResponse(report_data(request))


def csv_cell(value):
    value = '' if value is None else str(value)
    # Plain decimal amounts are safe spreadsheet values, including negative gross profit.
    import re
    if re.fullmatch(r'-?\d+(?:\.\d+)?', value):
        return value
    return "'" + value if value.lstrip().startswith(('=', '+', '-', '@')) else value


@tasks.endpoint(['GET'])
def output_export(request):
    data = report_data(request)
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="presales-performance.csv"'
    response.write('\ufeff')
    writer = csv.writer(response)
    writer.writerow(['项目', '确认项', '类型', '确认日期', '归属人', '基数（元）', '比例（%）', '确认金额（元）'])
    for row in data['projects']:
        for item in row['confirmations']:
            writer.writerow([csv_cell(v) for v in [row['name'], item['label'], '设计' if item['itemKey'].startswith('d') else '售前',
                item['confirmedDate'], item['ownerName'], item['basis'], item['percent'], item['amount']]])
    return response
