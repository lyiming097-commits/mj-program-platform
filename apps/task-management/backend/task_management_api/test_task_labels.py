from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase

from . import task_views as api, tests as helpers
from .models import TaskItem, TaskTreeNode, TaskHistoryLog
from .migration_test_case import IsolatedMigrationTestCase


class TaskLabelsTests(TestCase):
    def setUp(self):
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.task = self.fixture.make_task('标签任务', origin_scope='person',
            origin_user_id='member-1', assignee_user_id='member-1')
        self.node = TaskTreeNode.objects.create(task=self.task, tree_scope='person', tree_user_id='member-1')
        self.task.refresh_from_db()

    def request(self, method='patch', payload=None, user='member-1'):
        return self.fixture.request(method, f'/tasks/{self.task.pk}', payload, user_id=user)

    def edit(self, labels):
        response = api.task_item(self.request(payload={'taskLabels': labels}), self.task.pk)
        self.task.refresh_from_db()
        return response

    def test_labels_save_clear_audit_and_preserve_task_plan(self):
        before = (self.task.start_date, self.task.estimated_completion_date, self.task.workflow_stage)
        labels = [' 客户 A/B ', '客户 A/B', '研发,验收', '🚀', '<img src=x onerror=alert(1)>', ' ']
        response = self.edit(labels)
        self.assertEqual(response.status_code, 200, response.content)
        self.task.refresh_from_db()
        expected = ['客户 A/B', '研发,验收', '🚀', '<img src=x onerror=alert(1)>']
        self.assertEqual(self.task.task_labels, expected)
        self.assertEqual(self.fixture.payload(response)['item']['taskLabels'], expected)
        self.assertEqual((self.task.start_date, self.task.estimated_completion_date, self.task.workflow_stage), before)
        self.assertTrue(TaskHistoryLog.objects.filter(target_id=self.task.pk, summary__contains='任务标签').exists())
        self.assertEqual(self.edit([]).status_code, 200)
        self.task.refresh_from_db()
        self.assertEqual(self.task.task_labels, [])
        self.assertEqual(self.edit([' 长期 ', '长期', '重点']).status_code, 200)
        self.assertEqual(self.task.task_labels, ['长期', '重点'])
        self.assertEqual(self.edit(['短期', '长期']).status_code, 200)
        self.assertEqual(self.task.task_labels, ['短期', '长期'])

    def test_invalid_payload_is_atomic(self):
        self.edit(['保留'])
        for labels in ('字符串', None, {}, [3], ['正常', {}]):
            with self.subTest(labels=labels):
                version = self.task.version
                response = self.edit(labels)
                self.assertEqual(response.status_code, 400, response.content)
                self.task.refresh_from_db()
                self.assertEqual(self.task.task_labels, ['保留'])
                self.assertEqual(self.task.version, version)

    def test_creator_or_assignee_permissions_and_version_conflicts_still_apply(self):
        denied = api.task_item(self.request(payload={'taskLabels': ['越权']}, user='other-1'), self.task.pk)
        self.assertIn(denied.status_code, (403, 404))
        old = self.request(payload={'taskLabels': ['旧草稿']})
        self.assertEqual(self.edit(['新标签']).status_code, 200)
        conflict = api.task_item(old, self.task.pk)
        self.assertEqual(conflict.status_code, 409, conflict.content)
        self.task.refresh_from_db()
        self.assertEqual(self.task.task_labels, ['新标签'])

    def test_reference_reads_shared_labels_and_hard_copy_is_independent(self):
        reference = TaskTreeNode.objects.create(task=self.task, tree_scope='person', tree_user_id='member-1')
        self.edit(['重点', '等待反馈'])
        reference.refresh_from_db()
        self.assertEqual(reference.task.task_labels, ['重点', '等待反馈'])
        self.task.refresh_from_db()
        copied = TaskItem.objects.get(pk=api._independent_task_copy(self.task, self.request(), []))
        self.assertEqual(copied.task_labels, [])
        copied.task_labels = ['副本独立标签']
        copied.save(update_fields=['task_labels'])
        self.edit(['原任务已改'])
        copied.refresh_from_db()
        self.assertEqual(copied.task_labels, ['副本独立标签'])
        reference.refresh_from_db()
        self.assertEqual(reference.task.task_labels, ['原任务已改'])
        label = api._new_label_content(self.task.content, ('person', None, 'member-1', None), 'member-1')
        self.assertEqual(label.task_labels, [])

    def test_creation_defaults_short_field_and_keeps_free_text_labels(self):
        for values, expected in (({}, []), ({'taskLabels': []}, []),
                ({'taskLabels': ['长期']}, ['长期']),
                ({'taskLabels': ['短期', '长期']}, ['短期', '长期']),
                ({'taskLabels': [' 自定义 ', '自定义', '重要']}, ['自定义', '重要']),
                ({'planningHorizon': 'long', 'taskLabels': ['短期']}, ['短期'])):
            response = api.tasks_collection(self.fixture.request('post', '/tasks', {
                'content': '新任务', 'treeScope': 'person', 'treeUserId': 'member-1',
                'originScope': 'person', 'assigneeUserIds': ['member-1'],
                'recipients': [{'type': 'employee', 'id': 'member-1'}], **values,
            }, user_id='member-1'))
            self.assertEqual(response.status_code, 201, response.content)
            item = self.fixture.payload(response)['item']
            self.assertEqual(item['taskLabels'], expected)
            self.assertEqual(item['planningHorizon'], values.get('planningHorizon', 'short'))
            self.assertEqual(TaskItem.objects.get(pk=item['id']).task_labels, expected)

    def test_horizon_is_shared_by_references_but_copies_start_short_and_stay_independent(self):
        self.assertEqual(self.edit(['长期']).status_code, 200)
        self.assertEqual(self.task.planning_horizon, 'short')
        response = api.task_item(self.request(payload={'planningHorizon': 'long'}), self.task.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.edit([]).status_code, 200)
        self.assertEqual(self.task.planning_horizon, 'long')
        self.assertEqual(self.task.task_labels, [])
        reference = TaskTreeNode.objects.create(task=self.task, tree_scope='person', tree_user_id='member-1')
        copied = TaskItem.objects.get(pk=api._independent_task_copy(self.task, self.request(), []))
        self.assertEqual(reference.task.planning_horizon, 'long')
        self.assertEqual(copied.planning_horizon, 'short')
        copied.planning_horizon = 'long'
        copied.save(update_fields=['planning_horizon'])
        for value in ('', None, ['short', 'long'], 'invalid'):
            response = api.task_item(self.request(payload={'planningHorizon': value}), self.task.pk)
            self.assertEqual(response.status_code, 400, response.content)
        response = api.task_item(self.request(payload={'planningHorizon': 'short'}), self.task.pk)
        self.assertEqual(response.status_code, 200, response.content)
        reference.refresh_from_db()
        self.assertEqual(reference.task.planning_horizon, 'short')
        copied.refresh_from_db()
        self.assertEqual(copied.planning_horizon, 'long')


class TaskLabelsMigrationTests(IsolatedMigrationTestCase):
    def test_existing_horizons_become_labels_but_new_tasks_and_text_nodes_start_empty(self):
        before = [('task_management_api', '0067_task_planning_horizon_auto_applied')]
        after = [('task_management_api', '0068_task_labels')]
        executor = MigrationExecutor(connection)
        executor.migrate(before)
        try:
            OldTask = executor.loader.project_state(before).apps.get_model('task_management_api', 'TaskItem')
            short = OldTask.objects.create(content='原短期', origin_scope='company', planning_horizon='short')
            long = OldTask.objects.create(content='原长期', origin_scope='company', planning_horizon='long')
            label = OldTask.objects.create(content='文本节点', origin_scope='company', is_task=False,
                workflow_stage='', start_date=None, estimated_completion_date=None)
        finally:
            MigrationExecutor(connection).migrate(after)
        MigratedTask = MigrationExecutor(connection).loader.project_state(after).apps.get_model('task_management_api', 'TaskItem')
        self.assertEqual(MigratedTask.objects.get(pk=short.pk).task_labels, ['短期'])
        self.assertEqual(MigratedTask.objects.get(pk=long.pk).task_labels, ['长期'])
        self.assertEqual(MigratedTask.objects.get(pk=label.pk).task_labels, [])
        self.assertEqual(MigratedTask.objects.create(content='新任务', origin_scope='company').task_labels, [])
