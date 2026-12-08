"""Versioned two-level directories; reads and claim writes share the same authority."""
from copy import deepcopy
from hashlib import sha256
import re
from collections import Counter

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .access import is_admin, user_id
from .accounting_subjects import ACCOUNTING_SUBJECT_DEFAULTS, _directory
from .expense_categories import CATEGORY_GROUPS, effective_categories, historical_category_definitions
from .models import ExpenseConfiguration

KINDS = ('expense-categories', 'accounting-subjects')


def config_key(kind):
    return f'information-{kind}'


def stable_id(prefix, name):
    return f'{prefix}-{sha256(name.encode()).hexdigest()[:20]}'


def seed_catalog(kind):
    group_names = []
    if kind == 'expense-categories':
        configured = ExpenseConfiguration.objects.filter(key=kind).values_list('data', flat=True).first()
        rows = [row for row in effective_categories(configured) if not row.get('legacyOnly')]
        if configured is None:
            group_names = CATEGORY_GROUPS
    else:
        rows = [{'id': stable_id('subject', name), 'name': name, 'group': group, 'enabled': True}
                for group, names in _directory['groups'].items() for name in names]
    # Keep default first-level categories even before any expense is assigned.
    # Explicit saved lists, including an empty list, remain authoritative.
    groups = {name: {'id': stable_id('group', name), 'name': name, 'enabled': True} for name in group_names}
    items = []
    for row in rows:
        name = row.get('group') or '其他类型'
        group = groups.setdefault(name, {'id': stable_id('group', name), 'name': name, 'enabled': True})
        items.append({**row, 'groupId': group['id']})
        items[-1].pop('group', None)
    return {'groups': list(groups.values()), 'items': items}


def catalog_state(kind):
    state = ExpenseConfiguration.objects.filter(key=config_key(kind)).first()
    if state:
        data, revision = {key: deepcopy(state.data[key]) for key in ('groups', 'items')}, state.revision
    else:
        legacy = ExpenseConfiguration.objects.filter(key=kind).first() if kind == 'expense-categories' else None
        data, revision = seed_catalog(kind), legacy.revision if legacy else 0
    if kind == 'expense-categories':
        for row in data['items']:
            # Materialize the former defaults by stable ID. Empty means explicitly
            # unlinked; subject renames/deletions must not restore a name fallback.
            name = ACCOUNTING_SUBJECT_DEFAULTS.get(row['name'])
            row.setdefault('accountingSubjectId', stable_id('subject', name) if name else '')
    return state, data, revision


def flatten_catalog(data):
    groups = {row['id']: row for row in data['groups']}
    return [{**row, 'group': groups[row['groupId']]['name'],
             'enabled': row['enabled'] and groups[row['groupId']]['enabled']}
            for row in data['items']]


def subject_leaf_categories(subjects=None, categories=None):
    """Project an unclassified subject into a selectable leaf without writing config.

    Explicit links (including disabled children) take precedence. Category names
    are persisted as unique strings, so ambiguous short names use the full path.
    """
    if subjects is None:
        _, subjects, _ = catalog_state('accounting-subjects')
    if categories is None:
        _, categories, _ = catalog_state('expense-categories')
    linked = {row.get('accountingSubjectId') for row in categories['items']}
    reserved = {row['name'] for row in categories['items']}
    disabled_groups = {value for group in categories['groups'] if not group['enabled']
                       for value in (group['id'], group['name'])}
    candidates = [row for row in flatten_catalog(subjects) if row['enabled'] and row['id'] not in linked
                  and row['groupId'] not in disabled_groups and row['group'] not in disabled_groups]
    names = {row['id']: re.split(r'[-－—–]', row['name'])[-1].strip() or row['name'] for row in candidates}
    counts = Counter(names.values())
    leaves = []
    for row in candidates:
        name = names[row['id']]
        if name in reserved or counts[name] > 1:
            name = row['name']
        # Explicitly unlinked/disabled same-name categories stay authoritative.
        if name in reserved or len(name) > 64:
            continue
        reserved.add(name)
        leaves.append({'id': stable_id('subject-leaf', row['id']), 'name': name,
                       'groupId': row['groupId'], 'group': row['group'], 'enabled': True,
                       'code': stable_id('SUBJECT', row['id']), 'requiresInvoice': True,
                       'documentType': '普通报销单', 'catalogVersion': 1,
                       'accountingSubjectId': row['id'], 'subjectLeaf': True})
    return leaves


def category_definitions(*, for_new=False):
    state = ExpenseConfiguration.objects.filter(key=config_key('expense-categories')).first()
    if state:
        rows = flatten_catalog(state.data)
        if not for_new:
            rows = [*state.data.get('retired', []), *rows]
    else:
        configured = ExpenseConfiguration.objects.filter(key='expense-categories').values_list('data', flat=True).first()
        rows = [*historical_category_definitions(), *effective_categories(configured)]
    return list({row['name']: row for row in [*rows, *subject_leaf_categories()]}.values())


def accounting_directory():
    _, data, _ = catalog_state('accounting-subjects')
    rows = [row for row in flatten_catalog(data) if row['enabled']]
    subjects = {row['id']: row['name'] for row in rows}
    category_state, categories, _ = catalog_state('expense-categories')
    defaults = {key: value for key, value in ACCOUNTING_SUBJECT_DEFAULTS.items() if value in subjects.values()}
    if category_state:
        for row in flatten_catalog(categories):
            link = row.get('accountingSubjectId', '')
            # A managed category row is authoritative, including an explicit
            # disabled or cleared relationship, so it can override bundled defaults.
            defaults.pop(row['name'], None)
            if link:
                if row['enabled'] and link in subjects:
                    defaults[row['name']] = subjects[link]
    defaults.update({row['name']: subjects[row['accountingSubjectId']]
                     for row in subject_leaf_categories(data, categories)})
    return {'expenseCategorySubjectVersion': 1, 'expenseSubjectLeafVersion': 1,
            'expenseAccountingSubjects': [row['name'] for row in rows],
            'expenseAccountingSubjectOptions': [{'value': row['name'], 'label': row['name'], 'category': row['group']} for row in rows],
            'expenseAccountingSubjectDefaults': defaults}


def normalize_catalog(kind, data):
    if (not isinstance(data, dict) or not isinstance(data.get('groups'), list)
            or not isinstance(data.get('items'), list) or len(data['groups']) > 100 or len(data['items']) > 1000):
        raise ValueError('请提供一级分组和二级明细，最多 100 个分组、1000 条明细')

    def text(row, key, limit, required=True):
        value = row.get(key, '')
        if not isinstance(value, str) or len(value.strip()) > limit or (required and not value.strip()):
            raise ValueError(f'{key} 不能为空且不能超过 {limit} 个字符')
        return value.strip()

    def entry(row, max_name):
        if not isinstance(row, dict) or type(row.get('enabled')) is not bool:
            raise ValueError('状态必须为启用或停用')
        return {'id': text(row, 'id', 80), 'name': text(row, 'name', max_name), 'enabled': row['enabled']}

    groups = [entry(row, 64) for row in data['groups']]
    group_ids = {row['id'] for row in groups}
    items = []
    for row in data['items']:
        item = entry(row, 64 if kind == 'expense-categories' else 255)
        item['groupId'] = text(row, 'groupId', 80)
        if item['groupId'] not in group_ids:
            raise ValueError('明细必须归入现有的一级分组')
        if kind == 'expense-categories':
            if type(row.get('requiresInvoice')) is not bool or row.get('documentType') not in ('普通报销单', '专用报销单'):
                raise ValueError('请设置有效的发票要求和单据归类')
            item.update(code=text(row, 'code', 64), description=text(row, 'description', 255, False),
                        requiresInvoice=row['requiresInvoice'], documentType=row['documentType'], catalogVersion=1)
            if 'accountingSubjectId' in row:
                item['accountingSubjectId'] = text(row, 'accountingSubjectId', 80, False)
        items.append(item)
    for rows, keys in ((groups, ('id', 'name')), (items, ('id', 'name', 'code') if kind == 'expense-categories' else ('id', 'name'))):
        for key in keys:
            if len({row[key] for row in rows}) != len(rows):
                raise ValueError('名称、编码和标识不能重复')
    return {'groups': groups, 'items': items}


def normalize_category_links(value):
    if (not isinstance(value, dict) or type(value.get('revision')) is not int or value['revision'] < 0
            or not isinstance(value.get('items'), list) or len(value['items']) > 1000):
        raise ValueError('费用分类关联及版本格式错误，请重新加载')
    links = {}
    for row in value['items']:
        if (not isinstance(row, dict) or not isinstance(row.get('id'), str) or not 0 < len(row['id']) <= 80
                or not isinstance(row.get('accountingSubjectId'), str) or len(row['accountingSubjectId']) > 80
                or row['id'] in links):
            raise ValueError('费用分类关联格式错误或重复')
        links[row['id']] = row['accountingSubjectId']
    return links


def validate_subject_categories(subjects, categories):
    """Every subject has an explicit classification or an unambiguous default.

    Disabled entries retain their classification for administration/history;
    normal option reads continue to honor their disabled state.
    """
    visible_subjects = {key: [{**row, 'enabled': True} for row in subjects[key]] for key in ('groups', 'items')}
    visible_categories = {**categories, 'groups': [{**row, 'enabled': True} for row in categories['groups']]}
    covered = {row.get('accountingSubjectId') for row in categories['items']}
    covered.update(row['accountingSubjectId'] for row in subject_leaf_categories(visible_subjects, visible_categories))
    missing = [row['name'] for row in subjects['items'] if row['id'] not in covered]
    if missing:
        raise ValueError(f'二级科目“{missing[0]}”至少需要一个费用分类；默认分类名称重复或过长，请新增或关联费用分类')


def save_catalog(request, kind, state, before, data, revision):
    if state is not None and data == before:
        return revision
    retired = state.data.get('retired', []) if state else []
    if kind == 'expense-categories':
        current_names = {row['name'] for row in data['items']}
        retired = list({row['name']: {**row, 'enabled': False, 'legacyOnly': True}
                        for row in [*retired, *category_definitions()]
                        if row['name'] not in current_names}.values())
    state = state or ExpenseConfiguration(key=config_key(kind))
    state.revision = revision + 1
    state.data = {**data, 'retired': retired}
    state.updated_by = user_id(request)
    state.save()
    ExpenseConfiguration.objects.create(key=f'{config_key(kind)}-audit:{state.revision}', updated_by=user_id(request), data={
        'before': before, 'after': data, 'revision': state.revision, 'userId': user_id(request),
        'userName': str(getattr(request, 'auth_user_name', '') or user_id(request)),
        'actorId': str(getattr(request, 'auth_actor_user_id', '') or user_id(request)),
        'actorName': str(getattr(request, 'auth_actor_name', '') or user_id(request)), 'time': timezone.now().isoformat(),
    })
    return state.revision


@csrf_exempt
@require_http_methods(['GET', 'PUT'])
def information_catalog(request, kind):
    from .views import _error, _json_body
    if kind not in KINDS:
        return _error('信息分类不存在', status=404, code='CATALOG_NOT_FOUND')
    if request.method == 'GET':
        _, data, revision = catalog_state(kind)
        return JsonResponse({'data': data, 'revision': revision, 'informationCatalogVersion': 1, 'expenseCategorySubjectVersion': 1, 'subjectCategoryEditVersion': 1, 'subjectCategoryCreateVersion': 1})
    if not is_admin(request):
        return _error('只有报销管理员可以维护信息分类', status=403, code='SYSTEM_ADMIN_REQUIRED')
    payload = _json_body(request)
    if not isinstance(payload, dict) or type(payload.get('revision')) is not int or payload['revision'] < 0:
        return _error('配置版本格式错误，请重新加载', status=400, code='INVALID_CATALOG')
    try:
        data = normalize_catalog(kind, payload.get('data'))
        links = None
        category_data = None
        category_payload = payload.get('categoryCatalog')
        if 'categoryCatalog' in payload:
            if kind != 'accounting-subjects' or 'categoryLinks' in payload:
                raise ValueError('新增分类须与财务核算科目一起保存，不能同时提交分类关联补丁')
            if not isinstance(category_payload, dict) or type(category_payload.get('revision')) is not int or category_payload['revision'] < 0:
                raise ValueError('费用分类版本格式错误，请重新加载')
            category_data = normalize_catalog('expense-categories', category_payload.get('data'))
        if 'categoryLinks' in payload:
            if kind != 'accounting-subjects':
                raise ValueError('请在财务核算科目中保存反向关联')
            links = normalize_category_links(payload['categoryLinks'])
    except ValueError as exc:
        return _error(str(exc), status=400, code='INVALID_CATALOG')
    linked_catalog = None
    with transaction.atomic():
        # Same ordering as claim/application and reviewer edits, including first save.
        guard, _ = ExpenseConfiguration.objects.get_or_create(key='claim-write-lock', defaults={'data': {}})
        ExpenseConfiguration.objects.select_for_update().get(pk=guard.pk)
        state, before, revision = catalog_state(kind)
        if payload['revision'] != revision:
            return _error('配置已被其他管理员修改，请重新加载后核对。未保存的修改仍保留', status=409, code='CATALOG_REVISION_CONFLICT')
        if kind == 'expense-categories':
            previous = {row['id']: row for row in before['items']}
            _, subjects, _ = catalog_state('accounting-subjects')
            enabled_ids = {row['id'] for row in flatten_catalog(subjects) if row['enabled']}
            for row in data['items']:
                old = previous.get(row['id'], {}).get('accountingSubjectId', '')
                # Old clients omit the new field; keep its existing relationship.
                row.setdefault('accountingSubjectId', old)
                if row['accountingSubjectId'] and row['accountingSubjectId'] != old and row['accountingSubjectId'] not in enabled_ids:
                    return _error('关联科目已停用或删除，请重新加载并选择有效科目。修改内容已保留', status=400, code='INVALID_SUBJECT_LINK')
        if category_data is not None:
            category_state, category_before, category_revision = catalog_state('expense-categories')
            if category_payload['revision'] != category_revision:
                return _error('费用分类已被其他管理员修改，请重新加载后核对。未保存的修改仍保留', status=409, code='CATALOG_REVISION_CONFLICT')
            categories = category_data
            previous = {row['id']: row for row in category_before['items']}
            active_subjects = {row['id'] for row in flatten_catalog(data) if row['enabled']}
            active_categories = {row['id'] for row in flatten_catalog(categories) if row['enabled']}
            for row in categories['items']:
                old = previous.get(row['id'])
                subject_id = row.setdefault('accountingSubjectId', old.get('accountingSubjectId', '') if old else '')
                if old is None and (not subject_id or subject_id not in active_subjects or row['id'] not in active_categories):
                    return _error('新增费用分类必须关联已启用的二级科目', status=400, code='INVALID_CATEGORY_LINK')
                if old and subject_id and subject_id != old.get('accountingSubjectId', '') and (subject_id not in active_subjects or row['id'] not in active_categories):
                    return _error('费用分类或二级科目已停用或删除，请选择有效的分类和科目', status=400, code='INVALID_CATEGORY_LINK')
        if links is not None:
            category_state, category_before, category_revision = catalog_state('expense-categories')
            if payload['categoryLinks']['revision'] != category_revision:
                return _error('费用分类已被其他管理员修改，请重新加载后核对。未保存的修改仍保留', status=409, code='CATALOG_REVISION_CONFLICT')
            categories = deepcopy(category_before)
            by_id = {row['id']: row for row in categories['items']}
            active_categories = {row['id'] for row in flatten_catalog(categories) if row['enabled']}
            active_subjects = {row['id'] for row in flatten_catalog(data) if row['enabled']}
            for category_id, subject_id in links.items():
                category = by_id.get(category_id)
                if category is None:
                    return _error('费用分类已删除，请重新加载后选择', status=400, code='INVALID_CATEGORY_LINK')
                if subject_id and subject_id != category.get('accountingSubjectId', ''):
                    if category_id not in active_categories or subject_id not in active_subjects:
                        return _error('费用分类或核算科目已停用或删除，请选择有效的分类和科目', status=400, code='INVALID_CATEGORY_LINK')
                category['accountingSubjectId'] = subject_id
        try:
            if kind == 'expense-categories':
                validate_subject_categories(subjects, data)
            else:
                if links is None and category_data is None:
                    _, categories, _ = catalog_state('expense-categories')
                validate_subject_categories(data, categories)
        except ValueError as exc:
            return _error(str(exc), status=400, code='SUBJECT_CATEGORY_REQUIRED')
        revision = save_catalog(request, kind, state, before, data, revision)
        if links is not None or category_data is not None:
            category_revision = save_catalog(request, 'expense-categories', category_state, category_before, categories, category_revision)
            linked_catalog = {'data': categories, 'revision': category_revision}
    return JsonResponse({'ok': True, 'data': data, 'revision': revision, 'informationCatalogVersion': 1,
                         'expenseCategorySubjectVersion': 1, 'subjectCategoryEditVersion': 1, 'subjectCategoryCreateVersion': 1,
                         **({'categoryCatalog': linked_catalog} if linked_catalog is not None else {})})
