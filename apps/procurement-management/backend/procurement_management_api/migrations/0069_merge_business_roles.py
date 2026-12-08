"""Merge legacy grants without promoting any business role to app administrator.

Department sources remain dynamic. For cross-role exclusions, resolve the union
against one authoritative Auth snapshot before changing rows; API failure aborts
this atomic migration. The audit snapshot supports a guarded reverse migration.
"""
from django.db import migrations

LEGACY = {'manager', 'purchaser', 'handler', 'sales', 'production', 'finance'}
ACTION = 'two_level_permissions_conversion'
FIELDS = ('id', 'role', 'scope_type', 'target_id', 'target_name', 'sort_order',
          'created_by_user_id', 'updated_by_user_id', 'row_version')


def scopes(employee, departments):
    direct = {str(value) for value in employee.get('departmentIds', [])}
    direct.update(str(row.get('deptId') or row.get('id')) for row in employee.get('departments', []))
    parents = {str(row.get('deptId') or row.get('id')): str(row.get('parentDeptId') or '') for row in departments}
    ancestors = set(direct)
    for department in direct:
        seen = set()
        while department and department not in seen:
            seen.add(department)
            ancestors.add(department)
            department = parents.get(department, '')
    return direct, ancestors


def convert(rows, snapshot=None):
    unknown = {row['role'] for row in rows} - LEGACY
    if unknown:
        raise RuntimeError('Unknown procurement business roles: ' + ', '.join(sorted(unknown)))
    groups = {role: [row for row in rows if row['role'] == role] for role in {row['role'] for row in rows}}
    exclusions = {row['target_id'] for row in rows if row['scope_type'] == 'excludedEmployee'}
    denied = set(exclusions)
    if exclusions and len(groups) > 1:
        if snapshot is None:
            from procurement_management_api.org_client import get_auth_organization_snapshot
            snapshot = get_auth_organization_snapshot()
        departments, employees, _ = snapshot
        people = {str(row.get('userId') or row.get('id')): row for row in employees}
        for user in exclusions:
            employee = people.get(user)
            if employee is None:
                # Unknown/removed people retain their explicit exclusion.
                continue
            direct, ancestors = scopes(employee, departments)
            for rules in groups.values():
                if any(row['scope_type'] == 'excludedEmployee' and row['target_id'] == user for row in rules):
                    continue
                if any(row['scope_type'] == 'employee' and row['target_id'] == user
                       or row['scope_type'] == 'department' and row['target_id'] in direct
                       or row['scope_type'] == 'departmentSub' and row['target_id'] in ancestors for row in rules):
                    denied.discard(user)
                    break
    merged = {}
    for row in rows:
        if row['scope_type'] == 'excludedEmployee' and row['target_id'] not in denied:
            continue
        key = row['scope_type'], row['target_id']
        merged.setdefault(key, {**row, 'role': 'purchaser'})
    return list(merged.values())


def fingerprint(rows):
    return sorted((row['role'], row['scope_type'], row['target_id']) for row in rows)


def forwards(apps, schema_editor):
    Rule = apps.get_model('procurement_management_api', 'BusinessRoleRule')
    Audit = apps.get_model('procurement_management_api', 'BusinessAction')
    Revision = apps.get_model('procurement_management_api', 'AppConfigurationRevision')
    alias = schema_editor.connection.alias
    before = [{key: str(value) if key == 'id' else value for key, value in row.items()}
              for row in Rule.objects.using(alias).values(*FIELDS)]
    after = convert(before)
    Rule.objects.using(alias).all().delete()
    Rule.objects.using(alias).bulk_create([Rule(**row) for row in after])
    revision, _ = Revision.objects.using(alias).get_or_create(key='business-roles')
    revision.revision += 1
    revision.save(using=alias)
    Audit.objects.using(alias).create(object_type='business_roles', action=ACTION,
        effective_user_id='migration', actor_user_id='migration', created_by_user_id='migration',
        detail={'before': before, 'after': after, 'revision': str(revision.revision)})


def backwards(apps, schema_editor):
    Rule = apps.get_model('procurement_management_api', 'BusinessRoleRule')
    Audit = apps.get_model('procurement_management_api', 'BusinessAction')
    Revision = apps.get_model('procurement_management_api', 'AppConfigurationRevision')
    alias = schema_editor.connection.alias
    audit = Audit.objects.using(alias).filter(action=ACTION).order_by('-created_at').first()
    if audit is None:
        raise RuntimeError('Missing procurement permission conversion snapshot')
    current = list(Rule.objects.using(alias).values(*FIELDS))
    if fingerprint(current) != fingerprint(audit.detail['after']):
        raise RuntimeError('Permissions changed after conversion; restore the reviewed permission backup explicitly')
    Rule.objects.using(alias).all().delete()
    Rule.objects.using(alias).bulk_create([Rule(**row) for row in audit.detail['before']])
    revision = Revision.objects.using(alias).get(key='business-roles')
    revision.revision += 1
    revision.save(using=alias)
    audit.delete(using=alias)


class Migration(migrations.Migration):
    dependencies = [('procurement_management_api', '0068_two_level_permissions')]
    operations = [migrations.RunPython(forwards, backwards)]
