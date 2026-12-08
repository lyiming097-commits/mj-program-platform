from datetime import date
from unittest.mock import patch

from django.test import TestCase

from . import task_views as api, todo_timeline, todo_structure, tests as helpers
from .models import TaskItem, TaskTreeNode, TaskParticipant, TaskFollow
from .todo_node_actions import todo_node_actions


class LabelDateTests(TestCase):
    today = date(2026, 10, 20)
    owner = 'member-1'

    def setUp(self):
        clock = patch('django.utils.timezone.localdate', return_value=self.today)
        clock.start()
        self.addCleanup(clock.stop)
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        todo_timeline.ensure_baseline(self.owner)

    def state(self):
        return todo_timeline.state_for_date(self.owner, self.today)

    def create(self, day, name='新标签', **extra):
        payload = {'name': name, 'effectiveDate': day.isoformat(), **self.state()[1].revision, **extra}
        response = api.todo_categories_collection(self.fixture.request('post', '/todo-timeline/categories', payload,
            user_id=self.owner))
        self.assertEqual(response.status_code, 201, response.content)
        return self.fixture.payload(response)['item']

    def act(self, action, day, sources, **extra):
        payload = dict(action=action, effectiveDate=day.isoformat(), sources=sources, **self.state()[1].revision, **extra)
        response = todo_node_actions(self.fixture.request('post', '/todo-timeline/nodes/actions', payload,
            user_id=self.owner, include_write_context=action == 'convert'))
        self.assertEqual(response.status_code, 200, response.content)
        return self.fixture.payload(response)

    def visible(self, day, tasks=None):
        rows, state = self.state()
        tasks = tasks or {}
        return todo_structure.projected_parents(rows, state, tasks, set(tasks), day, self.owner)

    def test_create_and_rename_label_keep_selected_date_without_tasks(self):
        selected = date(2026, 10, 22)
        item = self.create(selected)
        ref = ('category', int(item['id']))
        self.assertEqual(item['startDate'], selected.isoformat())
        self.assertNotIn(ref, self.visible(self.today))
        self.assertIn(ref, self.visible(selected))
        self.assertNotIn(ref, self.visible(date(2026, 10, 23)))
        response = api.todo_category_item(self.fixture.request('patch', '/todo-timeline/categories', {
            'name': '改名后', 'effectiveDate': self.today.isoformat(), **self.state()[1].revision}, user_id=self.owner), int(item['id']))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.state()[0][0].start_date, selected)
        self.assertEqual(self.state()[0][0].name, '改名后')

    def test_label_date_keeps_ancestors_but_does_not_activate_future_child(self):
        parent = self.create(date(2026, 10, 19), '父标签')
        child = self.create(self.today, '当天标签', parentId=parent['id'])
        sibling = self.create(date(2026, 10, 19), '无关同级', parentId=parent['id'])
        task = self.fixture.make_task('未来任务', origin_user_id=self.owner, personal_work_owner_id=self.owner,
                                      assignee_user_id=self.owner)
        task.start_date = date(2026, 10, 30)
        task.save()
        rows, state = self.state()
        state.placements[task.pk] = {'categoryId': int(child['id']), 'sortOrder': 0}
        todo_timeline.save_state(self.owner, self.today, rows, state, self.owner)
        expected = {('category', int(row['id'])) for row in [parent, child]}
        self.assertEqual(set(self.visible(self.today, {task.pk: task})), expected)
        self.assertEqual(set(self.visible(task.start_date, {task.pk: task})), expected | {('task', task.pk)})
        self.assertNotIn(('category', int(sibling['id'])), self.visible(task.start_date, {task.pk: task}))

    def test_copy_label_uses_destination_date_and_retains_source_date(self):
        item = self.create(self.today)
        tomorrow = date(2026, 10, 21)
        result = self.act('copy', tomorrow, [{'kind': 'category', 'id': item['id']}],
            target={'kind': 'day'}, sourceDate=self.today.isoformat(), fullTree=True)
        dates = {row.pk: row.start_date for row in self.state()[0]}
        self.assertEqual(dates[int(item['id'])], self.today)
        self.assertEqual(dates[int(result['roots'][0]['id'])], tomorrow)

    def test_conversion_replaces_active_date_and_resets_task_content(self):
        monday = date(2026, 10, 19)
        wednesday = date(2026, 10, 21)
        item = self.create(monday)
        ref = {'kind': 'category', 'id': item['id']}
        self.act('convert', wednesday, [ref], displayType='task', fullTree=True)
        row = self.state()[0][0]
        old_task = TaskItem.objects.get(pk=row.content_task_id)
        self.assertEqual(old_task.task_labels, [])
        self.assertEqual(old_task.planning_horizon, 'short')
        self.assertIsNone(row.start_date)
        self.assertEqual(old_task.start_date, wednesday)
        self.assertEqual(old_task.assignees.get().user_id, self.owner)
        self.assertEqual(old_task.process_records.get().action, 'created')
        self.assertNotIn(('category', row.pk), self.visible(monday, {old_task.pk: old_task}))
        old_task.detail_text = '不应继承'
        old_task.detail_html = '<p>不应继承</p>'
        old_task.estimated_completion_date = date(2026, 10, 30)
        old_task.timeline_history = [{'workflowStage': 'completed', 'endDate': monday.isoformat()}]
        old_task.save()
        TaskParticipant.objects.create(task=old_task, user_id='viewer-1')
        TaskFollow.objects.create(task=old_task, user_id=self.owner)
        self.act('reference', wednesday, [ref], target={'kind': 'day'}, fullTree=True)
        thursday = date(2026, 10, 22)
        self.act('convert', thursday, [ref], displayType='label', fullTree=True)
        rows, state = self.state()
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row.start_date == thursday and row.content_task_id is None for row in rows))
        old_task.refresh_from_db()
        self.assertTrue(old_task.is_deleted)
        self.act('convert', thursday, [ref], displayType='task')
        rows, _ = self.state()
        fresh = TaskItem.objects.get(pk=next(r for r in rows if r.pk == int(item['id'])).content_task_id)
        self.assertNotEqual(fresh.pk, old_task.pk)
        self.assertEqual((fresh.content, fresh.start_date, fresh.workflow_stage), ('新标签', thursday, 'processing'))
        self.assertEqual((fresh.detail_html, fresh.detail_text, fresh.timeline_history), ('', '', []))
        self.assertEqual(fresh.task_labels, [])
        self.assertEqual(fresh.planning_horizon, 'short')
        self.assertIsNone(fresh.estimated_completion_date)
        self.assertFalse(fresh.completion_confirmation_required)
        self.assertFalse(fresh.participants.exists())
        self.assertFalse(fresh.follows.exists())
        self.assertTrue(any(row.content_task_id is None for row in rows))

    def test_normal_tree_promotion_creates_fresh_identity_and_preserves_children(self):
        old = api._new_label_content('只保留标题', ('person', None, self.owner, None), self.owner)
        old.detail_text = '旧详情'
        old.detail_html = '<p>旧详情</p>'
        old.timeline_history = [{'workflowStage': 'completed'}]
        old.save()
        node = TaskTreeNode.objects.create(task=old, display_type='label', tree_scope='person', tree_user_id=self.owner, sort_order=3)
        child = TaskTreeNode.objects.create(task=self.fixture.make_task('保留下级'), parent_node=node,
            tree_scope='person', tree_user_id=self.owner)
        TaskParticipant.objects.create(task=old, user_id='viewer-1')
        TaskFollow.objects.create(task=old, user_id=self.owner)
        response = api.task_node_presentation(self.fixture.request('patch', '/presentation', {
            'nodeVersion': node.version, 'displayType': 'task'}, user_id=self.owner), node.pk)
        self.assertEqual(response.status_code, 200, response.content)
        node.refresh_from_db(); child.refresh_from_db(); old.refresh_from_db()
        self.assertTrue(old.is_deleted)
        self.assertNotEqual(node.task_id, old.pk)
        self.assertEqual((node.sort_order, child.parent_node_id), (3, node.pk))
        fresh = node.task
        self.assertEqual((fresh.content, fresh.start_date, fresh.estimated_completion_date), ('只保留标题', self.today, None))
        self.assertEqual((fresh.detail_text, fresh.detail_html, fresh.timeline_history), ('', '', []))
        self.assertFalse(fresh.participants.exists())
        self.assertFalse(fresh.follows.exists())
        self.assertEqual(fresh.process_records.count(), 1)
