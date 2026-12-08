from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.db import connection, connections
from django.test import TestCase, TransactionTestCase

from . import daily_arrangements as daily, todo_timeline, test_daily_arrangements as fixtures
from .models import TaskAssignee, TaskItem, TaskTodoCategory, TaskTodoTimelineCursor, TaskTodoTimelineVersion, TaskWorkspace


class HistoricalRolloverTests(TestCase):
    owner, day = fixtures.DailyArrangementTests.owner, fixtures.DailyArrangementTests.day
    setUp = fixtures.DailyArrangementTests.setUp
    task = fixtures.DailyArrangementTests.task
    state = fixtures.DailyArrangementTests.state
    save = fixtures.DailyArrangementTests.save
    label = fixtures.DailyArrangementTests.label
    position = fixtures.DailyArrangementTests.position

    def test_past_move_waits_for_next_boundary_and_keeps_future_and_collection(self):
        task = self.task('拖回旧日')
        past, tomorrow = self.day - timedelta(days=8), self.day + timedelta(days=1)
        rows, state = self.state(past)
        label = self.label('自己的分支', rows)
        self.position(task, state, category=label)
        self.save(rows, state, past)
        future = tomorrow + timedelta(days=10)
        rows, state = self.state(future)
        self.position(task, state, original=False)
        self.save(rows, state, future)
        future_before = TaskTodoTimelineVersion.objects.get(owner_user_id=self.owner, effective_date=future).task_placements
        collection = TaskTodoTimelineVersion.objects.get(owner_user_id=self.owner, date_only=False)
        before = list(TaskTodoTimelineVersion.objects.values())
        daily.ensure_current(self.owner, today=self.day)
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before)
        task_before = TaskItem.objects.values().get(pk=task.pk)
        daily.ensure_current(self.owner, today=tomorrow)
        self.assertFalse(self.state(past)[1].placements)
        new_rows, new_state = self.state(tomorrow)
        self.assertTrue(new_state.placements[task.pk]['isOriginal'])
        self.assertEqual(new_rows[0].name, label.name)
        self.assertNotEqual(new_rows[0].pk, label.pk)
        self.assertEqual(TaskItem.objects.values().get(pk=task.pk), task_before)
        self.assertEqual(TaskTodoTimelineVersion.objects.get(owner_user_id=self.owner, effective_date=future).task_placements, future_before)
        self.assertEqual(TaskTodoTimelineVersion.objects.get(pk=collection.pk).version, collection.version)
        after = list(TaskTodoTimelineVersion.objects.values())
        daily.ensure_current(self.owner, today=tomorrow)
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), after)

    def test_completed_context_stays_in_past_and_is_only_referenced_in_today(self):
        past, tomorrow = self.day - timedelta(days=5), self.day + timedelta(days=1)
        parent = self.task('已完成父级', terminal=True, end=self.day)
        active = self.task('未完成子级')
        child = self.task('已完成下级', terminal=True, end=self.day)
        sibling = self.task('无关完成兄弟', terminal=True, end=self.day)
        rows, state = self.state(past)
        self.position(parent, state)
        self.position(active, state, parent_task=parent)
        self.position(child, state, parent_task=active)
        self.position(sibling, state, parent_task=parent)
        self.save(rows, state, past)
        daily.ensure_current(self.owner, today=tomorrow)
        self.assertEqual(set(self.state(past)[1].placements), {parent.pk, child.pk, sibling.pk})
        rows, state = self.state(tomorrow)
        self.assertEqual(set(daily.content_map(rows, state).values()), {parent.pk, active.pk, child.pk})
        self.assertTrue(state.placements[active.pk]['isOriginal'])
        self.assertTrue(all(not row.is_original for row in rows if row.content_task_id))
        self.assertTrue(self.state(past)[1].placements[parent.pk]['isOriginal'])

    def test_current_terminal_and_outgoing_tasks_are_not_historical_seeds(self):
        past, tomorrow = self.day - timedelta(days=3), self.day + timedelta(days=1)
        own = self.task('自己负责')
        unassigned = self.task('未分配', assignee='')
        outgoing = self.task('交给别人', assignee='other')
        canonical_outgoing = self.task('关系表交给别人')
        TaskAssignee.objects.create(task=canonical_outgoing, user_id='other')
        canonical_mine = self.task('关系表给自己', assignee='other')
        TaskAssignee.objects.create(task=canonical_mine, user_id=self.owner)
        external = self.task('主动拉入外来', owner='external', assignee='other')
        completed = self.task('已经结束', terminal=True, end=self.day)
        terminated = self.task('已经终止', terminal=True, end=self.day)
        terminated.workflow_stage = 'terminated'
        terminated.save(update_fields=['workflow_stage'])
        rows, state = self.state(past)
        for task in [own, unassigned, outgoing, canonical_outgoing, canonical_mine, external, completed, terminated]:
            self.position(task, state, original=task != external)
        self.save(rows, state, past)
        daily.ensure_current(self.owner, today=tomorrow)
        self.assertEqual(set(self.state(tomorrow)[1].placements), {own.pk, unassigned.pk, canonical_mine.pk, external.pk})
        self.assertEqual(set(self.state(past)[1].placements), {outgoing.pk, canonical_outgoing.pk, completed.pk, terminated.pk})

    def test_multiple_historical_occurrences_append_to_existing_today_without_merging(self):
        task = self.task('同一任务')
        tomorrow = self.day + timedelta(days=1)
        for offset in [-3, -2, 1]:
            day = self.day + timedelta(days=offset)
            rows, state = self.state(day)
            self.position(task, state, original=offset == -3)
            self.save(rows, state, day)
        daily.ensure_current(self.owner, today=tomorrow)
        rows, state = self.state(tomorrow)
        self.assertEqual(list(daily.content_map(rows, state).values()), [task.pk] * 3)
        self.assertEqual(sum(row.is_original for row in rows) + sum(bool(p['isOriginal']) for p in state.placements.values()), 1)
        self.assertEqual(TaskItem.objects.count(), 1)

    def test_history_recovery_counts_against_worker_budget_and_resumes(self):
        tomorrow = self.day + timedelta(days=1)
        tasks = [self.task('较早'), self.task('较近')]
        for offset, task in zip([-4, -2], tasks):
            day = self.day + timedelta(days=offset)
            rows, state = self.state(day)
            self.position(task, state)
            self.save(rows, state, day)
        daily.ensure_current(self.owner, today=tomorrow, max_days=1)
        self.assertEqual(set(self.state(tomorrow)[1].placements), {tasks[0].pk})
        self.assertEqual(TaskTodoTimelineCursor.objects.get(owner_user_id=self.owner).rolled_through, self.day)
        daily.ensure_current(self.owner, today=tomorrow, max_days=1)
        self.assertEqual(set(self.state(tomorrow)[1].placements), {task.pk for task in tasks})
        daily.ensure_current(self.owner, today=tomorrow, max_days=1)
        self.assertEqual(TaskTodoTimelineCursor.objects.get(owner_user_id=self.owner).rolled_through, tomorrow)

    def test_failed_recovery_rolls_back_both_dates_before_retry(self):
        past, tomorrow = self.day - timedelta(days=2), self.day + timedelta(days=1)
        task = self.task('原子补推')
        rows, state = self.state(past)
        self.position(task, state)
        self.save(rows, state, past)
        before = list(TaskTodoTimelineVersion.objects.values())
        save = todo_timeline.save_state

        def failing_save(owner, day, *args):
            if day == tomorrow:
                raise RuntimeError('target failed')
            return save(owner, day, *args)

        with patch.object(todo_timeline, 'save_state', side_effect=failing_save), self.assertRaises(RuntimeError):
            daily.ensure_current(self.owner, today=tomorrow)
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before)
        daily.ensure_current(self.owner, today=tomorrow)
        self.assertEqual(set(self.state(tomorrow)[1].placements), {task.pk})

    def test_hidden_deleted_and_pure_label_history_does_not_block_cursor(self):
        past, tomorrow = self.day - timedelta(days=2), self.day + timedelta(days=1)
        hidden, deleted = self.task('隐藏'), self.task('已删除')
        rows, state = self.state(past)
        self.label('纯标签', rows)
        self.position(hidden, state)
        state.placements[hidden.pk]['hidden'] = True
        self.position(deleted, state)
        deleted.is_deleted = True
        deleted.save(update_fields=['is_deleted'])
        self.save(rows, state, past)
        before = self.state(past)[1].revision
        daily.ensure_current(self.owner, today=tomorrow)
        self.assertEqual(self.state(past)[1].revision, before)
        self.assertFalse(daily.content_map(*self.state(tomorrow)))
        self.assertEqual(TaskTodoTimelineCursor.objects.get(owner_user_id=self.owner).rolled_through, tomorrow)

    def test_category_occurrences_recover_without_touching_archives_or_other_owners(self):
        past, tomorrow = self.day - timedelta(days=3), self.day + timedelta(days=1)
        task = self.task('独立引用位置')
        rows, state = self.state(past)
        reference = self.label(task.content, rows)
        reference.display_type, reference.content_task_id, reference.is_original = 'task', task.pk, False
        self.save(rows, state, past)
        saved = TaskTodoTimelineVersion.objects.get(owner_user_id=self.owner, effective_date=past)
        archive = TaskTodoTimelineVersion.objects.create(owner_user_id=self.owner, effective_date=past,
            date_only=True, is_archived=True, categories=saved.categories, version=9)
        other = TaskTodoTimelineVersion.objects.create(owner_user_id='another-owner', effective_date=past,
            date_only=True, task_placements={str(task.pk): {'inDay': True, 'isOriginal': False}})
        untouched = list(TaskTodoTimelineVersion.objects.filter(pk__in=[archive.pk, other.pk]).values())
        daily.ensure_current(self.owner, today=tomorrow)
        self.assertFalse(daily.content_map(*self.state(past)))
        self.assertEqual(daily.content_map(*self.state(tomorrow)), {('category', reference.pk): task.pk})
        self.assertFalse(self.state(tomorrow)[0][0].is_original)
        self.assertEqual(list(TaskTodoTimelineVersion.objects.filter(pk__in=[archive.pk, other.pk]).values()), untouched)

    def test_legacy_spaced_and_blank_assignees_agree_with_rollover_eligibility(self):
        past, tomorrow = self.day - timedelta(days=3), self.day + timedelta(days=1)
        legacy = self.task('空白兼容列', owner=f' {self.owner} ', assignee=' ')
        canonical = self.task('带空格的负责人', assignee='other')
        TaskAssignee.objects.create(task=canonical, user_id=f' {self.owner} ')
        blank = self.task('空负责人关系', assignee='other')
        TaskAssignee.objects.create(task=blank, user_id=' ')
        outgoing = self.task('带空格创建人仍交办他人', owner=f' {self.owner} ', assignee='other')
        rows, state = self.state(past)
        for task in [legacy, canonical, blank, outgoing]:
            self.position(task, state, original=False)
        self.save(rows, state, past)
        daily.ensure_current(self.owner, today=tomorrow)
        self.assertEqual(set(self.state(tomorrow)[1].placements), {legacy.pk, canonical.pk, blank.pk})
        self.assertEqual(set(self.state(past)[1].placements), {outgoing.pk})


@skipUnless(connection.vendor == 'postgresql', 'PostgreSQL row-lock verification')
class HistoricalRolloverConcurrencyTests(TransactionTestCase):
    def test_two_workers_append_each_historical_position_only_once(self):
        owner, day, today = 'history-parallel', date(2026, 11, 11), date(2026, 11, 12)
        TaskWorkspace.objects.create()
        daily.ensure_current(owner, today=day, enable=True)
        task = TaskItem.objects.create(content='并发历史补推', is_task=True, created_by_user_id=owner,
            personal_work_owner_id=owner, assignee_user_id=owner, workflow_stage='processing')
        days = [day - timedelta(days=4), day - timedelta(days=2), today]
        for index, saved_day in enumerate(days):
            rows, state = todo_timeline.state_for_date(owner, saved_day, daily=True)
            if index == 1:
                row = TaskTodoCategory.objects.create(owner_user_id=owner, name=task.content)
                row.display_type, row.content_task_id, row.is_original = 'task', task.pk, False
                rows.append(row)
            else:
                state.placements[task.pk] = {'inDay': True, 'sortOrder': 0, 'isOriginal': index == 0}
            todo_timeline.save_state(owner, saved_day, rows, state, owner)
        barrier = Barrier(2)

        def advance():
            try:
                barrier.wait(timeout=10)
                daily.ensure_current(owner, today=today)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(advance), pool.submit(advance)]
            for future in futures:
                future.result(timeout=30)
        for saved_day in days[:-1]:
            self.assertFalse(daily.content_map(*todo_timeline.state_for_date(owner, saved_day, daily=True)))
        rows, state = todo_timeline.state_for_date(owner, today, daily=True)
        self.assertEqual(list(daily.content_map(rows, state).values()), [task.pk] * 3)
        self.assertEqual(sum(row.is_original for row in rows)
                         + sum(bool(p['isOriginal']) for p in state.placements.values()), 1)
        self.assertEqual(state.revision['baseVersion'], 3)
        self.assertEqual(TaskTodoTimelineCursor.objects.get(owner_user_id=owner).rolled_through, today)
