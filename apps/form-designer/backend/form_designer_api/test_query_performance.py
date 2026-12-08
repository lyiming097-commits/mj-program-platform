"""PostgreSQL regressions for bounded reads and unchanged record visibility."""
import json
from copy import deepcopy
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from . import services
from .errors import HTTPException
from .models import Form, Workflow, WorkflowRun
from .portal_home import homepage
from .repositories import WorkflowRunRepository


class QueryPerformanceTests(TestCase):
    def save_run(self, identifier, owner='other', tasks=None, **extra):
        run = {
            'id': identifier, 'workflowId': 'flow', 'workflowName': '审批', 'workflowVersion': 1,
            'workflowCategory': '人事流程', 'formId': 'form', 'submissionId': identifier,
            'applicantUsername': owner, 'applicant': '申请人', 'title': identifier, 'titleVersion': 1,
            'status': 'pending', 'createdAt': '2026-11-12T00:00:00Z', 'tasks': tasks or [],
            'formSchema': {'id': 'form', 'name': '审批', 'permissions': {}, 'fields': [
                {'id': 'public', 'type': 'text'}, {'id': 'secret', 'type': 'text'},
            ]},
            'values': {'public': '可以查看', 'secret': '不应披露'},
            'applicantFieldPermissions': [{'fieldId': 'secret', 'permission': 'hidden'}],
            **extra,
        }
        WorkflowRun.objects.create(id=identifier, workflow_id='flow', workflow_version=1,
            form_id='form', submission_id=identifier, applicant='申请人', status=run['status'],
            result_json=json.dumps(run), created_at=run['createdAt'])
        return run

    def task(self, status='pending', node_type='approval', decisions=None, **extra):
        return {'id': 'task', 'nodeType': node_type, 'nodeName': '处理', 'status': status,
                'assignees': ['member'], 'assigneeNames': ['成员'], 'decisions': decisions or [],
                'fieldPermissions': [{'fieldId': 'secret', 'permission': 'hidden'}], **extra}

    def setUp(self):
        self.member = {'username': 'member'}
        self.save_run('unrelated')
        self.save_run('own', 'member')
        self.save_run('pending', tasks=[self.task()])
        self.save_run('future', tasks=[self.task('waiting')])
        self.save_run('sequential', tasks=[self.task(assignees=['first', 'member'])])
        self.save_run('copied', tasks=[self.task('completed', 'cc')])
        self.save_run('future-copy', tasks=[self.task('waiting', 'cc')])
        self.save_run('processed', tasks=[self.task('completed', decisions=[{
            'username': 'member', 'action': 'agree', 'createdAt': '2026-11-12T01:00:00Z',
        }])], status='completed')
        self.save_run('delegated', submittedByActorId='member')
        denied_form = {'id': 'form', 'permissions': {'canViewOwnRecords': False}, 'fields': []}
        self.save_run('own-hidden', 'member', formSchema=denied_form)
        self.save_run('delegated-hidden', submittedByActorId='member', formSchema=denied_form)

    def test_candidate_filter_keeps_all_authorization_checks(self):
        self.assertEqual({x['id'] for x in services.list_approval_records(self.member)}, {'own'})
        self.assertEqual({x['id'] for x in services.list_approval_records(self.member, 'personal')},
                         {'own', 'pending', 'copied', 'processed', 'delegated'})
        self.assertEqual([x['runId'] for x in services.list_task_inbox(self.member)], ['pending'])
        self.assertEqual([x['runId'] for x in services.list_task_history(self.member)], ['processed'])

    def test_indexed_lists_equal_full_scan_for_members_admins_and_proxy_targets(self):
        all_rows = WorkflowRunRepository.list_all()
        for user in [self.member, {'username': 'unknown'},
                     {'username': 'other', 'actorUserId': 'member'},
                     {'username': 'member', 'canManagePermissions': True}]:
            for scope in ['applications', 'personal']:
                actual = services.list_approval_records(user, scope)
                with patch.object(WorkflowRunRepository, 'list_candidates', return_value=all_rows):
                    expected = services.list_approval_records(user, scope)
                self.assertEqual(actual, expected)

    def test_single_detail_reads_one_row_even_with_unrelated_history(self):
        with CaptureQueriesContext(connection) as captured:
            detail = services.get_approval_record('own', self.member)
        selects = [item['sql'] for item in captured if item['sql'].lstrip().startswith('SELECT')]
        self.assertEqual(len(selects), 1)
        self.assertIn('WHERE id =', selects[0])
        self.assertEqual(detail['title'], 'own')
        self.assertNotIn('secret', detail['values'])
        with self.assertRaises(HTTPException) as error:
            services.get_approval_record('unrelated', self.member)
        self.assertEqual(error.exception.status_code, 404)

    def test_single_detail_preserves_current_processed_copy_and_proxy_visibility(self):
        for identifier in ['pending', 'processed', 'copied', 'delegated']:
            detail = services.get_approval_record(identifier, self.member)
            self.assertNotIn('secret', detail['values'])
        for identifier in ['future', 'future-copy', 'sequential', 'own-hidden', 'delegated-hidden', 'missing']:
            with self.assertRaises(HTTPException) as error:
                services.get_approval_record(identifier, self.member)
            self.assertEqual(error.exception.status_code, 404)

    def test_history_fallback_reads_only_related_form_and_workflow(self):
        Form.objects.create(id='form', schema_json=json.dumps({'id': 'form', 'name': '旧表单', 'fields': []}), updated_at='now')
        Workflow.objects.create(id='flow', schema_json=json.dumps({'id': 'flow', 'category': '旧分类'}), updated_at='now')
        row = WorkflowRun.objects.get(pk='own')
        run = json.loads(row.result_json)
        del run['formSchema'], run['workflowCategory']
        row.result_json = json.dumps(run)
        row.save()
        with CaptureQueriesContext(connection) as captured:
            detail = services.get_approval_record('own', self.member)
        self.assertEqual(detail['workflowCategory'], '旧分类')
        self.assertEqual(detail['formSchema']['name'], '旧表单')
        self.assertEqual(detail['title'], 'own')
        selects = [item['sql'] for item in captured if item['sql'].lstrip().startswith('SELECT')]
        self.assertEqual(len(selects), 3)
        self.assertTrue(all('WHERE id =' in query for query in selects))

    def test_admin_home_keeps_own_visibility_without_loading_unrelated_records(self):
        user = {**self.member, 'canManagePermissions': True}
        with patch('form_designer_api.portal_home.list_workflows', return_value=[]), \
             patch('form_designer_api.portal_home.recycled_categories', return_value={}), \
             patch.object(WorkflowRunRepository, 'list_all', side_effect=AssertionError('full scan')):
            result = homepage(user)
        # Administrator visibility is preserved even for their own restricted form.
        self.assertEqual(result['sections']['mine']['total'], 2)
        self.assertEqual(result['sections']['pending']['total'], 1)
        self.assertEqual(result['sections']['copied']['total'], 1)

    def test_candidate_parameters_are_literal_and_indexes_exist(self):
        self.assertEqual(WorkflowRunRepository.list_candidates("member' OR 1=1 --"), [])
        with connection.cursor() as cursor:
            constraints = connection.introspection.get_constraints(cursor, 'workflow_runs')
        self.assertIn('workflow_run_people_gin', constraints)
        self.assertIn('workflow_run_applicant_idx', constraints)
