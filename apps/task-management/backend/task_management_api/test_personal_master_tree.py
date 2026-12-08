from datetime import date
from unittest.mock import patch

from django.test import TestCase

from . import task_views, todo_timeline, tests as helpers
from .models import TaskItem, TaskTodoCategory, TaskTreeNode, TaskCompanyTreePermission, TaskTodoTimelineVersion


class IncomingFallbackOrderTests(TestCase):
    owner = 'inbox-order-owner'
    day = date(2026, 11, 3)

    def setUp(self):
        self.version = TaskTodoTimelineVersion.objects.create(owner_user_id=self.owner,
            effective_date='0001-01-01', categories=[
                {'id': '1', 'name': '改过名的收纳', 'defaultRole': 'incoming', 'sortOrder': -1},
                {'id': '2', 'name': '他人交办我的', 'sortOrder': 50},
                {'id': '3', 'name': '收纳下级', 'parentId': '1', 'sortOrder': 10000},
                {'id': '4', 'name': '普通下级', 'parentId': '2', 'sortOrder': 40},
            ], task_placements={'10': {'inDay': True, 'sortOrder': 80},
                                '11': {'sortOrder': 90},
                                '12': {'hidden': True, 'sortOrder': 1000000}})

    def test_old_order_is_normalized_read_only_and_new_siblings_stay_before_inbox(self):
        rows, state = todo_timeline.state_for_date(self.owner, self.day)
        by_id = {row.pk: row for row in rows}
        self.assertEqual(by_id[1].sort_order, 91)
        self.assertEqual(by_id[2].sort_order, 50, 'same name without role is ordinary')
        self.version.refresh_from_db()
        self.assertEqual(self.version.categories[0]['sortOrder'], -1, 'read does not write')
        state.placements[13] = {'inDay': True, 'sortOrder': 200}
        saved = todo_timeline.save_state(self.owner, self.day, rows, state, self.owner)
        self.assertEqual(next(row for row in saved['categories'] if row['id'] == '1')['sortOrder'], 201)
        self.assertEqual(state.placements[13]['sortOrder'], 200)

    def test_nested_inbox_stays_under_its_parent_and_ignores_other_branches(self):
        rows, state = todo_timeline.state_for_date(self.owner, self.day)
        by_id = {row.pk: row for row in rows}
        todo_timeline.set_parent(by_id, state, ('category', 1), ('category', 2))
        todo_timeline.save_state(self.owner, self.day, rows, state, self.owner)
        rows, state = todo_timeline.state_for_date(self.owner, self.day)
        inbox = next(row for row in rows if row.pk == 1)
        self.assertEqual(inbox.parent_id, 2)
        self.assertEqual(inbox.sort_order, 41)
        self.assertEqual(state.placements[10]['sortOrder'], 80)

    def test_relative_move_uses_pinned_order_before_persisting(self):
        rows, state = todo_timeline.state_for_date(self.owner, self.day)
        state.placements[13] = {'inDay': True, 'sortOrder': 70}
        todo_timeline.move_nodes(rows, state, [('task', 13)], ('category', 1), 'before')
        todo_timeline.save_state(self.owner, self.day, rows, state, self.owner)
        by_id = {row.pk: row for row in rows}
        self.assertLess(state.placements[10]['sortOrder'], state.placements[13]['sortOrder'])
        self.assertLess(state.placements[13]['sortOrder'], by_id[1].sort_order)
        self.assertIsNone(by_id[1].parent_id)
        self.assertEqual(by_id[3].parent_id, 1)


class PersonalMasterTreeTests(TestCase):
    owner = 'member-1'

    def setUp(self):
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        clock = patch('django.utils.timezone.localdate', return_value=date(2026, 11, 3))
        clock.start()
        self.addCleanup(clock.stop)
        self.grant = TaskCompanyTreePermission.objects.create(scope_type='employee',
            target_id=self.owner, permission_level='view')

    def task(self, title, creator='other-1', responsible='member-1'):
        task = self.fixture.make_task(title, origin_user_id=creator, assignee_user_id=responsible)
        task.source_scope = 'company'
        task.save(update_fields=['source_scope'])
        self.fixture.place_task_fixtures(task)
        return task

    def read(self):
        response = task_views.workspace(self.fixture.request('get',
            '/workspace?view=personal_work', user_id=self.owner))
        self.assertEqual(response.status_code, 200, response.content)
        return self.fixture.payload(response)

    def state(self):
        return todo_timeline.state_for_date(self.owner, date(2026, 11, 3))

    def test_union_admitted_once_and_shared_by_calendar_and_collections(self):
        mine = self.task('本人未指定', self.owner, '')
        sent = self.task('本人交给别人', self.owner, 'other-1')
        incoming = self.task('收到交办')
        positions = list(TaskTreeNode.objects.values())
        first = self.read()
        rows, state = self.state()
        inbox = next(row for row in rows if row.default_role == 'incoming')
        self.assertTrue(first['personalMasterTree'])
        self.assertEqual(first['todoTimelineVersions'], first['personalCollectionVersions'])
        self.assertTrue({str(task.pk) for task in (mine, sent, incoming)} <= set(first['todoTaskIds']))
        self.assertEqual(state.placements[incoming.pk]['categoryId'], inbox.pk)
        self.assertTrue(state.placements[mine.pk]['inDay'])
        external = next(row for row in rows if row.default_role == 'external-created')
        self.assertEqual(state.placements[sent.pk]['categoryId'], external.pk)
        self.assertEqual(state.placements[mine.pk]['categoryId'], external.pk)
        before = list(TaskTodoTimelineVersion.objects.values())
        self.read()
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before)
        self.assertEqual(TaskItem.objects.count(), 3)
        self.assertEqual(list(TaskTreeNode.objects.values()), positions)

    def test_renamed_inbox_reused_without_pulling_back_arranged_tasks(self):
        one = self.task('交办一')
        retained = self.task('继续留在收纳中')
        self.read()
        rows, state = self.state()
        inbox = rows[0]
        inbox.name = '我自己改的收纳名称'
        todo_timeline.set_parent({row.pk: row for row in rows}, state, ('task', one.pk), ('day', None))
        todo_timeline.save_state(self.owner, date(2026, 11, 3), rows, state, self.owner)
        two = self.task('交办二')
        self.read()
        rows, state = self.state()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].name, '我自己改的收纳名称')
        self.assertIsNone(state.placements[one.pk]['categoryId'])
        self.assertEqual(state.placements[two.pk]['categoryId'], inbox.pk)

    def test_hidden_or_explicitly_referenced_tasks_are_not_reinserted(self):
        task = self.task('已整理引用')
        label = TaskTodoCategory.objects.create(owner_user_id=self.owner, name='引用位置')
        TaskTodoTimelineVersion.objects.create(owner_user_id=self.owner, effective_date='0001-01-01',
            categories=[{'id': str(label.pk), 'name': task.content, 'contentTaskId': str(task.pk),
                         'displayType': 'task', 'isOriginal': False}],
            task_placements={str(task.pk): {'hidden': True}}, assignments={})
        self.read()
        rows, state = self.state()
        self.assertEqual(len(rows), 1)
        self.assertTrue(state.placements[task.pk]['hidden'])
        self.assertEqual(rows[0].content_task_id, task.pk)

    def test_content_permission_revocation_hides_without_destroying_arrangement(self):
        task = self.task('我创建但无负责人', self.owner, '')
        self.read()
        before = list(TaskTodoTimelineVersion.objects.values())
        self.grant.delete()
        response = self.read()
        self.assertNotIn(str(task.pk), {row['id'] for row in response['tasks']})
        self.assertNotIn(str(task.pk), {row['taskId'] for row in response['todoTimelineVersions'][0]['taskPlacements']})
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before)

    def test_external_creator_owned_task_can_be_rearranged_without_source_management(self):
        task = self.task('外部创建', self.owner, '')
        response = self.read()
        version = response['todoTimelineVersions'][0]
        create = task_views.todo_categories_collection(self.fixture.request('post', '/todo-categories',
            {'name': '自己整理', 'effectiveDate': '2026-11-03', 'baseEffectiveDate': version['effectiveDate'],
             'baseVersion': version['version']}, user_id=self.owner))
        self.assertEqual(create.status_code, 201, create.content)
        label_id = self.fixture.payload(create)['item']['id']
        rows, state = self.state()
        move = task_views.todo_timeline_nodes_move(self.fixture.request('post', '/todo-timeline/nodes/move',
            {'effectiveDate': '2026-11-03', **state.revision, 'fullTree': True,
             'sources': [{'kind': 'task', 'id': str(task.pk)}],
             'target': {'kind': 'category', 'id': label_id}, 'placement': 'inside'}, user_id=self.owner))
        self.assertEqual(move.status_code, 200, move.content)
        self.read()
        self.assertEqual(self.state()[1].placements[task.pk]['categoryId'], int(label_id))
        self.assertEqual(TaskTreeNode.objects.get(task=task).tree_scope, 'company')

    def test_last_reference_returns_immediately_and_empty_inbox_is_removed(self):
        task = self.task('交办位置')
        self.read()
        rows, state = self.state()
        inbox_id = rows[0].pk
        from .todo_node_actions import todo_node_actions
        remove = todo_node_actions(self.fixture.request('post', '/todo-timeline/nodes/actions',
            {'action': 'remove', 'sources': [{'kind': 'task', 'id': str(task.pk)}],
             'effectiveDate': '2026-11-03', 'fullTree': True, **state.revision}, user_id=self.owner))
        self.assertEqual(remove.status_code, 200, remove.content)
        payload = self.fixture.payload(remove)
        fallback = next(row for row in payload['timelineVersion']['taskPlacements'] if row['taskId'] == str(task.pk))
        self.assertFalse(fallback.get('hidden', False))
        self.assertEqual(fallback['categoryId'], str(inbox_id))
        self.read()
        self.assertFalse(self.state()[1].placements[task.pk].get('hidden', False))
        delete = todo_node_actions(self.fixture.request('post', '/todo-timeline/nodes/actions',
            {'action': 'delete', 'sources': [{'kind': 'category', 'id': str(inbox_id)}],
             'effectiveDate': '2026-11-03', 'fullTree': True, **self.state()[1].revision}, user_id=self.owner))
        self.assertEqual(delete.status_code, 200, delete.content)
        self.read()
        self.assertEqual(self.state()[0], [])
        second = self.task('后来交办')
        self.read()
        rows, state = self.state()
        self.assertEqual(len(rows), 1)
        self.assertNotEqual(rows[0].pk, inbox_id)
        self.assertEqual(state.placements[second.pk]['categoryId'], rows[0].pk)
        self.assertFalse(state.placements[task.pk].get('hidden', False))
        self.assertIsNone(state.placements[task.pk].get('categoryId'), 'deleting the label promotes children; they still have positions')

    def test_moving_last_task_out_removes_only_generated_empty_label(self):
        task = self.task('待整理')
        first = self.read()
        rows, state = self.state()
        inbox_id = rows[0].pk
        response = task_views.todo_timeline_nodes_move(self.fixture.request('post', '/todo-timeline/nodes/move',
            {'effectiveDate': '2026-11-03', **state.revision, 'fullTree': True,
             'sources': [{'kind': 'task', 'id': str(task.pk)}], 'target': {'kind': 'day'}}, user_id=self.owner))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertNotIn(str(inbox_id), {row['id'] for row in self.fixture.payload(response)['timelineVersion']['categories']})
        self.read()
        self.assertEqual(self.state()[0], [])
        self.assertIsNone(self.state()[1].placements[task.pk]['categoryId'])

    def test_removing_one_reference_keeps_other_without_fallback(self):
        from .todo_node_actions import todo_node_actions
        task = self.task('两处引用')
        self.read()
        rows, state = self.state()
        reference = TaskTodoCategory.objects.create(owner_user_id=self.owner, name=task.content)
        reference.content_task_id, reference.display_type, reference.is_original = task.pk, 'task', False
        rows.append(reference)
        todo_timeline.save_state(self.owner, date(2026, 11, 3), rows, state, self.owner)
        response = todo_node_actions(self.fixture.request('post', '/todo-timeline/nodes/actions',
            {'action': 'remove', 'effectiveDate': '2026-11-03', **self.state()[1].revision,
             'sources': [{'kind': 'task', 'id': str(task.pk)}]}, user_id=self.owner))
        self.assertEqual(response.status_code, 200, response.content)
        self.read()
        rows, state = self.state()
        self.assertTrue(state.placements[task.pk]['hidden'])
        self.assertEqual([row.pk for row in rows], [reference.pk])

    def test_reassignment_and_global_deletion_do_not_restore_hidden_incoming(self):
        task = self.task('已改派')
        self.read()
        rows, state = self.state()
        state.placements[task.pk] = {'hidden': True}
        todo_timeline.save_state(self.owner, date(2026, 11, 3), rows, state, self.owner)
        task.assignee_user_id = 'other-1'
        task.save(update_fields=['assignee_user_id'])
        self.read()
        self.assertTrue(self.state()[1].placements[task.pk]['hidden'])
        task.is_deleted = True
        task.save(update_fields=['is_deleted'])
        self.read()
        self.assertEqual(self.state()[0], [])

    def test_one_time_initialization_preserves_children_and_is_not_repeated(self):
        from django.core.management import call_command
        from io import StringIO
        first = self.task('已安排的交办')
        second = self.task('交办子任务')
        own = self.task('自己的下级', self.owner, self.owner)
        self.read()
        rows, state = self.state()
        state.placements[first.pk] = {'inDay': True}
        state.placements[second.pk] = {'parentTaskId': first.pk}
        state.placements[own.pk] = {'parentTaskId': second.pk}
        for task in (first, second, own):
            state.pop(task.pk, None)
        todo_timeline.save_state(self.owner, date(2026, 11, 3), rows, state, self.owner)
        before_tasks, before_nodes = list(TaskItem.objects.values()), list(TaskTreeNode.objects.values())
        before_versions = list(TaskTodoTimelineVersion.objects.values())
        call_command('initialize_personal_incoming', stdout=StringIO())
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before_versions, 'preview is read-only')
        call_command('initialize_personal_incoming', apply=True, stdout=StringIO())
        rows, state = self.state()
        inbox = next(row for row in rows if row.default_role == 'incoming')
        self.assertEqual(state.placements[first.pk]['categoryId'], inbox.pk)
        self.assertEqual(state.placements[second.pk]['parentTaskId'], first.pk)
        self.assertEqual(state.placements[own.pk]['parentTaskId'], second.pk)
        self.assertEqual(list(TaskItem.objects.values()), before_tasks)
        self.assertEqual(list(TaskTreeNode.objects.values()), before_nodes)
        todo_timeline.set_parent({row.pk: row for row in rows}, state, ('task', first.pk), ('day', None))
        todo_timeline.save_state(self.owner, date(2026, 11, 3), rows, state, self.owner)
        after = list(TaskTodoTimelineVersion.objects.values())
        call_command('initialize_personal_incoming', apply=True, stdout=StringIO())
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), after)

    def test_move_keeps_readable_carried_child_but_rejects_unrelated_guessed_id_and_stale_revision(self):
        parent = self.task('相关父任务', self.owner, self.owner)
        child = self.task('携带子任务', 'other-1', 'other-1')
        unrelated = self.task('无关任务', 'other-1', 'other-1')
        self.read()
        rows, state = self.state()
        state.placements[child.pk] = {'parentTaskId': parent.pk, 'sortOrder': 1}
        todo_timeline.save_state(self.owner, date(2026, 11, 3), rows, state, self.owner)
        result = self.read()
        self.assertIn(str(child.pk), result['todoTaskIds'])
        self.assertNotIn(str(unrelated.pk), result['todoTaskIds'])
        revision = self.state()[1].revision
        before = list(TaskTreeNode.objects.values())
        def move(pk):
            return task_views.todo_timeline_nodes_move(self.fixture.request('post', '/todo-timeline/nodes/move',
                {'effectiveDate': '2026-11-03', **revision, 'fullTree': True,
                 'dayTaskIds': [str(parent.pk), str(child.pk)],
                 'sources': [{'kind': 'task', 'id': str(pk)}],
                 'target': {'kind': 'day'}, 'placement': 'inside'}, user_id=self.owner))
        denied = move(unrelated.pk)
        self.assertEqual(denied.status_code, 404)
        moved = move(parent.pk)
        self.assertEqual(moved.status_code, 200, moved.content)
        payload = self.fixture.payload(moved)
        self.assertNotIn(str(child.pk), payload['staleDayTaskIds'])
        placement = next(row for row in payload['placementChanges'] if row['taskId'] == str(child.pk))
        self.assertEqual(placement['parentTaskId'], str(parent.pk))
        self.assertEqual(move(parent.pk).status_code, 409)
        self.assertEqual(list(TaskTreeNode.objects.values()), before)

    def test_other_users_structure_and_revision_conflict_are_untouched(self):
        from .models import TaskWorkspace
        from .personal_master_tree import reconcile_master_tree
        task = self.task('新交办')
        other = TaskTodoTimelineVersion.objects.create(owner_user_id='other-1', effective_date='0001-01-01',
            categories=[], assignments={}, task_placements={})
        saved = dict(TaskTodoTimelineVersion.objects.get(pk=other.pk).__dict__)
        workspace = TaskWorkspace.objects.first()
        with self.assertRaisesRegex(Exception, '数据已更新'):
            reconcile_master_tree(self.owner, [task], workspace_id=workspace.pk, revision=-1)
        self.assertFalse(TaskTodoCategory.objects.filter(owner_user_id=self.owner).exists())
        self.read()
        other.refresh_from_db()
        for key in ('categories', 'assignments', 'task_placements', 'version'):
            self.assertEqual(getattr(other, key), saved[key])
