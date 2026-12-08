#!/usr/bin/env python3
"""Apply a reviewed owner manifest through the existing, versioned settings service."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess


REMOTE = '''
import json
from copy import deepcopy
from django.db import transaction
from procurement_management_api.access.queries import AccessContext, roles_for
from procurement_management_api.audit.services import log
from procurement_management_api.catalogs.models import ProductSeries
from procurement_management_api.models import AppConfigurationRevision
from procurement_management_api.org_client import get_auth_organization_snapshot
from procurement_management_api.permissions import _employee_directory
from procurement_management_api.settings.assignment_categories import assignment_categories
from procurement_management_api.settings.resolver import purchaser_for
from procurement_management_api.settings.services import _lock_global, save_global
from procurement_management_api.settings.validation import normalize_global
from procurement_management_api.shared.errors import require

request = json.loads(REQUEST_JSON)
plan = request['plan']
departments, employees, revision = get_auth_organization_snapshot()
directory = _employee_directory(employees)
actor_id = request['actorUserId']
actor = directory.get(actor_id)
require(actor and (actor.get('rawName') or actor.get('name')) == request['actorName'], '维护操作人身份不一致')
roles = roles_for(actor_id, departments, employees)
require('admin' in roles, '维护操作人须为现有采购应用管理员')
ctx = AccessContext(actor_id, actor_id, False, False, roles, departments, employees, revision)
targets = plan['targets']
target_ids = {t['seriesId'] for t in targets}
require(targets and len(target_ids) == len(targets), '导入目标为空或重复')
require(not target_ids.intersection(c['seriesId'] for c in plan['conflicts']), '不能导入多人冲突分类')

with transaction.atomic():
    row = _lock_global()
    require(row is not None, '缺少现有全局设置')
    # Serialize with ordinary permission writes, without changing any grant.
    list(AppConfigurationRevision.objects.select_for_update().filter(key__in=['permissions', 'business-roles']).order_by('key'))
    list(ProductSeries.objects.select_for_update().filter(pk__in=target_ids).order_by('pk'))
    categories = {c['seriesId']: c for c in assignment_categories()}
    before = deepcopy(row.data)
    original_version = row.row_version
    original_rules = before.get('productRules', {}).get('seriesPurchasers', [])
    old_by_id = {r['seriesId']: r for r in original_rules}
    all_applied = all(old_by_id.get(t['seriesId'], {}).get('userId') == t['userId'] for t in targets)
    if not all_applied:
        require(str(original_version) == str(plan['settingsVersion']), '采购设置版本已变化，须重新核对导入清单')
    for target in targets:
        category = categories.get(target['seriesId'])
        require(category is not None and category['sourceCategoryId'] == target['sourceCategoryId']
                and category['categoryPath'] == target['categoryPath'], '来源三级分类已变化，须重新核对')
        person = ctx.employee(target['userId'], business=True)
        require((person.get('rawName') or person.get('name')) == target['owner'], '负责人 ID 和姓名不一致')
        require(bool(ctx.employee_roles(target['userId']).intersection({'admin', 'supervisor', 'purchaser'})), '负责人缺少采购岗位')
        if not all_applied:
            require(old_by_id.get(target['seriesId'], {}).get('userId') == target.get('currentUserId'), '分类负责人已变化，须重新核对')
    new_by_id = deepcopy(old_by_id)
    for target in targets:
        new_by_id[target['seriesId']] = {'seriesId': target['seriesId'], 'userId': target['userId']}
    payload = deepcopy(before)
    payload.setdefault('productRules', {})['seriesPurchasers'] = list(new_by_id.values())
    normalized = normalize_global(payload, ctx=ctx, previous=before)
    require({k:v for k,v in normalized.items() if k != 'productRules'} ==
            {k:v for k,v in before.items() if k != 'productRules'}, '规范化会改变无关设置，停止导入')
    require(len(normalized['productRules']['seriesPurchasers']) == len(new_by_id), '规范化改变了规则集合')
    result = {'status': 'already-applied' if all_applied else 'validated',
              'beforeVersion': original_version, 'afterVersion': original_version,
              'targetCategories': len(targets), 'conflictingCategoriesSkipped': len(plan['conflicts']),
              'preservedRuleCount': sum(k not in target_ids for k in old_by_id),
              'sourceSha256': plan['sourceSha256'], 'orgRevision': revision,
              'actorUserId': actor_id, 'actorName': request['actorName'], 'permissionsChanged': False}
    if request['apply'] and not all_applied:
        save_global(ctx, {'expectedVersion': original_version, 'data': payload})
        row.refresh_from_db()
        actual = {r['seriesId']: r for r in row.data['productRules']['seriesPurchasers']}
        require(actual == new_by_id, '回读分工与导入清单不一致')
        require(all(purchaser_for(None, t['seriesId']) == t['userId'] for t in targets), '业务读取分工不一致')
        entry = log(ctx, row, 'import_assignment_owners', {
            'executionOrigin': 'authorized-maintenance-cli',
            'sourceFile': plan['sourceFile'], 'sourceSha256': plan['sourceSha256'],
            'sheet': 'Sheet2', 'ownerColumn': 'F', 'manifestSha256': request['manifestSha256'],
            'beforeVersion': original_version, 'afterVersion': row.row_version,
            'targets': targets, 'skippedConflicts': plan['conflicts'],
        })
        result.update(status='applied', afterVersion=row.row_version, auditId=str(entry.pk))
    result['rules'] = list(new_by_id.values())
    print(json.dumps(result, ensure_ascii=False, indent=2))
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--actor-user-id', required=True)
    parser.add_argument('--actor-name', required=True)
    parser.add_argument('--container', default='mj_procurement_management_backend')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    raw = args.plan.read_bytes()
    plan = json.loads(raw)
    if hashlib.sha256(Path(plan['sourceFile']).read_bytes()).hexdigest() != plan['sourceSha256']:
        raise SystemExit('原始 Excel 已变化，须重新生成清单')
    request = {'plan': plan, 'actorUserId': args.actor_user_id, 'actorName': args.actor_name,
               'apply': args.apply, 'manifestSha256': hashlib.sha256(raw).hexdigest()}
    source = REMOTE.replace('REQUEST_JSON', repr(json.dumps(request, ensure_ascii=False)))
    completed = subprocess.run(
        ['docker', 'exec', '-i', '-w', '/app', args.container, 'python', 'manage.py', 'shell', '--no-imports'],
        input=source, text=True, capture_output=True, timeout=120,
    )
    if completed.returncode:
        raise SystemExit(completed.stderr or completed.stdout)
    print(completed.stdout, end='')


if __name__ == '__main__':
    main()
