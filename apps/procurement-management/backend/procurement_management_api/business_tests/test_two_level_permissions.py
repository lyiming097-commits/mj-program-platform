from importlib import import_module
from types import SimpleNamespace
from unittest.mock import patch
from django.apps import apps
from django.db import connection
from ..access.models import BusinessRoleRule
from ..models import AppPermissionRule
from ..purchases.models import PurchaseReview
from .base import ProcurementTests, organization

migration = import_module('procurement_management_api.migrations.0069_merge_business_roles')


class TwoLevelPermissionsTests(ProcurementTests):
    def test_effective_levels_and_admin_precedence(self):
        for user, roles, settings in [('manager', ['admin'], True), ('buyer', ['purchaser'], False), ('supervisor', ['supervisor'], False), ('outsider', [], False)]:
            with self.subTest(user=user):
                value = self.api('get', 'access/me', user=user)
                self.assertEqual(value['roles'], roles)
                self.assertEqual(value['permissionsVersion'], 3)
                self.assertEqual(value['capabilities']['canUseBusiness'], bool(roles))
                self.assertEqual(value['capabilities']['canManageSettings'], settings)
        BusinessRoleRule.objects.create(role='purchaser', scope_type='employee', target_id='manager', target_name='manager')
        self.assertEqual(self.api('get', 'access/me')['roles'], ['admin'])

    def test_full_settings_denied_but_runtime_context_available(self):
        for path in ['settings/global', f'settings/business?ledgerId={self.ledger.pk}',
                     'access/rules', 'access/directory', 'permissions',
                     'catalogs/ledgers/manage', 'catalogs/company-subjects']:
            with self.subTest(path=path):
                self.api('get', path, user='buyer', status=403)
        runtime = self.api('get', 'settings/global?projection=context', user='buyer')
        self.assertFalse(runtime['canEdit'])
        self.assertNotIn('directories', runtime)
        self.api('put', 'settings/global?projection=context', {}, user='buyer', status=403)
        self.api('get', 'settings/global?projection=context', user='outsider', status=403)

    def test_non_designated_purchaser_cannot_receive(self):
        task = self.approved_task()
        result = self.api('post', f"tasks/{task['id']}/receive", {
            'expectedVersion': task['version'], 'sourceSignature': task['sourceSignature'],
            'productIds': [row['id'] for row in task['products']],
        }, user='buyer2', status=403)
        self.assertEqual(result['code'], 'RECEIPT_NOT_ASSIGNED')
        self.assertIsNone(self.task(task['id'])['receivedAt'])

    def test_default_receipt_includes_only_own_pending_designations(self):
        from .receipt_fixtures import approved_multi
        task = approved_multi(self)
        result = self.api('post', f"tasks/{task['id']}/receive", {
            'expectedVersion': task['version'], 'sourceSignature': task['sourceSignature'],
        }, user='buyer')['item']
        self.assertEqual(result['receiptSummary']['pending'], 1)
        self.assertEqual(result['status'], 'partially_received')
        self.assertEqual({row['receivedByUserId'] for row in result['assignments']}, {'buyer', ''})
        self.assertEqual({row['purchaserUserId'] for row in result['assignments']}, {'buyer', 'buyer2'})

    def test_non_designated_approval_and_order_preserve_designations(self):
        order = self.purchase()
        generated = self.api('post', f"purchases/{order['id']}/generate-contract", {'expectedVersion': order['version']}, user='buyer2')['item']
        submitted = self.api('post', f"purchases/{order['id']}/submit", {
            'expectedVersion': generated['version'], 'contractId': generated['generatedContractId'],
        }, user='buyer2')['item']
        approved = self.api('post', f"purchases/{order['id']}/review", {
            'expectedVersion': submitted['version'], 'contractId': submitted['generatedContractId'],
            'decision': 'approve', 'note': '非指定人员按采购权限审批',
        }, user='supervisor')['item']
        review = PurchaseReview.objects.get(order_id=order['id'])
        self.assertEqual(review.approver_user_id, 'manager')
        self.assertEqual(review.reviewed_by_user_id, 'supervisor')
        self.assertEqual(approved['reviews'][0]['reviewedByUserId'], 'supervisor')
        ordered = self.api('post', f"purchases/{order['id']}/order", {
            'expectedVersion': approved['version'], 'contractId': approved['generatedContractId'],
        }, user='buyer2')['item']
        self.assertEqual(ordered['status'], 'ordered')
        self.assertEqual(ordered['buyerUserId'], 'buyer')
        self.assertEqual(ordered['updatedByUserId'], 'buyer2')

    def test_proxy_never_inherits_actor_and_whitelist_uses_effective_capability(self):
        self.api('get', 'settings/global', user='buyer', actor='manager', status=403)
        denied = self.api('get', 'access/me', user='outsider', actor='manager')
        self.assertEqual(denied['roles'], [])
        target_admin = self.api('get', 'access/me', user='manager', actor='buyer')
        self.assertEqual(target_admin['roles'], ['admin'])
        self.assertEqual(self.api('get', 'access/me', user='outsider', actor='buyer', system_admin=True)['roles'], ['admin'])

    def test_revocation_effective_next_request_and_legacy_roles_rejected(self):
        self.assertEqual(self.api('get', 'access/me', user='buyer')['roles'], ['purchaser'])
        BusinessRoleRule.objects.filter(target_id='buyer').delete()
        self.assertEqual(self.api('get', 'access/me', user='buyer')['roles'], [])
        self.api('post', 'purchases', self.purchase_payload(), user='buyer', status=403)
        for role in ['manager', 'handler', 'sales', 'finance', 'production', 'admin']:
            self.api('put', 'access/rules', {'revision': 1, 'orgRevision': 10, 'items': [
                {'role': role, 'scopeType': 'employee', 'targetId': 'buyer', 'targetName': 'buyer', 'sortOrder': 0},
            ]}, status=400)

    def test_admin_exclusion_does_not_remove_independent_purchaser_grant(self):
        AppPermissionRule.objects.create(permission='admin', scope_type='departmentSub', target_id='1')
        AppPermissionRule.objects.create(permission='admin', scope_type='excludedEmployee', target_id='buyer')
        self.assertEqual(self.api('get', 'access/me', user='buyer')['roles'], ['purchaser'])
        BusinessRoleRule.objects.create(role='purchaser', scope_type='excludedEmployee', target_id='buyer', target_name='buyer')
        self.assertEqual(self.api('get', 'access/me', user='buyer')['roles'], [])

    def test_conversion_union_exclusions_dedup_and_guarded_reverse(self):
        BusinessRoleRule.objects.all().delete()
        rows = [
            ('manager', 'departmentSub', '1'), ('manager', 'excludedEmployee', 'buyer'),
            ('sales', 'employee', 'buyer'), ('sales', 'excludedEmployee', 'buyer2'),
            ('finance', 'employee', 'buyer2'), ('finance', 'excludedEmployee', 'buyer2'),
            ('purchaser', 'employee', 'sales'), ('handler', 'employee', 'sales'),
        ]
        for role, scope, target in rows:
            BusinessRoleRule.objects.create(role=role, scope_type=scope, target_id=target, target_name=target)
        before = list(BusinessRoleRule.objects.values('id', 'role', 'scope_type', 'target_id'))
        admins = list(AppPermissionRule.objects.values())
        with patch('procurement_management_api.org_client.get_auth_organization_snapshot', return_value=organization()):
            migration.forwards(apps, SimpleNamespace(connection=connection))
        self.assertEqual(set(BusinessRoleRule.objects.values_list('role', flat=True)), {'purchaser'})
        self.assertFalse(BusinessRoleRule.objects.filter(scope_type='excludedEmployee', target_id='buyer').exists())
        # buyer2 still has the old manager department grant, despite exclusions in other roles.
        self.assertFalse(BusinessRoleRule.objects.filter(scope_type='excludedEmployee', target_id='buyer2').exists())
        self.assertEqual(BusinessRoleRule.objects.filter(scope_type='employee', target_id='sales').count(), 1)
        self.assertEqual(list(AppPermissionRule.objects.values()), admins)
        migration.backwards(apps, SimpleNamespace(connection=connection))
        self.assertEqual(list(BusinessRoleRule.objects.values('id', 'role', 'scope_type', 'target_id')), before)
        with patch('procurement_management_api.org_client.get_auth_organization_snapshot', return_value=organization()):
            migration.forwards(apps, SimpleNamespace(connection=connection))
        BusinessRoleRule.objects.create(role='purchaser', scope_type='employee', target_id='outsider', target_name='outsider')
        with self.assertRaisesRegex(RuntimeError, 'changed after conversion'):
            migration.backwards(apps, SimpleNamespace(connection=connection))

    def test_conversion_all_roles_excluding_user_remains_excluded_and_auth_failure_no_mutation(self):
        rows = [{'role': role, 'scope_type': scope, 'target_id': target} for role, scope, target in [
            ('manager', 'departmentSub', '1'), ('manager', 'excludedEmployee', 'buyer'),
            ('finance', 'employee', 'buyer'), ('finance', 'excludedEmployee', 'buyer'),
        ]]
        converted = migration.convert(rows, organization())
        self.assertTrue(any(row['scope_type'] == 'excludedEmployee' and row['target_id'] == 'buyer' for row in converted))
        BusinessRoleRule.objects.all().delete()
        for row in rows:
            BusinessRoleRule.objects.create(**row, target_name=row['target_id'])
        before = list(BusinessRoleRule.objects.values())
        with patch('procurement_management_api.org_client.get_auth_organization_snapshot', side_effect=RuntimeError('Auth unavailable')):
            with self.assertRaisesRegex(RuntimeError, 'Auth unavailable'):
                migration.forwards(apps, SimpleNamespace(connection=connection))
        self.assertEqual(list(BusinessRoleRule.objects.values()), before)
