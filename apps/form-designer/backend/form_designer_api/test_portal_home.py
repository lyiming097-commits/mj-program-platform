from copy import deepcopy
from unittest.mock import patch

from django.test import TestCase

from .models import PermissionRule
from .test_platform_integration import PlatformIntegrationTests


class PortalHomeTests(TestCase):
    setUp = PlatformIntegrationTests.setUp
    get = PlatformIntegrationTests.get

    def grant(self):
        PermissionRule.objects.create(permission='user', scope_type='employee', target_id='member')

    def run_record(self, identifier, owner='other', tasks=None):
        return {'id': identifier, 'title': identifier, 'workflowName': '验证流程', 'workflowId': 'flow',
                'applicantUsername': owner, 'applicant': owner, 'status': 'pending',
                'createdAt': '2026-11-10T10:00:00Z', 'formSchema': {}, 'tasks': tasks or []}

    def task(self, kind='approval', status='pending', decisions=None):
        return {'id': 'task', 'nodeType': kind, 'nodeName': '审批节点', 'status': status,
                'assignees': ['member'], 'assigneeNames': ['成员'], 'decisions': decisions or []}

    def response(self, runs, workflows=None):
        with patch('form_designer_api.services.approval_record_schemas', return_value=runs), \
             patch('form_designer_api.portal_home.list_workflows', return_value=workflows or []), \
             patch('form_designer_api.portal_home.recycled_categories', return_value={'归档': {}}):
            return self.get('portal/home')

    def test_requires_normal_session_without_separate_app_permission(self):
        self.assertEqual(self.client.get('/api/form-designer/portal/home').status_code, 401)
        self.assertEqual(self.get('portal/home').status_code, 200)

    def test_four_personal_scopes_include_only_current_and_arrived_copy_tasks(self):
        self.grant()
        runs = [self.run_record('unrelated'), self.run_record('mine', 'member'),
                self.run_record('pending', tasks=[self.task()]),
                self.run_record('processed', tasks=[self.task(status='completed', decisions=[{'username': 'member', 'action': 'agree'}])]),
                self.run_record('copied', tasks=[self.task('cc', 'completed')]),
                self.run_record('future-copy', tasks=[self.task('cc', 'waiting')])]
        sections = self.response(runs).json()['sections']
        for scope, identifier in [('pending', 'pending'), ('mine', 'mine'), ('processed', 'processed'), ('copied', 'copied')]:
            self.assertEqual(sections[scope]['total'], 1)
            self.assertEqual([item['id'] for item in sections[scope]['items']], [identifier])

    def test_administrator_homepage_does_not_count_other_peoples_records(self):
        self.identity['canUseSystemAdmin'] = True
        result = self.response([self.run_record('other'), self.run_record('own', 'member')]).json()
        self.assertEqual(result['sections']['mine']['total'], 1)
        self.assertEqual(result['sections']['pending']['total'], 0)

    def test_proxy_actor_does_not_supply_homepage_identity(self):
        self.grant()
        self.identity.update(actorUserId='operator', isProxying=True)
        result = self.response([self.run_record('actor-record', 'operator'), self.run_record('target-record', 'member')]).json()
        self.assertEqual([item['id'] for item in result['sections']['mine']['items']], ['target-record'])

    def test_catalog_filters_drafts_disabled_deleted_archived_and_submit_permissions(self):
        self.identity['canUseSystemAdmin'] = True
        base = {'id': 'allowed', 'name': '草稿名称', 'publishedSnapshot': {
            'name': '已发布名称', 'category': '行政', 'formSchema': {'name': '申请表', 'fields': [{'id': 'private'}], 'permissions': {}}}}
        workflows = [base]
        for identifier, updates in [('draft', {'publishedSnapshot': None}), ('disabled', {'disabledAt': 'now'}), ('deleted', {'deletedAt': 'now'})]:
            workflows.append({**deepcopy(base), 'id': identifier, **updates})
        for identifier, permissions, category in [('restricted', {'accessMode': 'members', 'members': ['other']}, '行政'),
                                                  ('no-submit', {'canSubmit': False}, '行政'), ('archived', {}, '归档')]:
            item = deepcopy(base)
            item['id'] = identifier
            item['publishedSnapshot']['category'] = category
            item['publishedSnapshot']['formSchema']['permissions'] = permissions
            workflows.append(item)
        catalog = self.response([], workflows).json()['workflows']
        self.assertEqual(catalog, [{'id': 'allowed', 'name': '已发布名称', 'formName': '申请表', 'category': '行政'}])

    def test_record_preview_is_bounded_without_changing_totals(self):
        self.grant()
        result = self.response([self.run_record(str(i), 'member') for i in range(9)]).json()['sections']['mine']
        self.assertEqual(result['total'], 9)
        self.assertEqual(len(result['items']), 6)
