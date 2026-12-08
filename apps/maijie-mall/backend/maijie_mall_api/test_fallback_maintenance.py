import json
from decimal import Decimal
from unittest.mock import patch
from unittest import skipUnless
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import close_old_connections, connection, connections
from django.test import RequestFactory, TestCase, TransactionTestCase
from django.utils import timezone

from .api_utils import _protect_admin_prices, current_user, ok, permission_codes
from .models import AuditLog, FallbackMaterialPrice, FallbackPriceBatch, Permission, Role, RoleAssignmentConfig, RoleAssignmentRule
from .price_lookup import lookup_prices
from .test_price_lookup import archive_response
from .views_fallback_prices import fallback_materials


class FallbackMaintenanceTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.batch = FallbackPriceBatch.objects.create(source_file='测试.xlsx', source_sha256='b' * 64,
            sheet_name='备用库物料', source_row_count=2, is_active=True)
        self.row = FallbackMaterialPrice.objects.create(batch=self.batch, kingdee_code='001.02', name='隔离测试物料',
            model='M01', prices={'a1_price': None, 'a0_price': '0', 'tax_cost': '12.3456789012345'},
            conflicts={'a1_price': [{'row': 2, 'value': '10'}, {'row': 3, 'value': '11'}]}, source_rows=[2, 3])
        for code in ['fallback_price_viewer', 'fallback_price_maintainer', 'salesperson']:
            user = current_user(self.request('get', user_id=code))
            user.roles.set([Role.objects.get(code=code)])

    def request(self, verb, data=None, user_id='fallback_price_maintainer', admin=False):
        request = getattr(self.factory, verb)('/fallback-materials', data=(data or {}) if verb == 'get' else json.dumps(data or {}),
                                            **({} if verb == 'get' else {'content_type': 'application/json'}))
        request.auth_user_id = user_id
        request.auth_user_name = user_id
        request.auth_can_use_system_admin = admin
        return request

    def call(self, verb='get', data=None, pk=None, **identity):
        response = fallback_materials(self.request(verb, data, **identity), material_id=pk)
        return response.status_code, json.loads(response.content)

    def test_anonymous_and_ungranted_cannot_read_or_write(self):
        for identity, status in [({'user_id': ''}, 401), ({'user_id': 'salesperson'}, 403)]:
            for verb, pk in [('get', None), ('get', self.row.pk), ('post', None), ('patch', self.row.pk), ('delete', self.row.pk)]:
                with self.subTest(identity=identity, verb=verb):
                    self.assertEqual(self.call(verb, pk=pk, **identity)[0], status)

    def test_viewer_private_price_and_conflict_redaction_and_write_denial(self):
        self.row.conflicts['a0_price'] = [{'row': 2, 'value': '999'}]
        self.row.save()
        for pk in [None, self.row.pk]:
            status, result = self.call(pk=pk, user_id='fallback_price_viewer')
            self.assertEqual(status, 200)
            self.assertNotIn('a0_price', json.dumps(result))
            self.assertNotIn('tax_cost', json.dumps(result))
        for verb, pk in [('post', None), ('patch', self.row.pk), ('delete', self.row.pk)]:
            self.assertEqual(self.call(verb, pk=pk, user_id='fallback_price_viewer')[0], 403)

    def test_maintainer_scope_does_not_open_other_prices_or_authorization(self):
        data = self.call(pk=self.row.pk)[1]['data']
        self.assertEqual(data['prices']['a0_price'], '0')
        request = self.request('get')
        user = current_user(request)
        self.assertNotIn('system.menu', permission_codes(user))
        self.assertNotIn('*', permission_codes(user))
        ordinary_response = _protect_admin_prices(request, ok({'a0_price': '123', 'tax_cost': '321'}))
        self.assertEqual(json.loads(ordinary_response.content)['data'], {})

    def test_search_pagination_conflicts_and_missing(self):
        FallbackMaterialPrice.objects.create(batch=self.batch, kingdee_code='OTHER', name='另一个物料', prices={'a1_price': '0'})
        self.assertEqual(self.call(data={'q': 'M01'})[1]['data']['total'], 1)
        self.assertEqual(self.call(data={'state': 'conflict'})[1]['data']['total'], 1)
        self.assertEqual(self.call(data={'state': 'missing_a1'})[1]['data']['total'], 1)
        self.assertEqual(len(self.call(data={'page': 2, 'page_size': 1})[1]['data']['items']), 1)

    @patch('maijie_mall_api.price_lookup._request_json')
    def test_create_update_conflict_resolution_delete_and_lookup(self, upstream):
        upstream.side_effect = lambda _path, data: archive_response(data['kingdeeCodes'])
        payload = {'batch_id': self.batch.pk, 'kingdee_code': '000.NEW', 'name': '新物料',
                   'prices': {'a1_price': '0', 'a0_price': '12.3456789012345', 'tax_cost': None}}
        status, result = self.call('post', payload)
        self.assertEqual(status, 201)
        new = result['data']
        self.assertEqual(new['kingdee_code'], '000.NEW')
        self.assertEqual(new['prices']['a0_price'], '12.3456789012345')
        result = lookup_prices(['000.NEW'])['000.NEW']
        self.assertEqual(result['prices']['a1_price'], Decimal('0'))
        self.assertEqual(result['prices']['a0_price'], Decimal('12.35'))
        self.assertEqual(result['source']['material_revision'], 1)
        status, updated = self.call('patch', {'batch_id': self.batch.pk, 'revision': 0, 'name': '只改名称'}, self.row.pk)
        self.assertEqual(status, 200)
        self.assertIn('a1_price', updated['data']['conflicts'])
        status, updated = self.call('patch', {'batch_id': self.batch.pk, 'revision': 1, 'prices': {'a1_price': '10.12345'}}, self.row.pk)
        self.assertEqual(status, 200)
        self.assertEqual(updated['data']['conflicts'], {})
        self.assertEqual(lookup_prices(['001.02'])['001.02']['prices']['a1_price'], Decimal('10.12'))
        status, _ = self.call('delete', {'batch_id': self.batch.pk, 'revision': 2}, self.row.pk)
        self.assertEqual(status, 200)
        self.assertEqual(lookup_prices(['001.02'])['001.02']['status'], 'unmatched')
        self.assertEqual(self.call(pk=self.row.pk)[0], 404)
        self.assertTrue(FallbackMaterialPrice.objects.get(pk=self.row.pk).is_deleted)
        self.assertEqual(AuditLog.objects.filter(object_type='fallback_material').count(), 4)
        self.assertEqual(self.call('post', {**payload, 'kingdee_code': '001.02'})[0], 201)

    def test_invalid_prices_codes_and_unknown_fields_never_write(self):
        base = {'batch_id': self.batch.pk, 'kingdee_code': 'NEW', 'name': '物料'}
        for value in ['NaN', 'Infinity', '-1', True, {}, '1e99999', '1e-99999', '10000000000']:
            self.assertEqual(self.call('post', {**base, 'prices': {'a1_price': value}})[0], 422)
        for extra in [{'kingdee_code': 123}, {'name': ''}, {'is_deleted': True}, {'batch_id': None}, {'prices': {'bom_price': '1'}}]:
            self.assertEqual(self.call('post', {**base, **extra})[0], 422)
        self.assertEqual(self.batch.materials.count(), 1)
        self.assertFalse(AuditLog.objects.filter(object_type='fallback_material').exists())

    def test_stale_versions_duplicate_and_batch_switch(self):
        payload = {'batch_id': self.batch.pk, 'revision': 0, 'name': '更新'}
        self.assertEqual(self.call('patch', payload, self.row.pk)[0], 200)
        self.assertEqual(self.call('patch', payload, self.row.pk)[0], 409)
        self.assertEqual(self.call('delete', payload, self.row.pk)[0], 409)
        self.assertEqual(self.call('post', {'batch_id': self.batch.pk, 'kingdee_code': self.row.kingdee_code, 'name': '重复'})[0], 409)
        self.batch.is_active = False; self.batch.save()
        self.assertEqual(self.call('patch', {**payload, 'revision': 1}, self.row.pk)[0], 409)
        self.assertEqual(self.call()[1]['data']['total'], 0)
        self.assertEqual(self.call(pk=self.row.pk)[0], 404)

    @patch('maijie_mall_api.views_fallback_prices.audit', side_effect=RuntimeError('audit unavailable'))
    def test_audit_failure_rolls_back_mutation(self, _audit):
        self.assertEqual(self.call('delete', {'batch_id': self.batch.pk, 'revision': 0}, self.row.pk)[0], 500)
        self.row.refresh_from_db()
        self.assertFalse(self.row.is_deleted)
        self.assertEqual(self.row.revision, 0)

    def test_organization_assignment_exclusion_and_proxy_target(self):
        user = current_user(self.request('get', user_id='assigned'))
        user.department_ids = ['child']; user.department_ancestor_ids = ['parent', 'child']
        user.org_synced_at = timezone.now(); user.save()
        RoleAssignmentConfig.objects.update_or_create(key='default', defaults={'configured': True})
        role = Role.objects.get(code='fallback_price_maintainer')
        rule = RoleAssignmentRule.objects.create(role=role, scope_type='department', target_id='parent')
        self.assertEqual(self.call(user_id='assigned')[0], 403)
        rule.scope_type = 'departmentSub'; rule.save()
        self.assertEqual(self.call(user_id='assigned')[0], 200)
        RoleAssignmentRule.objects.create(role=role, scope_type='employee', target_id='assigned')
        excluded = RoleAssignmentRule.objects.create(role=role, scope_type='excludedEmployee', target_id='assigned')
        self.assertEqual(self.call(user_id='assigned')[0], 403)
        excluded.delete()
        self.assertEqual(self.call(user_id='assigned')[0], 200)
        request = self.request('get', user_id='ordinary-proxy')
        request.auth_is_proxy = True; request.auth_actor_user_id = 'assigned'
        self.assertEqual(fallback_materials(request).status_code, 403)
        request.auth_can_use_system_admin = True
        self.assertEqual(fallback_materials(request).status_code, 200)


@skipUnless(connection.vendor == 'postgresql', 'Real row locks require PostgreSQL')
class FallbackMaintenanceConcurrencyTests(TransactionTestCase):
    request = FallbackMaintenanceTests.request
    call = FallbackMaintenanceTests.call

    def test_simultaneous_edits_and_duplicate_creates(self):
        self.factory = RequestFactory()
        permission = Permission.objects.get(code='fallback_price.manage')
        role = Role.objects.get(code='fallback_price_maintainer')
        role.permissions.add(permission)
        for name in ['writer-a', 'writer-b']:
            user = current_user(self.request('get', user_id=name)); user.roles.set([role])
        batch = FallbackPriceBatch.objects.create(source_file='并发测试.xlsx', source_sha256='c' * 64,
            sheet_name='备用库物料', source_row_count=1, is_active=True)
        row = FallbackMaterialPrice.objects.create(batch=batch, kingdee_code='CONCURRENT', name='并发物料')

        def race(verb, payload, pk):
            barrier = Barrier(2)
            def worker(name):
                close_old_connections()
                try:
                    barrier.wait(timeout=10)
                    return self.call(verb, payload, pk, user_id=name)[0]
                finally:
                    connections['default'].close()
            with ThreadPoolExecutor(max_workers=2) as pool:
                return sorted(pool.map(worker, ['writer-a', 'writer-b']))

        self.assertEqual(race('patch', {'batch_id': batch.pk, 'revision': 0, 'name': '并发更新'}, row.pk), [200, 409])
        self.assertEqual(race('post', {'batch_id': batch.pk, 'kingdee_code': 'NEW', 'name': '并发新增'}, None), [201, 409])
        row.refresh_from_db(); self.assertEqual(row.revision, 1)
        self.assertEqual(batch.materials.filter(kingdee_code='NEW').count(), 1)
