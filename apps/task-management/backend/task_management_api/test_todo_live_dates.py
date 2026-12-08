"""Every date is independently editable, including future arrangements."""
from datetime import date, datetime, timezone
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import patch

from django.apps import apps
from django.db import connection
from django.test import TestCase

from . import task_views, todo_timeline, todo_daily, tests as helpers
from .models import TaskItem, TaskTodoCategory, TaskTodoTimelineVersion, TaskTreeNode, TaskProcessRecord
from .todo_node_actions import todo_node_actions


class LiveTimelineDatesTests(TestCase):
    def setUp(self):
        self.clock = patch('django.utils.timezone.localdate', return_value=date(2026, 10, 14))
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.label = TaskTodoCategory.objects.create(owner_user_id='member-1', name='3213')
        self.task = self.fixture.make_task('现有任务', assignee_user_id='member-1')
        self.task.start_date = date(2026, 10, 14)
        self.task.save(update_fields=['start_date'])
        TaskTreeNode.objects.create(task=self.task, tree_scope='company')
        todo_timeline.ensure_baseline('member-1')
        todo_daily.ensure_current('member-1')

    def state(self, day):
        return todo_timeline.state_for_date('member-1', date.fromisoformat(day))

    def request(self, method, payload):
        return self.fixture.request(method, '/api/task-management/test', payload,
                                    user_id='member-1', include_write_context=False)

    def rename(self, day, name):
        response = task_views.todo_category_item(self.request('patch', {
            'effectiveDate': day, 'name': name, **self.state(day)[1].revision,
        }), self.label.pk)
        self.assertEqual(response.status_code, 200, response.content)
        return self.fixture.payload(response)

    def act(self, day, action, sources, **extra):
        return todo_node_actions(self.fixture.request('post', '/todo-timeline/nodes/actions', {
            'effectiveDate': day, 'action': action, 'sources': sources, 'fullTree': True,
            **self.state(day)[1].revision, **extra}, user_id='member-1',
            include_write_context=action in {'convert', 'delete-selection'}))

    def test_past_edit_updates_one_shared_tree_without_date_boundaries(self):
        self.rename('2026-10-14', '今日安排')
        self.rename('2026-10-12', '统一安排')
        for day in ['2026-10-12', '2026-10-14', '2026-10-30']:
            self.assertEqual(self.state(day)[0][0].name, '统一安排')
        self.assertEqual(TaskTodoTimelineVersion.objects.filter(is_archived=False).count(), 1)

    def test_different_date_tabs_share_one_revision_and_reject_stale_writes(self):
        stale = self.state('2026-10-20')[1].revision
        self.rename('2026-10-17', '新的')
        response = task_views.todo_category_item(self.request('patch', {
            'effectiveDate': '2026-10-20', 'name': '过时的', **stale,
        }), self.label.pk)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.state('2026-10-20')[0][0].name, '新的')

    def test_past_create_convert_and_full_copy_are_rejected_atomically_but_references_allowed(self):
        day = '2026-10-13'
        # A final day outside the planned interval remains available in history.
        self.task.start_date = date(2026, 10, 12)
        self.task.workflow_stage = 'completed'
        self.task.save()
        record = TaskProcessRecord.objects.create(task=self.task, action='completed',
            to_stage='completed', task_version=self.task.version)
        TaskProcessRecord.objects.filter(pk=record.pk).update(created_at=datetime(2026, 10, 13, 4, tzinfo=timezone.utc))
        label_ref = {'kind': 'category', 'id': str(self.label.pk)}
        task_ref = {'kind': 'task', 'id': str(self.task.pk)}
        categories, state = self.state(day)
        state.placements[self.task.pk] = {'categoryId': self.label.pk, 'sortOrder': 0}
        todo_timeline.save_state('member-1', date.fromisoformat(day), categories, state, 'member-1')
        before = list(TaskTodoTimelineVersion.objects.values())
        identities = TaskTodoCategory.objects.count()
        for action, sources, extra in [
            ('convert', [label_ref], {'displayType': 'task'}),
            ('copy', [task_ref], {'target': {'kind': 'day'}}),
            ('copy', [label_ref], {'target': {'kind': 'day'}, 'includeDescendants': True}),
        ]:
            response = self.act(day, action, sources, **extra)
            self.assertEqual(response.status_code, 400, response.content)
            self.assertEqual(self.fixture.payload(response)['code'], 'TODO_PAST_TASK_CREATION_FORBIDDEN')
            self.assertEqual(TaskItem.objects.count(), 1)
            self.assertEqual(TaskTodoCategory.objects.count(), identities)
            self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before)
        response = task_views.tasks_collection(self.fixture.request('post', '/api/task-management/tasks', {
            'content': '禁止新增', 'originScope': 'person', 'treeScope': 'person', 'treeUserId': 'member-1',
            'todoTimelineParentDay': True, 'todoTimelineDate': day,
        }, user_id='member-1'))
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(self.fixture.payload(response)['code'], 'TODO_PAST_TASK_CREATION_FORBIDDEN')
        self.assertEqual(TaskItem.objects.count(), 1)
        self.assertEqual(self.act(day, 'copy', [label_ref], target={'kind': 'day'}).status_code, 200)
        self.assertEqual(self.act(day, 'reference', [task_ref], target=label_ref).status_code, 200)
        self.assertEqual(TaskItem.objects.count(), 1)
        self.assertEqual(len(self.state('2026-10-14')[0]), 3)

    def test_future_conversion_changes_shared_type_but_keeps_scheduled_start(self):
        response = self.act('2026-10-16', 'convert', [{'kind': 'category', 'id': str(self.label.pk)}], displayType='task')
        self.assertEqual(response.status_code, 200, response.content)
        row = self.state('2026-10-16')[0][0]
        self.assertFalse(row.label_before_start)
        self.assertEqual(TaskItem.objects.get(pk=row.content_task_id).start_date, date(2026, 10, 16))
        self.assertIsNone(TaskItem.objects.get(pk=row.content_task_id).estimated_completion_date)
        for day in ['2026-10-13', '2026-10-14', '2026-10-20']:
            self.assertEqual(self.state(day)[0][0].content_task_id, row.content_task_id)

    def test_future_task_without_explicit_start_uses_selected_day(self):
        response = task_views.tasks_collection(self.fixture.request('post', '/api/task-management/tasks', {
            'content': '周五安排', 'originScope': 'person', 'treeScope': 'person', 'treeUserId': 'member-1',
            'recipients': [{'type': 'employee', 'id': 'member-1'}],
            'todoTimelineParentDay': True, 'todoTimelineDate': '2026-10-16',
        }, user_id='member-1'))
        self.assertEqual(response.status_code, 201, response.content)
        task_id = self.fixture.payload(response)['item']['id']
        self.assertEqual(TaskItem.objects.get(pk=task_id).start_date, date(2026, 10, 16))
        self.assertIsNone(TaskItem.objects.get(pk=task_id).estimated_completion_date)
        self.assertIn(int(task_id), self.state('2026-10-16')[1].placements)
        self.assertIn(int(task_id), self.state('2026-10-14')[1].placements)
        self.assertIn(int(task_id), self.state('2026-10-13')[1].placements)

    def test_full_mutation_and_boundary_never_disclose_inaccessible_task_ids(self):
        hidden = self.fixture.make_task('私有', origin_scope='person', origin_user_id='other-1',
            tree_scope='person', tree_user_id='other-1', recipient_id='other-1')
        baseline = TaskTodoTimelineVersion.objects.get(effective_date=todo_timeline.BASELINE_DATE)
        baseline.task_placements = {str(task.pk): {'inDay': True} for task in [self.task, hidden]}
        baseline.categories[0]['parentTaskId'] = str(hidden.pk)
        baseline.save()
        result = self.rename('2026-10-12', '历史标签')['timelineVersion']
        for snapshot in [result, *result['preservedVersions']]:
            self.assertEqual([row['taskId'] for row in snapshot['taskPlacements']], [str(self.task.pk)])
            self.assertEqual(snapshot['categories'][0]['parentTaskId'], '')

    def test_calendar_creation_preserves_explicit_null_or_selected_dates(self):
        for dates in [
            {'startDate': None, 'estimatedCompletionDate': None},
            {'startDate': None, 'estimatedCompletionDate': '2026-10-18'},
            {'startDate': '2026-10-16', 'estimatedCompletionDate': None},
            {'startDate': '2026-10-16', 'estimatedCompletionDate': '2026-10-19'},
        ]:
            with self.subTest(dates=dates):
                response = task_views.tasks_collection(self.fixture.request('post', '/api/task-management/tasks', {
                    'content': '明确指定日期', 'originScope': 'person', 'treeScope': 'person', 'treeUserId': 'member-1',
                    'recipients': [{'type': 'employee', 'id': 'member-1'}],
                    'todoTimelineParentDay': True, 'todoTimelineDate': '2026-10-16', **dates,
                }, user_id='member-1'))
                self.assertEqual(response.status_code, 201, response.content)
                task = TaskItem.objects.get(pk=self.fixture.payload(response)['item']['id'])
                self.assertEqual(task.start_date.isoformat() if task.start_date else None, dates['startDate'])
                self.assertEqual(task.estimated_completion_date.isoformat() if task.estimated_completion_date else None,
                                 dates['estimatedCompletionDate'])

    def test_consolidation_archives_the_input_without_changing_task_content(self):
        before = TaskTodoTimelineVersion.objects.get(is_archived=False)
        old_data = (before.categories, before.assignments, before.task_placements)
        task_data = list(TaskItem.objects.values())
        module = import_module('task_management_api.migrations._shared_tree_merge')
        module.consolidate(apps, SimpleNamespace(connection=connection))
        before.refresh_from_db()
        self.assertTrue(before.is_archived)
        self.assertEqual((before.categories, before.assignments, before.task_placements), old_data)
        self.assertEqual(list(TaskItem.objects.values()), task_data)
        self.assertEqual(TaskTodoTimelineVersion.objects.filter(is_archived=False).count(), 1)
