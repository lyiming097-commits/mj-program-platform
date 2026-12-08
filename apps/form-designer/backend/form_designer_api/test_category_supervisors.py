from unittest.mock import patch
from django.test import TestCase

from .errors import HTTPException
from .models import CategorySupervisorState
from .organization import routing_users
from .services import evaluate_workflow_route, validate_workflow_for_publish


class CategoryRoutingTests(TestCase):
    def setUp(self):
        self.users = [
            {'username': 'applicant', 'displayName': '申请人', 'role': 'employee', 'department': '研发', 'departmentIds': ['dev'], 'managerUsername': 'org-boss', 'managerUserIds': ['org-boss']},
            {'username': 'org-boss', 'displayName': '组织主管', 'role': 'manager', 'department': '研发'},
            {'username': 'sales-boss', 'displayName': '销售主管', 'role': 'employee', 'department': '销售'},
            {'username': 'finance-boss', 'displayName': '财务主管', 'role': 'employee', 'department': '财务'},
        ]
        CategorySupervisorState.objects.create(assignments={'销售流程': ['sales-boss'], '财务流程': ['finance-boss']})

    def route(self, category, nodes=None):
        return evaluate_workflow_route({'category': category, 'nodes': nodes or [
            {'id': 'approve', 'type': 'approval', 'name': '主管审批', 'assigneeMode': 'direct_manager'},
        ]}, {}, {}, self.users[0], self.users)[1]

    def test_approval_direct_manager_uses_applicant_department_regardless_of_category(self):
        self.assertEqual(self.route('销售流程')[0]['assignees'], ['org-boss'])
        self.assertEqual(self.route('财务流程')[0]['assignees'], ['org-boss'])
        self.assertEqual(self.route('销售流程')[0]['assigneeMode'], 'direct_manager')

    def test_repeated_nodes_share_department_snapshot_and_independent_assignee_lists(self):
        nodes = [{'id': str(index), 'type': 'approval', 'assigneeMode': 'direct_manager'} for index in range(3)]
        with self.assertNumQueries(0):
            tasks = self.route('销售流程', nodes)
        tasks[0]['assignees'].clear()
        self.assertEqual(tasks[1]['assignees'], ['org-boss'])

    def test_unmatched_branch_does_not_require_a_supervisor(self):
        nodes = [{'id': 'condition', 'type': 'condition', 'branches': [
            {'fieldId': 'amount', 'operator': 'gt', 'value': '100', 'nodes': [{'type': 'approval', 'assigneeMode': 'direct_manager'}]},
            {'isDefault': True, 'nodes': []},
        ]}]
        with self.assertNumQueries(0):
            self.assertEqual(self.route('未配置', nodes), [])

    def test_missing_and_unavailable_department_supervisors_fail_closed(self):
        self.users[0]['managerUserIds'] = []
        with self.assertRaises(HTTPException) as error:
            self.route('未配置')
        self.assertEqual(error.exception.status_code, 422)
        self.assertIn('发起人所属部门的有效主管', error.exception.detail)
        self.users[0]['managerUserIds'] = ['org-boss']
        self.users = [user for user in self.users if user['username'] != 'org-boss']
        with self.assertRaises(HTTPException) as error:
            self.route('销售流程')
        self.assertEqual(error.exception.status_code, 422)

    def test_publish_defers_applicant_department_resolution_to_submission(self):
        schema = {'category': '未配置', 'nodes': [
            {'type': 'start'},
            {'type': 'approval', 'name': '直属主管', 'assigneeMode': 'direct_manager', 'approvalButtons': [{'key': 'agree', 'enabled': True}]},
            {'type': 'end'},
        ]}
        self.assertEqual(validate_workflow_for_publish(schema, {}, self.users), [])

    def test_category_changes_do_not_modify_previously_resolved_tasks(self):
        old_tasks = self.route('销售流程')
        CategorySupervisorState.objects.update(assignments={'销售流程': ['finance-boss']})
        self.assertEqual(old_tasks[0]['assignees'], ['org-boss'])
        self.assertEqual(self.route('销售流程')[0]['assignees'], ['org-boss'])
        self.users[0]['managerUserIds'] = ['finance-boss']
        self.assertEqual(old_tasks[0]['assignees'], ['org-boss'])
        self.assertEqual(self.route('销售流程')[0]['assignees'], ['finance-boss'])

    def test_uses_authoritative_memberships_and_deduplicates_multiple_managers(self):
        departments = [
            {'deptId': 'dev', 'name': '研发', 'managerUserIds': ['org-boss', 'applicant', 'finance-boss']},
            {'deptId': 'other', 'name': '研发', 'managerUserIds': ['finance-boss', 'sales-boss']},
        ]
        employees = [{'userId': user['username'], 'name': user['displayName'],
                      'departments': [{'deptId': 'dev'}, {'deptId': 'other'}] if user['username'] == 'applicant' else []}
                     for user in self.users]
        employees[0]['managerUserId'] = 'client-chosen-boss'
        with patch('form_designer_api.organization.organization_snapshot', return_value=(departments, employees, 42)):
            self.users = routing_users()
        self.assertEqual(self.route('无分类主管')[0]['assignees'], ['org-boss', 'finance-boss', 'sales-boss'])
        spoofed = {**self.users[0], 'managerUserIds': ['sales-boss']}
        tasks = evaluate_workflow_route({'nodes': [{'type': 'approval', 'assigneeMode': 'direct_manager'}]}, {}, {}, spoofed, self.users)[1]
        self.assertEqual(tasks[0]['assignees'], ['org-boss', 'finance-boss', 'sales-boss'])

    def test_self_only_supervisor_does_not_fall_back_to_general_manager(self):
        self.users[0]['managerUserIds'] = ['applicant']
        self.users.append({'username': 'ceo', 'displayName': '总经理', 'role': 'general_manager'})
        with self.assertRaises(HTTPException):
            self.route('销售流程')
