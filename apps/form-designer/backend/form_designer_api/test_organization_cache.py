from copy import deepcopy
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from . import organization as org
from .errors import HTTPException


class OrganizationCacheTests(SimpleTestCase):
    def setUp(self):
        self.revision = 10
        self.departments = [{'deptId': 1, 'name': '部门', 'managerUserIds': ['boss']}]
        self.employees = [{'userId': 'member', 'name': '成员', 'departments': [{'deptId': 1}]},
                          {'userId': 'boss', 'name': '主管', 'departments': [{'deptId': 1}]}]
        shared = patch.object(org, '_shared_snapshot', None)
        shared.start()
        self.addCleanup(shared.stop)
        transport = patch.object(org, 'post_internal', side_effect=self.fetch)
        self.transport = transport.start()
        self.addCleanup(transport.stop)

    def fetch(self, endpoint, payload):
        source = self.departments if endpoint == 'departments/search' else self.employees
        offset = payload['offset']
        return {'ok': True, 'orgRevision': self.revision, 'total': len(source),
                'items': deepcopy(source[offset:offset + payload['limit']])}

    def request(self, callback=None, **kwargs):
        token = org._snapshot.set({})
        try:
            return callback() if callback else org.organization_snapshot(**kwargs)
        finally:
            org._snapshot.reset(token)

    def paths(self):
        return [call.args[0] for call in self.transport.call_args_list]

    def test_each_request_checks_auth_revision_and_skips_unchanged_employee_pages(self):
        first = self.request()
        self.transport.reset_mock()
        self.assertEqual(self.request(), first)
        self.assertEqual(self.paths(), ['departments/search'])

    def test_disabled_member_and_changed_manager_take_effect_on_next_request(self):
        first = self.request(org.routing_users)
        self.assertEqual(first[0]['approvalManagerUserIds'], ['boss'])
        self.revision += 1
        self.employees.pop()
        self.transport.reset_mock()
        updated = self.request(org.routing_users)
        self.assertEqual(len(updated), 1)
        self.assertEqual(updated[0]['approvalManagerUserIds'], [])
        self.assertEqual(self.paths(), ['departments/search', 'users/search'])

    def test_auth_failure_does_not_serve_cached_directory(self):
        self.request()
        self.transport.side_effect = HTTPException(503, 'unavailable')
        with self.assertRaises(HTTPException) as error:
            self.request()
        self.assertEqual(error.exception.status_code, 503)

    def test_inconsistent_pagination_is_discarded_and_retried(self):
        original = self.fetch
        changed = False
        def changing(endpoint, payload):
            nonlocal changed
            if endpoint == 'users/search' and not changed:
                self.revision += 1
                changed = True
            return original(endpoint, payload)
        self.transport.side_effect = changing
        self.assertEqual(self.request()[2], 11)
        self.assertEqual(self.paths(), ['departments/search', 'users/search'] * 2)

    def test_persistent_revision_changes_fail_without_publishing_partial_cache(self):
        def changing(endpoint, payload):
            self.revision += 1
            return self.fetch(endpoint, payload)
        self.transport.side_effect = changing
        with self.assertRaises(HTTPException):
            self.request()
        self.assertIsNone(org._shared_snapshot)

    def test_empty_employee_page_does_not_replace_complete_cache(self):
        self.request()
        before = deepcopy(org._shared_snapshot)
        self.revision += 1
        self.transport.side_effect = lambda endpoint, payload: (
            {'ok': True, 'orgRevision': self.revision, 'total': 2, 'items': []}
            if endpoint == 'users/search' else self.fetch(endpoint, payload))
        with self.assertRaises(HTTPException):
            self.request()
        self.assertEqual(org._shared_snapshot, before)

    def test_refresh_bypasses_shared_cache_and_invalidates_request_user_mapping(self):
        def action():
            org.routing_users()
            self.employees[0]['name'] = '修改后的成员'
            org.organization_snapshot(refresh=True)
            return org.routing_users()
        result = self.request(action)
        self.assertEqual(result[0]['displayName'], '修改后的成员')
        self.assertEqual(self.paths(), ['departments/search', 'users/search'] * 2)

    def test_reuse_does_not_extend_maximum_cache_age(self):
        with patch.object(org, 'monotonic', return_value=0):
            self.request()
        with patch.object(org, 'monotonic', return_value=59):
            self.request()
        self.transport.reset_mock()
        with patch.object(org, 'monotonic', return_value=61):
            self.request()
        self.assertEqual(self.paths(), ['departments/search', 'users/search'])

    def test_caller_mutations_do_not_corrupt_shared_or_request_user_cache(self):
        result = self.request()
        result[1].clear()
        self.assertEqual(len(self.request()[1]), 2)
        def action():
            users = org.routing_users()
            users[0]['approvalManagerUserIds'].clear()
            return org.routing_users()
        self.assertEqual(self.request(action)[0]['approvalManagerUserIds'], ['boss'])

    def test_multiple_department_pages_validate_revision_before_reusing_employees(self):
        self.departments *= 101
        self.request()
        self.transport.reset_mock()
        self.request()
        self.assertEqual(self.paths(), ['departments/search', 'departments/search'])

    def test_service_scope_change_does_not_reuse_another_directory(self):
        self.request()
        self.transport.reset_mock()
        with patch.dict('os.environ', {'AUTH_ORG_INTERNAL_URL': 'http://other-auth/api/internal/org'}):
            self.request()
        self.assertEqual(self.paths(), ['departments/search', 'users/search'])


class CachedDirectoryPermissionTests(TestCase):
    setUp = OrganizationCacheTests.setUp
    fetch = OrganizationCacheTests.fetch
    paths = OrganizationCacheTests.paths

    def test_department_permission_revoked_on_new_revision_and_proxy_uses_target(self):
        from . import platform
        from .models import PermissionRule
        PermissionRule.objects.create(permission='admin', scope_type='department', target_id='1')
        identity = {'userId': 'member', 'actorUserId': 'boss', 'canUseSystemAdmin': False}
        with patch(f'{platform.PlatformAuthTokenMiddleware.__module__}.introspect_auth_token', return_value=identity):
            headers = {'HTTP_AUTHORIZATION': 'Bearer isolated-test'}
            self.assertTrue(self.client.get('/api/form-designer/auth/me', **headers).json()['canManagePermissions'])
            self.transport.reset_mock()
            self.assertEqual(self.client.get('/api/form-designer/permissions/directory', **headers).status_code, 200)
            self.assertEqual(self.paths(), ['departments/search'])
            self.revision += 1
            self.employees[0]['departments'] = []
            self.assertFalse(self.client.get('/api/form-designer/auth/me', **headers).json()['canManagePermissions'])
            self.assertEqual(self.client.get('/api/form-designer/permissions/directory', **headers).status_code, 403)
