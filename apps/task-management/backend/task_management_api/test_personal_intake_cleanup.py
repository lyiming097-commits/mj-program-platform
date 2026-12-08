from datetime import date
from unittest.mock import patch

from django.test import TestCase

from . import task_views, todo_timeline, tests as helpers
from .models import TaskCompanyTreePermission, TaskHistoryLog, TaskItem, TaskTodoCategory, TaskTodoTimelineVersion, TaskTreeNode, TaskUserView
from .personal_master_tree import reconcile_master_tree


class PersonalIntakeCleanupTests(TestCase):
    owner = 'member-1'
    day = date(2026, 11, 12)

    def setUp(self):
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        clock = patch('django.utils.timezone.localdate', return_value=self.day)
        clock.start()
        self.addCleanup(clock.stop)
        TaskCompanyTreePermission.objects.create(scope_type='employee', target_id=self.owner, permission_level='view')
        todo_timeline.ensure_baseline(self.owner)
        self.rows, self.state = todo_timeline.state_for_date(self.owner, self.day)
        self.memo = self.label('备忘录', role='memo')
        self.inbox = self.label('改过名的收纳', parent=self.memo, role='incoming')
        self.external = self.label('其他视图（我创建的）', parent=self.memo, role='external-created')

    def label(self, name, *, parent=None, role=''):
        row = TaskTodoCategory.objects.create(owner_user_id=self.owner, name=name)
        row.parent_id = parent.pk if parent else None
        row.default_role = role
        self.rows.append(row)
        return row

    def task(self, title, *, creator='other-1', assignee='member-1', local=False):
        task = self.fixture.make_task(title, origin_user_id=creator, assignee_user_id=assignee)
        task.created_by_user_id = creator
        task.personal_work_owner_id = self.owner if local else ''
        task.source_scope = 'company'
        task.save(update_fields=['created_by_user_id', 'personal_work_owner_id', 'source_scope'])
        self.fixture.place_task_fixtures(task)
        return task

    def place(self, task, parent, **extra):
        self.state.placements[task.pk] = {'categoryId': parent.pk, 'inDay': True,
                                         'sortOrder': len(self.state.placements), **extra}
        self.state[task.pk] = parent.pk

    def save(self):
        return todo_timeline.save_state(self.owner, self.day, self.rows, self.state, self.owner)

    def read(self):
        response = task_views.workspace(self.fixture.request('get',
            '/workspace?view=personal_work&unifiedPersonalTree=1&dailyArrangements=1', user_id=self.owner))
        self.assertEqual(response.status_code, 200, response.content)
        return self.fixture.payload(response)

    def test_retirement_preserves_manual_work_sources_and_recoverable_snapshot(self):
        automatic = [self.task('外来自动'), self.task('本人未分配', creator=self.owner, assignee=''),
                     self.task('本人交给别人', creator=self.owner, assignee='other-1')]
        for task in automatic:
            self.place(task, self.inbox if task.created_by_user_id != self.owner else self.external)
        explicit = self.task('明确手工引用')
        self.place(explicit, self.inbox, isOriginal=False)
        local = self.task('本地任务', creator=self.owner, local=True)
        self.place(local, self.inbox)
        branch = self.task('带手写下级的外部任务')
        self.place(branch, self.inbox)
        note = self.label('任务下面手工笔记')
        note.parent_task_id = branch.pk
        label = self.label('手工标签', parent=self.inbox)
        same_name = self.label('他人交办我的', parent=self.memo)
        reference = self.label('手工引用节点', parent=self.external)
        reference.display_type, reference.content_task_id, reference.is_original = 'task', explicit.pk, False
        manual = self.task('有手工移动记录')
        self.place(manual, self.inbox)
        TaskHistoryLog.objects.create(target_type='task', target_id=str(manual.pk),
            node_id=f'timeline:task:{manual.pk}', action='timeline_move',
            summary='个人工作 · 全部任务', details={'ownerUserId': self.owner})
        self.save()
        original = TaskTodoTimelineVersion.objects.get(owner_user_id=self.owner, date_only=False, is_archived=False)
        before_tasks, before_nodes = list(TaskItem.objects.values()), list(TaskTreeNode.objects.values())
        self.read()
        rows, state = todo_timeline.state_for_date(self.owner, self.day)
        by_id = {row.pk: row for row in rows}
        self.assertNotIn(self.inbox.pk, by_id)
        self.assertNotIn(self.external.pk, by_id)
        self.assertTrue(all(task.pk not in state.placements for task in automatic))
        for task in [explicit, local, branch, manual]:
            self.assertEqual(state.placements[task.pk]['categoryId'], self.memo.pk)
        self.assertEqual(by_id[note.pk].parent_task_id, branch.pk)
        for row in [label, same_name, reference]:
            self.assertEqual(by_id[row.pk].parent_id, self.memo.pk)
        archive = TaskTodoTimelineVersion.objects.get(owner_user_id=self.owner, is_archived=True)
        self.assertEqual(archive.categories, original.categories)
        self.assertEqual(archive.task_placements, original.task_placements)
        self.assertEqual(list(TaskItem.objects.values()), before_tasks)
        self.assertEqual(list(TaskTreeNode.objects.values()), before_nodes)
        versions = list(TaskTodoTimelineVersion.objects.values())
        self.read()
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), versions)

    def test_root_intake_moves_retained_notes_into_memo_not_all_plan(self):
        self.inbox.parent_id = None
        note = self.label('旧根级手工内容', parent=self.inbox)
        self.save()
        self.read()
        rows, _ = todo_timeline.state_for_date(self.owner, self.day)
        self.assertEqual(next(row for row in rows if row.pk == note.pk).parent_id, self.memo.pk)

    def test_legacy_memo_original_without_explicit_position_flag_is_preserved(self):
        task = self.task('旧备忘录本体', creator=self.owner)
        task.source_view = TaskUserView.objects.create(owner_user_id=self.owner, key='memo', name='备忘录')
        task.source_user_id = self.owner
        task.original_todo_category = TaskTodoCategory.objects.create(owner_user_id=self.owner, name=task.content)
        task.save(update_fields=['source_view', 'source_user_id', 'original_todo_category'])
        self.place(task, self.external)
        self.save()
        reconcile_master_tree(self.owner, [task], workspace_id=self.fixture.workspace.pk,
                              revision=self.fixture.workspace.revision)
        rows, state = todo_timeline.state_for_date(self.owner, self.day)
        self.assertNotIn(self.external.pk, {row.pk for row in rows})
        self.assertEqual(state.placements[task.pk]['categoryId'], self.memo.pk)
        self.assertFalse(TaskItem.objects.get(pk=task.pk).is_deleted)

    def test_other_users_and_daily_positions_are_unchanged(self):
        task = self.task('同任务别处位置')
        self.place(task, self.inbox)
        self.save()
        for owner, daily in [(self.owner, True), ('other-owner', False)]:
            rows, state = todo_timeline.state_for_date(owner, self.day, daily=daily)
            state.placements[task.pk] = {'inDay': True, 'sortOrder': 0, 'isOriginal': False}
            todo_timeline.save_state(owner, self.day, rows, state, owner)
        before = list(TaskTodoTimelineVersion.objects.exclude(owner_user_id=self.owner,
            date_only=False).values())
        # Direct reconciliation avoids the intentionally separate daily bootstrap.
        reconcile_master_tree(self.owner, [task], workspace_id=self.fixture.workspace.pk,
                              revision=self.fixture.workspace.revision)
        self.assertEqual(list(TaskTodoTimelineVersion.objects.exclude(owner_user_id=self.owner,
            date_only=False).values()), before)

    def test_failed_cleanup_restores_structure_and_does_not_leave_an_archive(self):
        task = self.task('保留直到事务成功')
        self.place(task, self.inbox)
        self.save()
        before = list(TaskTodoTimelineVersion.objects.values())
        with patch.object(todo_timeline, 'validate_structure', side_effect=RuntimeError('test failure')):
            with self.assertRaises(RuntimeError):
                reconcile_master_tree(self.owner, [task], workspace_id=self.fixture.workspace.pk,
                                      revision=self.fixture.workspace.revision)
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before)

    def test_hidden_positions_are_detached_and_unreadable_ambiguous_content_is_preserved(self):
        task = self.task('无当前可见内容')
        self.place(task, self.inbox)
        hidden = self.task('旧隐藏墓碑')
        self.place(hidden, self.inbox, hidden=True)
        self.save()
        reconcile_master_tree(self.owner, [], workspace_id=self.fixture.workspace.pk,
                              revision=self.fixture.workspace.revision)
        rows, state = todo_timeline.state_for_date(self.owner, self.day)
        self.assertEqual(state.placements[task.pk]['categoryId'], self.memo.pk)
        self.assertIsNone(state.placements[hidden.pk]['categoryId'])
        self.assertTrue(state.placements[hidden.pk]['hidden'])
        todo_timeline.validate_structure(rows, state)
