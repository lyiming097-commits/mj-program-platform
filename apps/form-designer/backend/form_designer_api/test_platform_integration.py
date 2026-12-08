"""Exercise the real shared authentication and write-origin middleware."""
from unittest.mock import patch

from django.test import TestCase, override_settings

from . import platform
from .models import PermissionRule


@override_settings(CSRF_TRUSTED_ORIGINS=['https://oa.hzmaijie.com:4433'])
class PlatformIntegrationTests(TestCase):
    def setUp(self):
        self.identity = {
            'userId': 'member', 'name': '成员', 'actorUserId': 'member',
            'actorName': '成员', 'canUseSystemAdmin': False, 'isProxying': False,
        }
        auth = patch(f'{platform.PlatformAuthTokenMiddleware.__module__}.introspect_auth_token',
                     side_effect=lambda *a, **k: self.identity)
        self.introspect = auth.start()
        self.addCleanup(auth.stop)
        snapshot = ([], [{'userId': 'member', 'name': '成员', 'departments': []}], 42)
        for module in ('organization', 'permissions', 'views'):
            mock = patch(f'form_designer_api.{module}.organization_snapshot', return_value=snapshot)
            mock.start()
            self.addCleanup(mock.stop)

    def get(self, path):
        return self.client.get('/api/form-designer/' + path, HTTP_AUTHORIZATION='Bearer isolated-test')

    def test_anonymous_api_is_denied_before_business_code(self):
        response = self.client.get('/api/form-designer/auth/me')
        self.assertEqual(response.status_code, 401)
        self.introspect.assert_not_called()

    def test_authenticated_member_has_basic_access_without_app_grant(self):
        response = self.get('auth/me')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['username'], 'member')
        self.assertFalse(response.json()['canManagePermissions'])
        self.assertFalse(response.json()['canDesign'])
        self.assertFalse(response.json()['canDesignGlobally'])
        self.assertEqual(response.json()['role'], 'employee')
        self.assertEqual(self.get('permissions').status_code, 403)

    def test_proxy_uses_target_grants_and_records_actor(self):
        self.identity.update(actorUserId='operator', actorName='操作者', isProxying=True)
        PermissionRule.objects.create(permission='admin', scope_type='employee', target_id='operator')
        basic = self.get('auth/me')
        self.assertEqual(basic.status_code, 200)
        self.assertFalse(basic.json()['canManagePermissions'])
        self.assertFalse(basic.json()['canDesign'])
        PermissionRule.objects.create(permission='admin', scope_type='employee', target_id='member')
        response = self.get('auth/me')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['canManagePermissions'])
        self.assertEqual(response.json()['actorUserId'], 'operator')

    def test_user_directory_preserves_department_ids_and_authoritative_search_metadata(self):
        PermissionRule.objects.create(permission='user', scope_type='employee', target_id='member')
        departments = [{'deptId': 12, 'name': '研发', 'pinyin': 'yanfa', 'pinyinInitials': 'yf',
                        'departmentPathText': '公司 / 研发', 'managerUserIds': ['boss']}]
        employees = [{'userId': 'member', 'name': '成员', 'pinyin': 'chengyuan', 'pinyinInitials': 'cy',
                      'departments': [{'deptId': 12}], 'mobile': 'private-value'}]
        with patch('form_designer_api.organization.organization_snapshot', return_value=(departments, employees, 42)):
            response = self.get('users/directory')
        self.assertEqual(response.status_code, 200)
        person = response.json()[0]
        self.assertEqual(person['pinyin'], 'chengyuan')
        self.assertEqual(person['pinyinInitials'], 'cy')
        self.assertEqual(person['departmentIds'], ['12'])
        self.assertEqual(person['departments'][0]['deptId'], '12')
        self.assertEqual(person['departments'][0]['pinyin'], 'yanfa')
        self.assertEqual(person['managerUserIds'], ['boss'])
        self.assertNotIn('mobile', person)

    def test_auth_system_capability_is_honored_for_effective_proxy_user(self):
        self.identity.update(actorUserId='operator', isProxying=True, canUseSystemAdmin=True)
        self.assertEqual(self.get('permissions').status_code, 200)

    def test_cookie_write_rejects_foreign_origin_and_accepts_preview_origin(self):
        self.identity['canUseSystemAdmin'] = True
        self.client.cookies['mj_auth_token'] = 'isolated-test'
        payload = {'items': [], 'revision': '1', 'orgRevision': 42}
        foreign = self.client.post('/api/form-designer/permissions', data=payload,
                                   content_type='application/json', HTTP_ORIGIN='https://untrusted.invalid')
        self.assertEqual(foreign.status_code, 403)
        self.introspect.assert_not_called()
        accepted = self.client.post('/api/form-designer/permissions', data=payload,
                                    content_type='application/json', HTTP_ORIGIN='https://oa.hzmaijie.com:4433')
        self.assertEqual(accepted.status_code, 200)
        self.assertEqual(accepted.json()['revision'], '2')
        stale = self.client.post('/api/form-designer/permissions', data=payload,
                                 content_type='application/json', HTTP_ORIGIN='https://oa.hzmaijie.com:4433')
        self.assertEqual(stale.status_code, 409)
