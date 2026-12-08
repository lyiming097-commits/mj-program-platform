from datetime import date
from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.db import connection
from django.test import TestCase

from . import task_views, todo_timeline, todo_daily, tests as helpers
from .models import TaskAssignee, TaskHistoryLog, TaskItem, TaskTodoCategory, TaskTreeNode, TaskUserView
from .task_permissions import task_belongs_to_personal_work
from .todo_node_actions import todo_node_actions


class PersonalWorkSourceTests(TestCase):
    def setUp(self):
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def task(self, **kwargs):
        return self.fixture.make_task('来源测试', **kwargs)

    def queue(self):
        response = task_views.workspace(self.fixture.request('get', '/api/task-management/workspace?view=personal_work', user_id='member-1'))
        self.assertEqual(response.status_code, 200, response.content)
        return self.fixture.payload(response)

    def test_local_creation_survives_reassignment_and_external_requires_current_assignee(self):
        own = self.task(origin_scope='person', origin_user_id='member-1', personal_work_owner_id='member-1')
        external = self.task(origin_scope='person', origin_user_id='other-1', assignee_user_id='member-1')
        foreign_tree = self.task(origin_scope='person', origin_user_id='other-1', personal_work_owner_id='other-1', assignee_user_id='member-1')
        recipient_only = self.task()
        department_only = self.task(recipient_type='department', recipient_id=str(self.fixture.department.pk))
        self.fixture.place_task_fixtures(own, external, foreign_tree, recipient_only, department_only)
        # Even a reference currently placed in my personal tree is not a birth record.
        TaskTreeNode.objects.create(task=recipient_only, tree_scope='person', tree_user_id='member-1')
        self.assertEqual(set(self.queue()['todoTaskIds']), {str(t.pk) for t in [own, external, foreign_tree]})
        for task in [own, external, foreign_tree]:
            task.assignee_user_id = 'other-1'
            task.save(update_fields=['assignee_user_id'])
        self.assertEqual(set(self.queue()['todoTaskIds']), {str(own.pk)})
        recipient_only.assignee_user_id = 'member-1'
        recipient_only.save(update_fields=['assignee_user_id'])
        self.assertEqual(set(self.queue()['todoTaskIds']), {str(own.pk), str(recipient_only.pk)})

    def test_assignee_relation_is_authoritative_and_metadata_does_not_grant_content_access(self):
        task = self.task(assignee_user_id='member-1')
        TaskAssignee.objects.create(task=task, user_id='other-1', user_name='其他人')
        self.assertFalse(task_belongs_to_personal_work(task, 'member-1'))
        self.assertTrue(task_belongs_to_personal_work(task, 'other-1'))
        self.assertFalse(task_belongs_to_personal_work(task, ''))
        task.is_deleted = True
        self.assertFalse(task_belongs_to_personal_work(task, 'other-1'))

    def test_visible_recipient_cannot_bypass_queue_via_any_timeline_write(self):
        task = self.task()
        TaskTreeNode.objects.create(task=task, tree_scope='person', tree_user_id='member-1')
        day = date.today().isoformat()
        todo_daily.ensure_current('member-1')
        _, state = todo_timeline.state_for_date('member-1', date.fromisoformat(day))
        def request(payload, method='post'):
            return self.fixture.request(method, '/api/task-management/test', payload, user_id='member-1', include_write_context=False)
        responses = [
            task_views.task_todo_category(request({'effectiveDate': day, 'categoryId': None}, 'patch'), task.pk),
            task_views.todo_categories_collection(request({'effectiveDate': day, 'name': '绕过', 'parentTaskId': str(task.pk)})),
            task_views.todo_timeline_nodes_move(request({'effectiveDate': day, 'sourceDate': day, 'targetDate': day, **state.revision,
                'sources': [{'kind': 'task', 'id': str(task.pk)}], 'target': {'kind': 'day'}})),
            todo_node_actions(request({'effectiveDate': day, **state.revision, 'action': 'reference',
                'sources': [{'kind': 'task', 'id': str(task.pk)}], 'target': {'kind': 'day'}})),
        ]
        self.assertEqual([response.status_code for response in responses], [404] * len(responses))

    def test_creation_sets_server_provenance_and_ignores_forged_source(self):
        payload = {'content': '本地任务', 'originScope': 'person', 'treeScope': 'person', 'treeUserId': 'member-1',
            'todoTimelineParentDay': True, 'todoTimelineDate': date.today().isoformat(), 'assigneeUserId': '',
            'recipients': [{'type': 'employee', 'id': 'member-1'}], 'personalWorkOwnerId': 'other-1'}
        response = task_views.tasks_collection(self.fixture.request('post', '/api/task-management/tasks', payload, user_id='member-1'))
        self.assertEqual(response.status_code, 201, response.content)
        item = self.fixture.payload(response)['item']
        self.assertEqual(item['personalWorkOwnerId'], 'member-1')
        self.assertIn(item['id'], self.queue()['todoTaskIds'])
        external = {**payload, 'content': '公司任务', 'originScope': 'company', 'treeScope': 'company', 'treeUserId': '',
            'personalWorkOwnerId': 'member-1'}
        external.pop('todoTimelineParentDay')
        external.pop('todoTimelineDate')
        response = task_views.tasks_collection(self.fixture.request('post', '/api/task-management/tasks', external, user_id='admin-1'))
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(self.fixture.payload(response)['item']['personalWorkOwnerId'], '')

        view = TaskUserView.objects.create(owner_user_id='member-1', name='自己的自定义视图')
        custom = {**payload, 'treeViewId': str(view.pk), 'personalWorkOwnerId': 'member-1'}
        custom.pop('todoTimelineParentDay')
        custom.pop('todoTimelineDate')
        response = task_views.tasks_collection(self.fixture.request('post', '/api/task-management/tasks', custom, user_id='member-1'))
        self.assertEqual(response.status_code, 201, response.content)
        item = self.fixture.payload(response)['item']
        self.assertEqual(item['personalWorkOwnerId'], '')
        self.assertIn(item['id'], self.queue()['todoTaskIds'])

        response = task_views.task_item(self.fixture.request('patch', '/api/task-management/tasks/' + item['id'], {
            'version': item['version'], 'content': '更新外部任务', 'assigneeUserIds': ['member-1'],
            'personalWorkOwnerId': 'member-1', 'personal_work_owner_id': 'member-1',
        }, user_id='member-1'), int(item['id']))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.fixture.payload(response)['item']['personalWorkOwnerId'], '')
        self.assertIn(item['id'], self.queue()['todoTaskIds'])

    def test_copy_birth_uses_destination_and_reference_keeps_original_source(self):
        task = self.task(assignee_user_id='member-1')
        TaskTreeNode.objects.create(task=task, tree_scope='company')
        day = date.today()
        def act(action):
            todo_daily.ensure_current('member-1')
            _, state = todo_timeline.state_for_date('member-1', day)
            result = todo_node_actions(self.fixture.request('post', '/api/task-management/test', {
                'effectiveDate': day.isoformat(), **state.revision, 'action': action,
                'sources': [{'kind': 'task', 'id': str(task.pk), 'incomingEntry': True}], 'target': {'kind': 'day'},
            }, user_id='member-1', include_write_context=False))
            self.assertEqual(result.status_code, 200, result.content)
            return self.fixture.payload(result)
        act('reference')
        task.refresh_from_db()
        self.assertEqual(task.personal_work_owner_id, '')
        copied = act('copy')['tasks'][0]
        self.assertEqual(copied['personalWorkOwnerId'], 'member-1')
        self.assertNotEqual(copied['id'], str(task.pk))
        request = self.fixture.request('post', '/api/task-management/test', {}, user_id='member-1')
        new_id = task_views._independent_task_copy(TaskItem.objects.get(pk=copied['id']), request, [])
        self.assertEqual(TaskItem.objects.get(pk=new_id).personal_work_owner_id, '')

    def test_reassigned_external_task_cannot_be_renamed_through_stale_timeline_reference(self):
        task = self.task(origin_scope='person', origin_user_id='other-1', assignee_user_id='member-1')
        identity = TaskTodoCategory.objects.create(owner_user_id='member-1', name='旧引用')
        day = date.today()
        categories, state = todo_timeline.state_for_date('member-1', day)
        row = next(row for row in categories if row.pk == identity.pk)
        row.content_task_id, row.display_type = task.pk, 'task'
        todo_timeline.save_state('member-1', day, categories, state, 'member-1')
        task.assignee_user_id = 'other-1'
        task.save(update_fields=['assignee_user_id'])
        _, state = todo_timeline.state_for_date('member-1', day)
        response = task_views.todo_category_item(self.fixture.request('patch', '/api/task-management/test', {
            'effectiveDate': day.isoformat(), **state.revision, 'name': '不应写入', 'taskVersion': task.version,
        }, user_id='member-1', include_write_context=False), identity.pk)
        self.assertEqual(response.status_code, 404, response.content)
        task.refresh_from_db()
        self.assertEqual(task.content, '来源测试')

    def test_migration_uses_creation_evidence_before_current_location(self):
        local = self.task(origin_scope='person', origin_user_id='member-1')
        external = self.task(origin_scope='person', origin_user_id='member-1')
        custom = self.task(origin_scope='person', origin_user_id='member-1')
        converted = self.task(origin_scope='person', origin_user_id='member-1')
        for task in [local, external, custom]:
            TaskTreeNode.objects.create(task=task, tree_scope='person', tree_user_id='other-1')
        for task, location in [(local, {'treeScope': 'person', 'treeUserId': 'member-1', 'treeViewId': ''}),
            (external, {'treeScope': 'company'}), (custom, {'treeKey': 'person:member-1:view:123'})]:
            TaskHistoryLog.objects.create(target_type='task', target_id=str(task.pk), action='created', details={'location': location})
        TaskHistoryLog.objects.create(target_type='task', target_id=str(converted.pk), action='created', details={'effectiveDate': '2026-10-12'})
        old_content = list(TaskItem.objects.values('id', 'content', 'assignee_user_id', 'version'))
        old_nodes = list(TaskTreeNode.objects.values())
        migration = import_module('task_management_api.migrations.0051_personal_work_creation_source')
        migration.backfill_creation_source(apps, SimpleNamespace(connection=connection))
        for task, owner in [(local, 'member-1'), (external, ''), (custom, ''), (converted, 'member-1')]:
            task.refresh_from_db()
            self.assertEqual(task.personal_work_owner_id, owner)
        self.assertEqual(old_content, list(TaskItem.objects.values('id', 'content', 'assignee_user_id', 'version')))
        self.assertEqual(old_nodes, list(TaskTreeNode.objects.values()))
