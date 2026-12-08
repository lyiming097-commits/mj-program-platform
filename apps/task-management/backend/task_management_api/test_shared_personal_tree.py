from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

from django.db import IntegrityError, transaction
from django.test import TestCase, SimpleTestCase

from . import todo_timeline, todo_daily, todo_structure, tests as helpers
from .models import TaskItem, TaskTreeNode, TaskTodoCategory, TaskTodoTimelineVersion, TaskTodoTimelineCursor
from .todo_node_actions import todo_node_actions
from .migrations._shared_tree_merge import merge_versions


class SharedPersonalTreeTests(TestCase):
    day = date(2026, 10, 20)
    owner = 'member-1'

    def setUp(self):
        clock = patch('django.utils.timezone.localdate', return_value=self.day)
        clock.start()
        self.addCleanup(clock.stop)
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.task = self.fixture.make_task('A', origin_user_id=self.owner, personal_work_owner_id=self.owner)
        self.task.start_date = self.day
        self.task.save()
        self.node = TaskTreeNode.objects.create(task=self.task, tree_scope='company')
        self.label = TaskTodoCategory.objects.create(owner_user_id=self.owner, name='独立标签')
        todo_daily.ensure_current(self.owner)

    def state(self, day=None):
        return todo_timeline.state_for_date(self.owner, day or self.day)

    def act(self, action, sources, **extra):
        payload = dict(action=action, effectiveDate=self.day.isoformat(), sources=sources,
                       fullTree=True, **self.state()[1].revision, **extra)
        return todo_node_actions(self.fixture.request('post', '/todo-timeline/nodes/actions', payload,
            user_id=self.owner, include_write_context=action in {'convert', 'delete-selection'}))

    def test_all_dates_share_structure_and_revision(self):
        categories, state = self.state()
        stale = dict(state.revision)
        categories[0].name = '新标题'
        state.placements[self.task.pk] = {'categoryId': self.label.pk, 'sortOrder': 4}
        saved = todo_timeline.save_state(self.owner, date(2026, 10, 10), categories, state, self.owner)
        for day in [date(2026, 10, 1), self.day, date(2027, 1, 1)]:
            rows, shared = self.state(day)
            self.assertEqual(rows[0].name, '新标题')
            self.assertEqual(shared.placements[self.task.pk]['categoryId'], self.label.pk)
            self.assertEqual(shared.revision['baseVersion'], saved['version'])
            with self.assertRaisesRegex(Exception, '结构已发生变化'):
                todo_timeline.check_revision(shared, stale, required=True)
        self.assertTrue(saved['sharedTree'])
        self.assertEqual(TaskTodoTimelineVersion.objects.filter(is_archived=False).count(), 1)

    def test_legacy_user_without_opt_in_does_not_write_daily_structure(self):
        before = list(TaskTodoTimelineVersion.objects.values())
        ids = list(TaskTodoCategory.objects.values())
        for day in [date(2026, 10, 21), date(2027, 1, 1)]:
            # One storage-mode check, then the legacy collection and cursor.
            with self.assertNumQueries(3):
                todo_daily.ensure_current(self.owner, today=day)
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before)
        self.assertEqual(list(TaskTodoCategory.objects.values()), ids)
        self.assertFalse(TaskTodoTimelineCursor.objects.exists())

    def test_database_cannot_create_second_active_collection(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            TaskTodoTimelineVersion.objects.create(owner_user_id=self.owner, effective_date=todo_timeline.BASELINE_DATE)

    def test_full_tree_allows_orphan_label_conversion_and_new_task_is_original(self):
        response = self.act('convert', [{'kind': 'category', 'id': str(self.label.pk)}], displayType='task')
        self.assertEqual(response.status_code, 200, response.content)
        row = self.state(date(2026, 10, 1))[0][0]
        task = TaskItem.objects.get(pk=row.content_task_id)
        self.assertTrue(row.is_original)
        self.assertEqual(task.original_todo_category_id, row.pk)
        self.assertEqual(task.start_date, self.day)
        self.assertIsNone(task.estimated_completion_date)
        self.assertEqual(self.state(date(2027, 1, 1))[0][0].content_task_id, task.pk)

    def test_convert_original_detaches_every_reference_and_keeps_children(self):
        copied = self.act('reference', [{'kind': 'task', 'id': str(self.task.pk)}], target={'kind': 'day'})
        self.assertEqual(copied.status_code, 200, copied.content)
        ref = self.fixture.payload(copied)['roots'][0]
        rows, state = self.state()
        rows[0].parent_task_id = self.task.pk
        state.placements[self.task.pk] = {'inDay': True, 'sortOrder': 0}
        todo_timeline.save_state(self.owner, self.day, rows, state, self.owner)
        response = self.act('convert', [{'kind': 'task', 'id': str(self.task.pk)}], displayType='label')
        self.assertEqual(response.status_code, 200, response.content)
        rows, state = self.state()
        self.assertFalse(any(getattr(r, 'content_task_id', None) == self.task.pk for r in rows))
        self.assertNotIn(self.task.pk, state.placements)
        self.assertIsNotNone(next(r for r in rows if r.pk == self.label.pk).parent_id)
        self.task.refresh_from_db()
        self.assertTrue(self.task.is_deleted)
        self.assertEqual([todo_timeline.category_payload(r) for r in rows],
                         [todo_timeline.category_payload(r) for r in self.state(date(2026, 10, 1))[0]])
        response = self.act('convert', [ref], displayType='task')
        self.assertEqual(response.status_code, 200, response.content)
        linked = [r for r in self.state()[0] if r.content_task_id]
        self.assertEqual(len(linked), 1)
        self.assertNotEqual(linked[0].content_task_id, self.task.pk)
        self.assertTrue(linked[0].is_original)

    def test_carry_is_descendants_then_parent_path_without_siblings_or_date_gate(self):
        parent, active, future, sibling = [self.fixture.make_task(name, personal_work_owner_id=self.owner)
                                         for name in ['父', '命中', '未来下级', '兄弟']]
        future.start_date = date(2030, 1, 1)
        future.save()
        rows, state = self.state()
        state.placements.update({parent.pk: {'inDay': True}, active.pk: {'parentTaskId': parent.pk},
                                 future.pk: {'parentTaskId': active.pk}, sibling.pk: {'parentTaskId': parent.pk}})
        rows[0].parent_task_id = future.pk
        tasks = {t.pk: t for t in [parent, active, future, sibling]}
        visible, _ = todo_daily.branch_refs(rows, state, tasks, set(tasks), lambda t: t.pk == active.pk, day=self.day)
        self.assertEqual(visible, {('task', t.pk) for t in [parent, active, future]} | {('category', self.label.pk)})
        full = todo_structure.projected_parents(rows, state, tasks, set(tasks), self.day, self.owner, full_tree=True)
        self.assertIn(('task', sibling.pk), full)

    def test_full_tree_does_not_authorize_another_users_label(self):
        foreign = TaskTodoCategory.objects.create(owner_user_id='other-user', name='不可修改')
        response = self.act('convert', [{'kind': 'category', 'id': str(foreign.pk)}], displayType='task')
        self.assertEqual(response.status_code, 404)

    def test_historical_node_actions_require_a_plan_position_not_a_long_change_event(self):
        self.task.assignee_user_id = self.owner
        self.task.start_date = date(2026, 10, 1)
        self.task.planning_horizon = 'long'
        self.task.planning_horizon_changed_at = datetime(2026, 10, 20, 4, tzinfo=timezone.utc)
        self.task.save()
        rows, state = self.state()
        state.placements[self.task.pk] = {'inDay': True, 'sortOrder': 0}
        todo_timeline.save_state(self.owner, self.day, rows, state, self.owner)
        def convert():
            with patch('django.utils.timezone.localdate', return_value=date(2026, 10, 21)):
                return todo_node_actions(self.fixture.request('post', '/todo-timeline/nodes/actions', {
                    'action': 'convert', 'displayType': 'label', 'effectiveDate': self.day.isoformat(),
                    'sources': [{'kind': 'task', 'id': str(self.task.pk)}],
                    'fullTree': False, 'dayTaskIds': [str(self.task.pk)], **self.state()[1].revision,
                }, user_id=self.owner))

        response = convert()
        self.assertEqual(response.status_code, 409, response.content)
        self.task.refresh_from_db()
        self.assertFalse(self.task.is_deleted)
        self.task.estimated_completion_date = self.day
        self.task.save()
        response = convert()
        self.assertEqual(response.status_code, 200, response.content)
        self.task.refresh_from_db()
        self.assertTrue(self.task.is_deleted)

    def test_unassigned_creation_exception_keeps_carried_paths_and_full_tree(self):
        tasks = [self.fixture.make_task(name, origin_user_id=self.owner,
                 personal_work_owner_id=self.owner, assignee_user_id=self.owner if name == '命中' else '')
                 for name in ['父', '命中', '下级', '兄弟']]
        parent, active, child, sibling = tasks
        for task in tasks:
            task.created_at = datetime(2026, 10, 19, 4, tzinfo=timezone.utc)
            task.start_date = self.day
        rows, state = self.state()
        state.placements.update({parent.pk: {'inDay': True}, active.pk: {'parentTaskId': parent.pk},
                                 child.pk: {'parentTaskId': active.pk}, sibling.pk: {'parentTaskId': parent.pk}})
        content = {task.pk: task for task in tasks}
        projected = todo_structure.projected_parents([], state, content, set(content), self.day, self.owner)
        self.assertEqual(set(projected), {('task', task.pk) for task in [parent, active, child]})
        full = todo_structure.projected_parents([], state, content, set(content), self.day, self.owner, full_tree=True)
        self.assertEqual(set(full), {('task', task.pk) for task in tasks})


class SharedTreeMigrationTests(SimpleTestCase):
    def version(self, day, categories, placements=None, pk=1):
        return SimpleNamespace(pk=pk, effective_date=date.fromisoformat(day), categories=categories,
            task_placements=placements or {}, assignments={},
            updated_at=datetime.fromisoformat(day).replace(tzinfo=timezone.utc))

    def test_merge_rollovers_retains_explicit_references_and_same_named_labels(self):
        tasks = {'1': SimpleNamespace(original_todo_category_id=None)}
        original = self.version('2026-10-19', [
            {'id': '10', 'name': '同名'}, {'id': '11', 'name': '同名'},
            {'id': '12', 'name': 'A引用', 'contentTaskId': '1', 'displayType': 'task', 'isOriginal': False},
        ], {'1': {'inDay': True, 'categoryId': 10, 'sortOrder': 0}})
        rolled = self.version('2026-10-20', [
            {'id': '20', 'name': 'A', 'contentTaskId': '1', 'displayType': 'task', 'isOriginal': True,
             'parentId': '10', 'rolledFromDate': '2026-10-19'},
            {'id': '21', 'name': 'A引用', 'contentTaskId': '1', 'displayType': 'task', 'isOriginal': False,
             'rolledFromDate': '2026-10-19'},
        ], {'1': {'hidden': True}}, pk=2)
        categories, placements = merge_versions([original, rolled], tasks)
        self.assertEqual({row['id'] for row in categories}, {'10', '11', '12'})
        self.assertEqual(placements['1']['categoryId'], 10)
        self.assertFalse(placements['1'].get('hidden'))

    def test_merge_conflicting_parent_snapshots_breaks_cycle_without_losing_nodes(self):
        first = self.version('2026-10-19', [{'id': '1', 'name': 'A', 'parentId': '2'}])
        last = self.version('2026-10-20', [{'id': '2', 'name': 'B', 'parentId': '1'}], pk=2)
        rows, _ = merge_versions([first, last], {})
        self.assertEqual(len(rows), 2)
        self.assertTrue(any(not row['parentId'] for row in rows))
