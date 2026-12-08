from datetime import date, timedelta
from unittest.mock import patch

from django.test import TestCase

from . import task_views, todo_daily, tests as helpers
from .models import TaskItem, TaskTreeNode, TaskUserView
from .task_permissions import task_belongs_to_personal_work


class PersonalMemoTests(TestCase):
    def setUp(self):
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.day = date(2026, 10, 13)
        clock = patch('django.utils.timezone.localdate', return_value=self.day)
        clock.start()
        self.addCleanup(clock.stop)

    def request(self, method, path, payload=None, user='member-1'):
        return self.fixture.request(method, '/api/task-management/' + path, payload, user_id=user)

    def workspace(self, user='member-1'):
        response = task_views.workspace(self.request('get', 'workspace?view=personal_work', user=user))
        self.assertEqual(response.status_code, 200, response.content)
        return self.fixture.payload(response)

    def create(self, view_id, title, **fields):
        response = task_views.tasks_collection(self.request('post', 'tasks', {
            'content': title, 'originScope': 'person', 'treeScope': 'person',
            'treeUserId': 'member-1', 'treeViewId': str(view_id),
            'recipients': [{'type': 'employee', 'id': 'member-1'}],
            **fields,
        }))
        self.assertEqual(response.status_code, 201, response.content)
        return self.fixture.payload(response)

    def test_independent_tree_and_date_rollover_preserve_nodes(self):
        first = self.workspace()
        memo_id = first['memoViewId']
        root = next(row for row in first['projectionRoots'] if row['id'] == 'scope-root:memo')
        self.assertEqual(root['treeViewId'], memo_id)
        self.assertTrue(root['canCreateTask'])
        label = self.create(memo_id, '长久保留', displayType='label')
        child = self.create(memo_id, '备忘任务', parentNodeId=label['node']['id'],
                            startDate=self.day.isoformat(), estimatedCompletionDate=self.day.isoformat(),
                            assigneeUserIds=['member-1'])
        task = TaskItem.objects.get(pk=child['task']['id'])
        self.assertEqual(task.source_view_id, int(memo_id))
        self.assertFalse(task_belongs_to_personal_work(task, 'member-1'))
        before = list(TaskTreeNode.objects.filter(tree_view_id=memo_id).values())
        with patch('django.utils.timezone.localdate', return_value=self.day + timedelta(days=2)):
            todo_daily.ensure_current('member-1')
            after = self.workspace()
        self.assertEqual(before, list(TaskTreeNode.objects.filter(tree_view_id=memo_id).values()))
        self.assertEqual(after['memoViewId'], memo_id)
        self.assertNotIn(str(task.pk), after['todoTaskIds'])
        self.assertEqual({row['id'] for row in after['nodes'] if row['projectionRootId'] == 'scope-root:memo'},
                         {label['node']['id'], child['node']['id']})
        self.assertEqual(TaskUserView.objects.filter(owner_user_id='member-1', key='memo').count(), 1)

    def test_memo_is_not_a_bottom_tab_and_other_users_cannot_read_or_write_its_tree(self):
        memo_id = self.workspace()['memoViewId']
        self.create(memo_id, '私有备忘', displayType='label')
        views = task_views.user_views(self.request('get', 'views'))
        self.assertNotIn('memo', {row['key'] for row in self.fixture.payload(views)['items']})
        other = self.workspace('other-1')
        self.assertNotEqual(other['memoViewId'], memo_id)
        self.assertFalse(any(row['treeViewId'] == memo_id for row in other['nodes']))
        response = task_views.workspace(self.request('get', f'workspace?view=person&treeViewId={memo_id}', user='other-1'))
        self.assertEqual(response.status_code, 404)
        response = task_views.tasks_collection(self.request('post', 'tasks', {
            'content': '越权', 'displayType': 'label', 'originScope': 'person',
            'treeScope': 'person', 'treeUserId': 'member-1', 'treeViewId': memo_id,
        }, user='other-1'))
        self.assertEqual(response.status_code, 403, response.content)

    def test_memo_uses_ordinary_move_rename_and_remove(self):
        memo_id = self.workspace()['memoViewId']
        parent = self.create(memo_id, '父标签', displayType='label')
        child = self.create(memo_id, '子任务')
        node_id = int(child['node']['id'])
        response = task_views.task_node_move(self.request('post', f'task-nodes/{node_id}/move', {
            'parentNodeId': parent['node']['id'], 'version': child['node']['version'],
            'treeScope': 'person', 'treeUserId': 'member-1', 'treeViewId': memo_id,
        }), node_id)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(TaskTreeNode.objects.get(pk=node_id).parent_node_id, int(parent['node']['id']))
        task_id = int(child['task']['id'])
        response = task_views.task_item(self.request('patch', f'tasks/{task_id}', {'content': '已改名'}), task_id)
        self.assertEqual(response.status_code, 200, response.content)
        reference = task_views.task_nodes_collection(self.request('post', 'task-nodes', {
            'taskId': str(task_id), 'sourceNodeId': str(node_id), 'treeScope': 'person',
            'sourceNodeVersion': TaskTreeNode.objects.get(pk=node_id).version,
            'sourceTreeKey': f'person:member-1:view:{memo_id}',
            'treeUserId': 'member-1', 'treeViewId': memo_id,
        }))
        self.assertEqual(reference.status_code, 201, reference.content)
        reference_id = int(self.fixture.payload(reference)['node']['id'])
        response = task_views.task_node_item(self.request('delete', f'task-nodes/{reference_id}', {
            'version': TaskTreeNode.objects.get(pk=reference_id).version,
        }), reference_id)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(TaskItem.objects.get(pk=task_id).is_deleted)
        response = task_views.task_item(self.request('delete', f'tasks/{task_id}'), task_id)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(TaskItem.objects.get(pk=task_id).is_deleted)
