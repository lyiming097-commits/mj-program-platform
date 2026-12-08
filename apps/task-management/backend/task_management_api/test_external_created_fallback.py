from datetime import date
from types import SimpleNamespace

from django.test import TestCase

from . import task_views, todo_timeline
from .models import TaskItem, TaskTodoCategory, TaskTodoTimelineVersion, TaskTreeNode
from .personal_master_tree import fallback_role
from . import test_personal_master_tree as master_tests
from .todo_node_actions import todo_node_actions


class ExternalCreatedFallbackTests(TestCase):
    owner = master_tests.PersonalMasterTreeTests.owner
    setUp = master_tests.PersonalMasterTreeTests.setUp
    task = master_tests.PersonalMasterTreeTests.task
    read = master_tests.PersonalMasterTreeTests.read
    state = master_tests.PersonalMasterTreeTests.state
    day = date(2026, 11, 3)

    def own_task(self, name='外部自己创建', responsible=''):
        return self.task(name, self.owner, responsible)

    def action(self, action, sources, **extra):
        return todo_node_actions(self.fixture.request('post', '/todo-timeline/nodes/actions',
            {'action': action, 'sources': sources, 'effectiveDate': self.day.isoformat(),
             'fullTree': True, **self.state()[1].revision, **extra}, user_id=self.owner))

    def task_source(self, task):
        return {'kind': 'task', 'id': str(task.pk)}

    def add_reference(self, task):
        rows, state = self.state()
        row = TaskTodoCategory.objects.create(owner_user_id=self.owner, name=task.content)
        row.content_task_id, row.display_type, row.is_original = task.pk, 'task', False
        rows.append(row)
        todo_timeline.save_state(self.owner, self.day, rows, state, self.owner)
        return row

    def test_origin_role_uses_personal_creation_not_current_assignee_or_movable_source_node(self):
        task = self.own_task()
        for scope in ('company', 'department', 'person'):
            for responsible in ('', self.owner, 'other-1'):
                task.source_scope, task.assignee_user_id = scope, responsible
                with self.subTest(scope=scope, responsible=responsible):
                    self.assertEqual(fallback_role(task, self.owner), 'external-created')
        task.personal_work_owner_id = self.owner
        self.assertEqual(fallback_role(task, self.owner), '')
        task.is_deleted = True
        self.assertEqual(fallback_role(task, self.owner), '')
        task.is_deleted, task.is_task = False, False
        self.assertEqual(fallback_role(task, self.owner), '')
        # Memo provenance is excluded before the role is assigned.
        memo = SimpleNamespace(is_deleted=False, is_task=True, source_view_id=1,
                               source_view=SimpleNamespace(key='memo'))
        self.assertEqual(fallback_role(memo, self.owner), '')

    def test_both_fallbacks_are_deduplicated_pinned_and_do_not_change_source(self):
        tasks = [self.own_task('无人负责'), self.own_task('自己负责', self.owner),
                 self.own_task('他人负责', 'other-1')]
        received = self.task('收到的任务')
        private = self.own_task('在个人工作里创建', self.owner)
        private.personal_work_owner_id = self.owner
        private.save(update_fields=['personal_work_owner_id'])
        before_tasks, before_nodes = list(TaskItem.objects.values()), list(TaskTreeNode.objects.values())
        self.read()
        rows, state = self.state()
        external = next(row for row in rows if row.default_role == 'external-created')
        incoming = next(row for row in rows if row.default_role == 'incoming')
        self.assertEqual(external.name, '其他视图（我创建的）')
        self.assertLess(external.sort_order, incoming.sort_order)
        for task in tasks:
            self.assertEqual(state.placements[task.pk]['categoryId'], external.pk)
        self.assertEqual(state.placements[received.pk]['categoryId'], incoming.pk)
        self.assertIsNone(state.placements[private.pk]['categoryId'])
        before = list(TaskTodoTimelineVersion.objects.values())
        self.read()
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before)
        self.assertEqual(list(TaskItem.objects.values()), before_tasks)
        self.assertEqual(list(TaskTreeNode.objects.values()), before_nodes)

    def test_last_remove_and_batch_remove_restore_references_without_deleting_tasks(self):
        task = self.own_task()
        self.read()
        before_tasks, before_nodes = list(TaskItem.objects.values()), list(TaskTreeNode.objects.values())
        # Global delete from this position must be rejected even for its creator.
        response = task_views.task_item(self.fixture.request('delete', '/tasks/' + str(task.pk),
            {'version': task.version, 'todoPosition': {**self.task_source(task),
             'effectiveDate': self.day.isoformat()}}, user_id=self.owner), task.pk)
        self.assertEqual(response.status_code, 403, response.content)
        self.assertEqual(self.fixture.payload(response)['code'], 'TASK_REFERENCE_DELETE_FORBIDDEN')
        response = self.action('remove', [self.task_source(task)])
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(self.state()[1].placements[task.pk].get('hidden'))
        ref = self.add_reference(task)
        response = self.action('delete-selection', [self.task_source(task), {'kind': 'category', 'id': str(ref.pk)}])
        self.assertEqual(response.status_code, 200, response.content)
        rows, state = self.state()
        self.assertFalse(state.placements[task.pk].get('hidden'))
        self.assertEqual(len(rows), 1)
        self.assertEqual(state.placements[task.pk]['categoryId'], rows[0].pk)
        self.assertEqual(list(TaskItem.objects.values()), before_tasks)
        self.assertEqual(list(TaskTreeNode.objects.values()), before_nodes)

    def test_other_live_reference_suppresses_fallback_until_it_too_is_removed(self):
        task = self.own_task()
        self.read()
        ref = self.add_reference(task)
        response = self.action('remove', [self.task_source(task)])
        self.assertEqual(response.status_code, 200, response.content)
        self.read()
        rows, state = self.state()
        self.assertEqual([row.pk for row in rows], [ref.pk], 'empty generated label disappears')
        self.assertTrue(state.placements[task.pk]['hidden'])
        response = self.action('remove', [{'kind': 'category', 'id': str(ref.pk)}])
        self.assertEqual(response.status_code, 200, response.content)
        rows, state = self.state()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].default_role, 'external-created')
        self.assertFalse(state.placements[task.pk].get('hidden'))

    def test_existing_arrangements_and_renamed_fallback_are_kept(self):
        arranged, retained = self.own_task('已整理'), self.own_task('保留')
        self.read()
        rows, state = self.state()
        inbox = rows[0]
        inbox.name = '自己的外来收纳'
        todo_timeline.set_parent({row.pk: row for row in rows}, state, ('task', arranged.pk), ('day', None))
        todo_timeline.save_state(self.owner, self.day, rows, state, self.owner)
        new = self.own_task('新来的')
        self.read()
        rows, state = self.state()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].name, '自己的外来收纳')
        self.assertIsNone(state.placements[arranged.pk]['categoryId'])
        self.assertEqual(state.placements[new.pk]['categoryId'], inbox.pk)
        response = self.action('delete', [{'kind': 'category', 'id': str(inbox.pk)}])
        self.assertEqual(response.status_code, 200, response.content)
        self.read()
        self.assertEqual(self.state()[0], [], 'deleting label lifts children instead of collecting them again')
        for task in (arranged, retained, new):
            self.assertIsNone(self.state()[1].placements[task.pk].get('categoryId'))

    def test_hidden_legacy_reference_restores_but_revoked_or_deleted_source_does_not(self):
        task = self.own_task()
        self.read()
        rows, state = self.state()
        state.placements[task.pk] = {'hidden': True}
        todo_timeline.save_state(self.owner, self.day, rows, state, self.owner)
        self.read()
        self.assertFalse(self.state()[1].placements[task.pk].get('hidden'))
        rows, state = self.state()
        state.placements[task.pk] = {'hidden': True}
        todo_timeline.save_state(self.owner, self.day, rows, state, self.owner)
        self.grant.delete()
        self.read()
        self.assertEqual(self.state()[0], [])
        self.assertTrue(self.state()[1].placements[task.pk]['hidden'])
        task.is_deleted = True
        task.save(update_fields=['is_deleted'])
        self.read()
        self.assertEqual(self.state()[0], [])

    def test_stale_remove_leaves_live_positions_and_source_unchanged(self):
        task = self.own_task()
        self.read()
        before = list(TaskTodoTimelineVersion.objects.values())
        response = self.action('remove', [self.task_source(task)], baseVersion=0)
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before)
        task.refresh_from_db()
        self.assertFalse(task.is_deleted)
