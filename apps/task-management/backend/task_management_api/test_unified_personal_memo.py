from datetime import timedelta
from unittest.mock import patch

from django.db import connection
from django.test.utils import CaptureQueriesContext

from . import task_views, todo_timeline
from .models import TaskItem, TaskTodoTimelineVersion, TaskTreeNode
from .task_identity import is_original_todo_position
from .test_personal_memo import PersonalMemoTests
from .todo_node_actions import todo_node_actions


class UnifiedPersonalMemoTests(PersonalMemoTests):
    """Keep legacy API tests, plus the opt-in shared-tree storage contract."""

    def unified(self, user='member-1'):
        response = task_views.workspace(self.request('get',
            'workspace?view=personal_work&unifiedPersonalTree=1', user=user))
        self.assertEqual(response.status_code, 200, response.content)
        return self.fixture.payload(response)

    def state(self, user='member-1'):
        return todo_timeline.state_for_date(user, self.day)

    def test_initialized_read_needs_no_write_lock_or_business_writes(self):
        from .personal_memo import ensure_shared_memo
        self.adopt()
        request = self.request('get', 'workspace?view=personal_work&unifiedPersonalTree=1')
        with CaptureQueriesContext(connection) as queries, patch.object(
            task_views, '_lock_todo_category_template', wraps=task_views._lock_todo_category_template,
        ) as lock:
            ensure_shared_memo(request)
        lock.assert_not_called()
        self.assertLessEqual(len(queries), 2)
        self.assertTrue(all(row['sql'].lstrip().upper().startswith('SELECT') for row in queries))

    def test_initial_empty_memo_advances_workspace_revision_once(self):
        before = self.workspace()['revision']
        after = self.unified()['revision']
        self.assertGreater(int(after), int(before))
        self.assertEqual(self.unified()['revision'], after)

    def adopt(self):
        view = self.workspace()['memoViewId']
        label = self.create(view, '备忘标签', displayType='label')
        task = self.create(view, '原本体任务', parentNodeId=label['node']['id'],
            startDate=self.day.isoformat(), estimatedCompletionDate=(self.day + timedelta(days=3)).isoformat(),
            assigneeUserIds=['member-1'])
        child = self.create(view, '任务下的标签', displayType='label', parentNodeId=task['node']['id'])
        original = TaskItem.objects.get(pk=task['task']['id'])
        before = {key: getattr(original, key) for key in (
            'pk', 'content', 'source_scope', 'source_view_id', 'source_user_id',
            'personal_work_owner_id', 'start_date', 'estimated_completion_date', 'original_node_id')}
        count = TaskItem.objects.count()
        result = self.unified()
        rows, state = self.state()
        by_old = {str(getattr(row, 'legacy_memo_node_id', '')): row for row in rows}
        root = next(row for row in rows if getattr(row, 'default_role', '') == 'memo')
        original.refresh_from_db()
        self.assertEqual(TaskItem.objects.count(), count)
        self.assertEqual({key: getattr(original, key) for key in before}, before)
        self.assertTrue(result['personalUnifiedTree'])
        self.assertEqual(by_old[label['node']['id']].parent_id, root.pk)
        self.assertEqual(by_old[task['node']['id']].parent_id, by_old[label['node']['id']].pk)
        self.assertEqual(by_old[child['node']['id']].parent_id, by_old[task['node']['id']].pk)
        self.assertEqual(TaskTreeNode.objects.filter(tree_view_id=view, is_deleted=True).count(), 3)
        self.assertTrue(state.placements[original.pk]['hidden'])
        row = by_old[task['node']['id']]
        self.assertEqual(original.original_todo_category_id, row.pk)
        self.assertTrue(is_original_todo_position(original, 'member-1', 'category', row.pk, categories=rows))
        self.assertIn(str(original.pk), result['todoTaskIds'])
        return root, by_old[label['node']['id']], row, by_old[child['node']['id']], original, view

    def move(self, sources, target, **extra):
        return task_views.todo_timeline_nodes_move(self.request('post', 'todo-timeline/nodes/move', {
            'effectiveDate': self.day.isoformat(), **self.state()[1].revision, 'fullTree': True,
            'sources': [{'kind': 'category', 'id': str(row.pk)} for row in sources],
            'target': {'kind': 'category', 'id': str(target.pk)} if target else {'kind': 'day'},
            'placement': 'inside', **extra}))

    def test_adoption_is_idempotent_and_late_legacy_nodes_are_added_once(self):
        root, label, task, child, original, view = self.adopt()
        before = list(TaskTodoTimelineVersion.objects.values())
        self.unified()
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before)
        response = self.move([label], None)
        self.assertEqual(response.status_code, 200, response.content)
        late = self.create(view, '旧浏览器稍后新增', displayType='label')
        self.unified()
        rows, _ = self.state()
        self.assertIsNone(next(row for row in rows if row.pk == label.pk).parent_id)
        self.assertEqual(sum(str(getattr(row, 'legacy_memo_node_id', '')) == late['node']['id'] for row in rows), 1)
        before = list(TaskTodoTimelineVersion.objects.values())
        self.unified()
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before)

    def test_move_out_in_and_under_task_preserves_entire_branch(self):
        root, label, task, child, original, _ = self.adopt()
        for sources, target in [([label], None), ([task], root), ([label], task), ([task], None), ([task], root)]:
            response = self.move(sources, target)
            self.assertEqual(response.status_code, 200, response.content)
            self.unified()
            rows, _ = self.state()
            by_id = {row.pk: row for row in rows}
            self.assertEqual(by_id[sources[0].pk].parent_id, target.pk if target else None)
            self.assertEqual(by_id[child.pk].parent_id, task.pk)
        original.refresh_from_db()
        self.assertEqual(original.start_date, self.day)
        self.assertFalse(original.is_deleted)

    def test_multiple_roots_move_together_and_stale_or_cyclic_write_rolls_back(self):
        root, label, task, child, _, _ = self.adopt()
        response = self.move([task, child], None)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(next(row for row in self.state()[0] if row.pk == child.pk).parent_id, task.pk)
        response = self.move([task, label], root)
        self.assertEqual(response.status_code, 200, response.content)
        for pk in (task.pk, label.pk):
            self.assertEqual(next(row for row in self.state()[0] if row.pk == pk).parent_id, root.pk)
        before = list(TaskTodoTimelineVersion.objects.values())
        response = self.move([task], child)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before)
        response = self.move([task], label, baseVersion=0)
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before)

    def test_fixed_memo_cannot_be_moved_renamed_deleted_or_converted(self):
        root, label, _, _, _, _ = self.adopt()
        response = self.move([root], label)
        self.assertEqual(response.status_code, 400, response.content)
        response = self.move([label], root, placement='before')
        self.assertEqual(response.status_code, 400, response.content)
        for method in ('patch', 'delete'):
            response = task_views.todo_category_item(self.request(method, f'todo-categories/{root.pk}', {
                'effectiveDate': self.day.isoformat(), **self.state()[1].revision, 'name': '非法改名'}), root.pk)
            self.assertEqual(response.status_code, 400, response.content)
        response = todo_node_actions(self.request('post', 'todo-timeline/nodes/actions', {
            'effectiveDate': self.day.isoformat(), **self.state()[1].revision,
            'action': 'delete', 'sources': [{'kind': 'category', 'id': str(root.pk)}]}))
        self.assertEqual(response.status_code, 400, response.content)

    def test_other_user_cannot_move_or_read_our_adopted_nodes(self):
        _, label, _, _, original, _ = self.adopt()
        result = self.unified('other-1')
        self.assertNotIn(str(original.pk), [row['id'] for row in result['tasks']])
        response = task_views.todo_timeline_nodes_move(self.request('post', 'todo-timeline/nodes/move', {
            'effectiveDate': self.day.isoformat(), **self.state('other-1')[1].revision, 'fullTree': True,
            'sources': [{'kind': 'category', 'id': str(label.pk)}], 'target': {'kind': 'day'}}, user='other-1'))
        self.assertEqual(response.status_code, 404, response.content)

    def test_adoption_transaction_rolls_back_without_archiving_content_on_failure(self):
        view = self.workspace()['memoViewId']
        row = self.create(view, '事务标签', displayType='label')
        with patch('task_management_api.todo_timeline.validate_structure', side_effect=RuntimeError('test rollback')):
            with self.assertRaises(RuntimeError):
                self.unified()
        self.assertFalse(TaskTreeNode.objects.get(pk=row['node']['id']).is_deleted)
        self.assertFalse(any(getattr(row, 'default_role', '') == 'memo' for row in self.state()[0]))

    def test_explicit_reference_keeps_identity_without_automatic_memo_intake(self):
        root, _, original_row, _, task, view = self.adopt()
        # A legacy client can still create a new explicit reference; adoption
        # preserves that occurrence without duplicating its content.
        reference = TaskTreeNode.objects.create(task=task, tree_scope='person', tree_user_id='member-1',
            tree_view_id=view, display_type='task')
        self.unified()
        rows, _ = self.state()
        row = next(row for row in rows if str(getattr(row, 'legacy_memo_node_id', '')) == str(reference.pk))
        self.assertFalse(row.is_original)
        self.assertFalse(is_original_todo_position(task, 'member-1', 'category', row.pk, categories=rows))
        self.assertTrue(is_original_todo_position(task, 'member-1', 'category', original_row.pk, categories=rows))
        incoming = self.fixture.make_task('外部交办', origin_user_id='other-1', assignee_user_id='member-1')
        self.fixture.place_task_fixtures(incoming)
        result = self.unified()
        rows, state = self.state()
        self.assertFalse(any(getattr(row, 'default_role', '') == 'incoming' for row in rows))
        self.assertNotIn(incoming.pk, state.placements)
        self.assertNotIn(str(incoming.pk), result['todoTaskIds'])
        # Manually arranging a reference still works. Removing it does not
        # recreate an automatic intake branch in this otherwise manual memo.
        state.placements[incoming.pk] = {'categoryId': root.pk, 'sortOrder': 10, 'isOriginal': False}
        todo_timeline.save_state('member-1', self.day, rows, state, 'member-1')
        result = self.unified()
        self.assertIn(str(incoming.pk), result['todoTaskIds'])
        rows, state = self.state()
        response = todo_node_actions(self.request('post', 'todo-timeline/nodes/actions', {
            'effectiveDate': self.day.isoformat(), **state.revision, 'fullTree': True,
            'action': 'remove', 'sources': [{'kind': 'task', 'id': str(incoming.pk)}]}))
        self.assertEqual(response.status_code, 200, response.content)
        rows, state = self.state()
        self.assertTrue(state.placements[incoming.pk].get('hidden'))
        self.assertFalse(any(getattr(row, 'default_role', '') == 'incoming' for row in rows))
        self.assertNotIn(str(incoming.pk), self.unified()['todoTaskIds'])
        self.assertFalse(TaskItem.objects.get(pk=incoming.pk).is_deleted)

    def test_unassigned_and_delegated_external_work_is_not_automatically_collected(self):
        self.unified()
        tasks = []
        for assignee in ('', 'other-1', 'member-1'):
            task = self.fixture.make_task('外部创建', origin_user_id='member-1', assignee_user_id=assignee)
            task.created_by_user_id = 'member-1'
            task.personal_work_owner_id = ''
            task.save(update_fields=['created_by_user_id', 'personal_work_owner_id'])
            self.fixture.place_task_fixtures(task)
            tasks.append(task)
        before = list(TaskTreeNode.objects.filter(task__in=tasks).values())
        result = self.unified()
        rows, state = self.state()
        self.assertFalse(any(getattr(row, 'default_role', '') in {'incoming', 'external-created'} for row in rows))
        self.assertTrue(all(task.pk not in state.placements for task in tasks))
        self.assertTrue(all(str(task.pk) not in result['todoTaskIds'] for task in tasks))
        self.assertEqual(list(TaskTreeNode.objects.filter(task__in=tasks).values()), before)

    def test_migrated_task_conversion_preserves_descendants_and_dissolves_references(self):
        root, _, row, child, task, view = self.adopt()
        reference = TaskTreeNode.objects.create(task=task, tree_scope='person', tree_user_id='member-1',
            tree_view_id=view, display_type='task')
        self.unified()
        response = todo_node_actions(self.request('post', 'todo-timeline/nodes/actions', {
            'effectiveDate': self.day.isoformat(), **self.state()[1].revision, 'fullTree': True,
            'action': 'convert', 'displayType': 'label', 'sources': [{'kind': 'category', 'id': str(row.pk)}]}))
        self.assertEqual(response.status_code, 200, response.content)
        rows, _ = self.state()
        converted = next(item for item in rows if item.pk == row.pk)
        linked = next(item for item in rows if str(getattr(item, 'legacy_memo_node_id', '')) == str(reference.pk))
        self.assertFalse(converted.content_task_id)
        self.assertFalse(linked.content_task_id)
        self.assertEqual(next(item for item in rows if item.pk == child.pk).parent_id, row.pk)
        self.assertTrue(any(item.pk == root.pk for item in rows))

    def test_adopted_memo_task_assignee_uses_normal_membership_but_is_never_original(self):
        from .task_permissions import task_belongs_to_personal_work
        _, _, row, _, task, _ = self.adopt()
        task.assignees.all().delete()
        task.assignee_user_id = 'other-1'
        task.save(update_fields=['assignee_user_id'])
        self.assertTrue(task_belongs_to_personal_work(task, 'member-1'))
        self.assertTrue(task_belongs_to_personal_work(task, 'other-1'))
        self.assertFalse(task_belongs_to_personal_work(task, 'stranger'))
        self.assertFalse(is_original_todo_position(task, 'other-1', 'category', row.pk))

    def test_unrelated_readable_legacy_reference_is_retained_without_granting_source_permission(self):
        from .models import TaskCompanyTreePermission
        view = self.workspace()['memoViewId']
        task = self.fixture.make_task('手工引用的外部任务', origin_user_id='other-1', assignee_user_id='other-1')
        task.source_scope = 'company'
        task.save(update_fields=['source_scope'])
        self.fixture.place_task_fixtures(task)
        grant = TaskCompanyTreePermission.objects.create(scope_type='employee', target_id='member-1', permission_level='view')
        old = TaskTreeNode.objects.create(task=task, tree_scope='person', tree_user_id='member-1', tree_view_id=view)
        result = self.unified()
        self.assertIn(str(task.pk), result['todoTaskIds'])
        rows, _ = self.state()
        row = next(item for item in rows if str(getattr(item, 'legacy_memo_node_id', '')) == str(old.pk))
        response = self.move([row], None)
        self.assertEqual(response.status_code, 200, response.content)
        grant.delete()
        result = self.unified()
        self.assertNotIn(str(task.pk), result['todoTaskIds'])
        self.assertNotIn(str(task.pk), [item['id'] for item in result['tasks']])
        response = self.move([row], None)
        self.assertEqual(response.status_code, 404, response.content)
