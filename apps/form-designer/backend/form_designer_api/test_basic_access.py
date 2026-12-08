"""Authenticated participation with administrator-only workflow management."""
import json
from unittest.mock import patch

from django.test import TestCase, override_settings

from . import test_platform_integration as integration
from .models import AuditEvent, CategorySupervisorState, Form, PermissionRule, Submission, Workflow, WorkflowRun


@override_settings(CSRF_TRUSTED_ORIGINS=['https://oa.hzmaijie.com:4433'])
class BasicAccessTests(TestCase):
    get = integration.PlatformIntegrationTests.get

    def setUp(self):
        integration.PlatformIntegrationTests.setUp(self)
        self.departments = [
            {'deptId': 'company', 'name': '公司'},
            {'deptId': 'team', 'name': '研发', 'parentDeptId': 'company'},
        ]
        self.employees = [
            {'userId': user, 'name': name, 'departments': [{'deptId': 'team'}]}
            for user, name in [('member', '成员'), ('reviewer', '审批人'), ('executor', '执行人'), ('other', '其他成员')]]
        for module in ('organization', 'permissions', 'views', 'category_supervisors'):
            mock = patch(f'form_designer_api.{module}.organization_snapshot',
                         side_effect=lambda **kwargs: (self.departments, self.employees, 42))
            mock.start()
            self.addCleanup(mock.stop)
        self.form = {'id': 'basic-form', 'name': '基础申请', 'fields': [
            {'id': 'reason', 'type': 'text', 'label': '事由', 'required': True},
            {'id': 'private', 'type': 'text', 'label': '内部字段', 'defaultValue': '内部内容'},
        ], 'permissions': {'accessMode': 'all', 'canSubmit': True}, 'updatedAt': '2026-11-11'}
        nodes = [
            {'id': 'start', 'type': 'start', 'name': '发起', 'formId': self.form['id']},
            {'id': 'review', 'type': 'approval', 'name': '审核', 'assigneeMode': 'specified',
             'assignees': ['reviewer'], 'approvalButtons': [{'key': 'agree', 'enabled': True}]},
            {'id': 'execute', 'type': 'executor', 'name': '执行', 'assigneeMode': 'specified',
             'assignees': ['executor'], 'executorButtons': [{'key': 'complete', 'enabled': True}]},
            {'id': 'end', 'type': 'end', 'name': '结束'},
        ]
        self.workflow = {'id': 'basic-flow', 'name': '基础流程', 'category': '常用流程', 'nodes': nodes,
                         'updatedAt': '2026-11-11', 'publishedVersion': 1,
                         'publishedSnapshot': {'version': 1, 'name': '基础流程', 'category': '常用流程',
                                               'formId': self.form['id'], 'formSchema': self.form, 'nodes': nodes,
                                               'applicantFieldPermissions': [{'fieldId': 'private', 'permission': 'hidden'}]}}
        Form.objects.create(id=self.form['id'], schema_json=json.dumps(self.form), updated_at='2026-11-11')
        self.save_workflow()

    def save_workflow(self):
        Workflow.objects.update_or_create(id=self.workflow['id'], defaults={
            'schema_json': json.dumps(self.workflow), 'updated_at': '2026-11-11'})

    def act_as(self, user, *, system_admin=False, actor=None):
        self.identity.update(userId=user, name=user, canUseSystemAdmin=system_admin,
                             actorUserId=actor or user, actorName=actor or user, isProxying=bool(actor))

    def write(self, path, data=None, method='post'):
        return getattr(self.client, method)('/api/form-designer/' + path, data=data or {},
                                           content_type='application/json', HTTP_AUTHORIZATION='Bearer isolated-test',
                                           HTTP_ORIGIN='https://oa.hzmaijie.com:4433')

    def start(self):
        response = self.write('workflows/basic-flow/runs', {'values': {'reason': '隔离测试'}, 'expectedVersion': 1})
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()

    def test_ungranted_user_can_start_and_only_assigned_users_can_process(self):
        self.assertFalse(PermissionRule.objects.exists())
        self.assertEqual(self.get('portal/home').json()['workflows'][0]['id'], 'basic-flow')
        published = self.get('workflows').json()[0]
        self.assertEqual(published['nodes'], [])
        self.assertNotIn('private', [field['id'] for field in published['publishedSnapshot']['formSchema']['fields']])
        run = self.start()
        review, execute = run['tasks']
        review_path = f"tasks/{run['id']}/{review['id']}/action"
        execute_path = f"tasks/{run['id']}/{execute['id']}/action"
        self.assertEqual(self.write(review_path, {'action': 'agree'}).status_code, 403)
        self.act_as('other')
        self.assertEqual(self.get('approval-records/' + run['id']).status_code, 404)
        self.assertEqual(self.get('tasks/inbox').json(), [])
        self.assertEqual(self.write(review_path, {'action': 'agree'}).status_code, 403)
        self.act_as('other', system_admin=True)
        self.assertEqual(self.write(review_path, {'action': 'agree'}).status_code, 403)
        self.act_as('executor')
        self.assertEqual(self.write(execute_path, {'action': 'complete'}).status_code, 403)
        self.act_as('reviewer')
        self.assertEqual(len(self.get('tasks/inbox').json()), 1)
        self.assertEqual(self.write(review_path, {'action': 'agree', 'comment': '同意'}).status_code, 200)
        self.act_as('executor')
        self.assertEqual(len(self.get('tasks/inbox').json()), 1)
        response = self.write(execute_path, {'action': 'complete'})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['runStatus'], 'completed')
        self.assertEqual(PermissionRule.objects.count(), 0)
        self.assertEqual(set(AuditEvent.objects.values_list('effective_user_id', flat=True)), {'member', 'reviewer', 'executor'})

    def test_legacy_user_exclusion_does_not_remove_basic_access(self):
        PermissionRule.objects.create(permission='user', scope_type='excludedEmployee', target_id='member')
        self.assertEqual(self.get('auth/me').status_code, 200)
        self.start()

    def test_member_and_legacy_designer_cannot_manage_definitions_or_all_records(self):
        cases = [
            ('get', 'permissions', None), ('get', 'permissions/directory', None),
            ('post', 'permissions', {}), ('get', 'workflow-category-settings', None),
            ('post', 'workflow-category-settings', {}), ('post', 'workflow-category-settings/lifecycle', {}),
            ('get', 'category-supervisors', None), ('post', 'category-supervisors', {}),
            ('get', 'workflow-personnel', None), ('post', 'workflow-personnel', {}),
            ('post', 'workflow-personnel/assignees', {}), ('get', 'workflow-audit', None),
            ('get', 'workflows/basic-flow', None), ('post', 'workflows', self.workflow),
            ('put', 'workflows/basic-flow', self.workflow), ('put', 'forms/basic-form', self.form),
            ('post', 'approvals', {'name': '越权流程', 'category': '常用流程'}),
            ('post', 'workflows/basic-flow/publish', {}), ('post', 'workflows/basic-flow/disable', {}),
            ('post', 'workflows/basic-flow/enable', {}), ('delete', 'workflows/basic-flow', {}),
            ('post', 'workflows/basic-flow/restore', {}),
            ('patch', 'workflows/basic-flow/name', {'name': '越权更名', 'updatedAt': '2026-11-11'}),
            ('get', 'forms/basic-form/records', None), ('post', 'forms/basic-form/records', {}),
            ('put', 'forms/basic-form/records/unknown', {}), ('delete', 'forms/basic-form/records/unknown', {}),
            ('post', 'forms/basic-form/records/unknown/restore', {}),
            ('get', 'workflow-runs', None), ('get', 'workflows/basic-flow/runs', None),
        ]
        before = Workflow.objects.get().schema_json
        for legacy in (False, True):
            if legacy:
                PermissionRule.objects.create(permission='designer', scope_type='employee', target_id='member')
            user = self.get('auth/me').json()
            self.assertFalse(user['canDesign'])
            self.assertEqual(user['role'], 'employee')
            for method, path, data in cases:
                with self.subTest(legacy_designer=legacy, method=method, path=path):
                    response = self.get(path) if method == 'get' else self.write(path, data, method)
                    self.assertEqual(response.status_code, 403, response.content)
        self.assertEqual(Workflow.objects.get().schema_json, before)
        self.assertEqual((Workflow.objects.count(), Form.objects.count(), Submission.objects.count(), AuditEvent.objects.count()), (1, 1, 0, 0))

    def test_group_admin_can_manage_only_own_group_and_not_global_settings(self):
        CategorySupervisorState.objects.create(administrators={'常用流程': ['member']})
        # Legacy designer rules must not lift the category boundary.
        PermissionRule.objects.create(permission='designer', scope_type='employee', target_id='member')
        user = self.get('auth/me').json()
        self.assertTrue(user['canDesign'])
        self.assertFalse(user['canDesignGlobally'])
        self.assertFalse(user['canManagePermissions'])
        self.assertEqual(self.write('forms/basic-form', self.form, 'put').status_code, 200)
        self.assertEqual(self.write('workflows/basic-flow/disable').status_code, 200)
        self.assertEqual(self.write('workflows/basic-flow/enable').status_code, 200)
        self.workflow['category'] = '财务流程'
        self.workflow['publishedSnapshot']['category'] = '财务流程'
        self.save_workflow()
        self.assertEqual(self.get('workflows/basic-flow').status_code, 403)
        self.assertEqual(self.write('workflows/basic-flow/disable').status_code, 403)
        self.assertEqual(self.write('forms/basic-form', self.form, 'put').status_code, 403)
        self.assertEqual(self.get('permissions').status_code, 403)

    def test_app_admin_still_has_full_management(self):
        PermissionRule.objects.create(permission='admin', scope_type='employee', target_id='member')
        self.assertTrue(self.get('auth/me').json()['canDesignGlobally'])
        self.assertEqual(self.get('permissions').status_code, 200)
        self.assertEqual(self.write('workflows/basic-flow/disable').status_code, 200)
        self.assertEqual(self.write('workflows/basic-flow/enable').status_code, 200)
        self.assertEqual(self.write('forms/basic-form', self.form, 'put').status_code, 200)

    def test_admin_department_inheritance_and_exclusion_only_affect_management(self):
        PermissionRule.objects.create(permission='admin', scope_type='departmentSub', target_id='company')
        self.assertTrue(self.get('auth/me').json()['canManagePermissions'])
        PermissionRule.objects.create(permission='admin', scope_type='excludedEmployee', target_id='member')
        user = self.get('auth/me').json()
        self.assertFalse(user['canManagePermissions'])
        self.assertFalse(user['canDesign'])
        self.start()

    def test_form_member_and_submit_restrictions_still_apply(self):
        for permissions in ({'accessMode': 'members', 'members': ['other']}, {'canSubmit': False}):
            with self.subTest(permissions=permissions):
                self.form['permissions'] = permissions
                self.save_workflow()
                self.assertEqual(self.get('portal/home').json()['workflows'], [])
                for action in ('preview', 'runs'):
                    response = self.write('workflows/basic-flow/' + action, {'values': {'reason': '测试'}})
                    self.assertEqual(response.status_code, 403, response.content)
        self.assertEqual(WorkflowRun.objects.count(), 0)
        self.form['permissions'] = {'accessMode': 'members', 'members': ['member']}
        self.save_workflow()
        self.start()

    def test_disabled_and_unpublished_flows_still_reject_submission(self):
        for state in ('disabledAt', 'publishedSnapshot'):
            previous = self.workflow.get(state)
            self.workflow[state] = '2026-11-11' if state == 'disabledAt' else None
            self.save_workflow()
            self.assertEqual(self.get('portal/home').json()['workflows'], [])
            self.assertEqual(self.write('workflows/basic-flow/runs', {'values': {'reason': '测试'}}).status_code, 409)
            self.workflow[state] = previous
        self.assertEqual(WorkflowRun.objects.count(), 0)

    def test_permissions_report_basic_access_without_granting_legacy_design_role(self):
        PermissionRule.objects.create(permission='designer', scope_type='employee', target_id='member')
        self.act_as('other', system_admin=True)
        result = self.get('permissions').json()
        self.assertEqual(result['defaultAccess'], 'authenticated')
        self.assertEqual(result['effectiveMembers']['designer'], [])
        self.assertEqual(result['effectiveMembers']['user'], ['executor', 'member', 'other', 'reviewer'])
        self.assertEqual(result['items'][0]['permission'], 'designer')
