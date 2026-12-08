import json
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings

from . import platform
from .errors import HTTPException
from .models import AuditEvent, Form, PermissionRule, Submission, Workflow, WorkflowRun
from .organization import routing_users
from .services import evaluate_workflow_route, resolve_node_assignees


def organization():
    departments = [
        {'deptId': 101, 'name': '产品组', 'parentDeptId': 102, 'managerUserIds': []},
        {'deptId': 102, 'name': '产品部', 'parentDeptId': 103, 'managerUserIds': ['department-boss']},
        {'deptId': 103, 'name': '中心', 'parentDeptId': None, 'managerUserIds': ['center-boss']},
    ]
    employees = [
        {'userId': 'applicant', 'name': '申请人', 'departments': [{'deptId': 101}]},
        {'userId': 'department-boss', 'name': '部门主管', 'departments': []},
        {'userId': 'second-boss', 'name': '另一主管', 'departments': []},
        {'userId': 'center-boss', 'name': '中心主管', 'departments': []},
    ]
    return departments, employees, 42


APPROVAL = {'id': 'approval', 'type': 'approval', 'name': '审批人', 'assigneeMode': 'direct_manager'}


class DepartmentManagerChainTests(SimpleTestCase):
    def setUp(self):
        self.departments, self.employees, self.revision = organization()
        snapshot = patch('form_designer_api.organization.organization_snapshot',
                         return_value=(self.departments, self.employees, self.revision))
        snapshot.start()
        self.addCleanup(snapshot.stop)

    def route(self):
        users = routing_users()
        return evaluate_workflow_route({'nodes': [APPROVAL]}, {}, {}, users[0], users)[1][0]['assignees']

    def test_empty_team_uses_parent_manager_and_stops_before_center(self):
        self.assertEqual(self.route(), ['department-boss'])
        users = routing_users()
        self.assertEqual(users[0]['departmentIds'], ['101'])
        self.assertEqual(users[0]['managerUserIds'], [])
        self.assertIsNone(users[0]['managerUsername'])
        self.assertEqual(resolve_node_assignees({**APPROVAL, 'type': 'executor'}, users[0], {}, users), [])

    def test_valid_local_managers_take_priority_and_preserve_order(self):
        self.departments[0]['managerUserIds'] = ['second-boss', 'applicant', 'department-boss', 'second-boss']
        self.assertEqual(self.route(), ['second-boss', 'department-boss'])

    def test_self_or_unavailable_managers_are_skipped_before_ascending(self):
        self.departments[0]['managerUserIds'] = ['applicant', 'departed-user']
        self.departments[1]['managerUserIds'] = ['disabled-user', 'applicant']
        self.assertEqual(self.route(), ['center-boss'])
        self.departments[1]['managerUserIds'].append('department-boss')
        self.assertEqual(self.route(), ['department-boss'])

    def test_multiple_memberships_resolve_independently_and_deduplicate(self):
        self.departments.extend([
            {'deptId': 104, 'name': '另一小组', 'parentDeptId': 102, 'managerUserIds': []},
            {'deptId': 105, 'name': '另一部门', 'managerUserIds': ['second-boss', 'department-boss']},
        ])
        self.employees[0]['departments'].extend([{'deptId': 104}, {'deptId': 105}])
        self.assertEqual(self.route(), ['department-boss', 'second-boss'])

    def test_legacy_singular_manager_field_is_supported(self):
        self.departments[1].update(managerUserIds=[], managerUserId='department-boss')
        self.assertEqual(self.route(), ['department-boss'])

    def test_cycles_missing_parents_and_root_without_manager_fail_closed(self):
        self.departments[1]['managerUserIds'] = []
        for parent in (101, 999, None):
            with self.subTest(parent=parent):
                self.departments[1]['parentDeptId'] = parent
                # Display paths cannot bypass a missing/disabled parent.
                self.departments[1]['departmentPath'] = [self.departments[2]]
                with self.assertRaises(HTTPException) as error:
                    self.route()
                self.assertEqual(error.exception.status_code, 422)

    def test_forged_applicant_fields_cannot_override_authoritative_membership(self):
        users = routing_users()
        spoofed = {**users[0], 'departmentIds': ['103'], 'approvalManagerUserIds': ['center-boss']}
        self.assertEqual(resolve_node_assignees(APPROVAL, spoofed, {'department': '中心'}, users), ['department-boss'])
        self.assertEqual(resolve_node_assignees(APPROVAL, {**spoofed, 'username': 'unknown'}, {}, users), [])


@override_settings(CSRF_TRUSTED_ORIGINS=['https://oa.hzmaijie.com:4433'])
class DepartmentManagerApplicationTests(TestCase):
    def setUp(self):
        self.departments, self.employees, self.revision = organization()
        self.identity = {'userId': 'applicant', 'name': '申请人', 'actorUserId': 'center-boss',
                         'actorName': '中心主管', 'isProxying': True, 'canUseSystemAdmin': False}
        patches = [patch(f'{platform.PlatformAuthTokenMiddleware.__module__}.introspect_auth_token',
                         side_effect=lambda *a, **k: self.identity)]
        patches.extend(patch(f'form_designer_api.{module}.organization_snapshot',
                             return_value=(self.departments, self.employees, self.revision))
                       for module in ('organization', 'permissions', 'views'))
        for mock in patches:
            mock.start()
            self.addCleanup(mock.stop)
        PermissionRule.objects.create(permission='user', scope_type='employee', target_id='applicant')
        form = {'id': 'chain-form', 'name': '主管链测试', 'fields': [
            {'id': 'reason', 'type': 'text', 'label': '申请说明', 'required': True},
        ], 'permissions': {'accessMode': 'all', 'canSubmit': True}}
        workflow = {'id': 'chain-flow', 'name': '主管链测试', 'category': '产品', 'publishedVersion': 1,
                    'publishedSnapshot': {'version': 1, 'formId': form['id'], 'formSchema': form,
                                          'name': '主管链测试', 'nodes': [APPROVAL]}}
        Form.objects.create(id=form['id'], schema_json=json.dumps(form), updated_at='2026-11-10')
        Workflow.objects.create(id=workflow['id'], schema_json=json.dumps(workflow), updated_at='2026-11-10')

    def post(self, action):
        return self.client.post('/api/form-designer/workflows/chain-flow/' + action,
                                data={'values': {'reason': '隔离测试'}, 'expectedVersion': 1},
                                content_type='application/json', HTTP_AUTHORIZATION='Bearer isolated-test',
                                HTTP_ORIGIN='https://oa.hzmaijie.com:4433')

    def test_preview_and_submission_use_effective_applicant_parent_manager(self):
        preview = self.post('preview')
        self.assertEqual(preview.status_code, 200, preview.content)
        self.assertEqual(preview.json()['steps'][0]['assigneeNames'], ['部门主管'])
        self.assertEqual((WorkflowRun.objects.count(), Submission.objects.count(), AuditEvent.objects.count()), (0, 0, 0))
        submitted = self.post('runs')
        self.assertEqual(submitted.status_code, 201, submitted.content)
        run = json.loads(WorkflowRun.objects.get().result_json)
        self.assertEqual(run['tasks'][0]['assignees'], ['department-boss'])
        self.assertEqual(run['submittedByActorId'], 'center-boss')
        event = AuditEvent.objects.get()
        self.assertEqual((event.effective_user_id, event.actor_user_id), ('applicant', 'center-boss'))

    def test_submission_rechecks_managers_and_preserves_existing_tasks(self):
        self.assertEqual(self.post('runs').status_code, 201)
        old = WorkflowRun.objects.get()
        self.assertEqual(self.post('preview').json()['steps'][0]['assigneeNames'], ['部门主管'])
        self.departments[1]['managerUserIds'] = ['second-boss']
        self.assertEqual(self.post('runs').status_code, 201)
        new = WorkflowRun.objects.exclude(pk=old.pk).get()
        old.refresh_from_db()
        self.assertEqual(json.loads(old.result_json)['tasks'][0]['assignees'], ['department-boss'])
        self.assertEqual(json.loads(new.result_json)['tasks'][0]['assignees'], ['second-boss'])

    def test_no_valid_manager_rejects_preview_and_submission_without_partial_writes(self):
        for department in self.departments:
            department['managerUserIds'] = ['applicant', 'unavailable']
        for action in ('preview', 'runs'):
            response = self.post(action)
            self.assertEqual(response.status_code, 422, response.content)
            self.assertIn('上级部门', response.json()['detail'])
        self.assertEqual((WorkflowRun.objects.count(), Submission.objects.count(), AuditEvent.objects.count()), (0, 0, 0))

    def test_application_access_needs_no_separate_user_grant(self):
        PermissionRule.objects.all().delete()
        self.assertEqual(self.post('preview').status_code, 200)
        self.assertEqual(self.post('runs').status_code, 201)
        self.assertEqual(WorkflowRun.objects.count(), 1)
