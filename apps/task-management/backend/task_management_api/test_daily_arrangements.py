"""Date transitions run the production service with an injected business day."""
from datetime import date, datetime, timedelta, timezone as dt_timezone
from unittest.mock import patch
from tempfile import TemporaryDirectory

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings

from . import daily_arrangements as daily, todo_timeline, todo_daily, task_views, tests as helpers
from .models import TaskItem, TaskAssignee, TaskAttachment, TaskTodoCategory, TaskTodoTimelineVersion, TaskTodoTimelineCursor


class DailyArrangementTests(TestCase):
    day = date(2026, 11, 5)
    owner = "daily-owner"

    def setUp(self):
        self.clock = patch("django.utils.timezone.localdate", return_value=self.day)
        self.clock.start()
        self.addCleanup(self.clock.stop)
        todo_daily.ensure_current(self.owner, today=self.day, enable_daily=True)

    def task(self, title, *, terminal=False, end=None, owner=None, assignee=None):
        owner = owner or self.owner
        return TaskItem.objects.create(content=title, is_task=True,
            created_by_user_id=owner, origin_scope="person", origin_user_id=owner,
            personal_work_owner_id=owner, assignee_user_id=self.owner if assignee is None else assignee,
            workflow_stage="completed" if terminal else "processing",
            ended_at=datetime.combine(end or self.day, datetime.min.time(), dt_timezone.utc) if terminal else None)

    def state(self, day=None):
        return todo_timeline.state_for_date(self.owner, day or self.day, daily=True)

    def save(self, rows, state, day=None):
        todo_timeline.validate_structure(rows, state)
        return todo_timeline.save_state(self.owner, day or self.day, rows, state, self.owner)

    def label(self, name, rows, *, parent=None):
        row = TaskTodoCategory.objects.create(owner_user_id=self.owner, name=name)
        row.parent_id = parent.pk if parent else None
        rows.append(row)
        return row

    def position(self, task, state, *, parent_task=None, category=None, original=True):
        state.placements[task.pk] = {"parentTaskId": parent_task.pk if parent_task else None,
            "categoryId": category.pk if category else None, "sortOrder": len(state.placements),
            "inDay": not parent_task and not category, "isOriginal": original}

    def test_unfinished_original_moves_once_and_terminal_stays(self):
        a, b = self.task("待办"), self.task("已完成", terminal=True)
        rows, state = self.state()
        self.position(a, state)
        self.position(b, state)
        self.save(rows, state)
        daily.ensure_current(self.owner, today=self.day + timedelta(days=1))
        self.assertEqual(set(self.state()[1].placements), {b.pk})
        next_state = self.state(self.day + timedelta(days=1))[1]
        self.assertEqual(set(next_state.placements), {a.pk})
        self.assertTrue(next_state.placements[a.pk]["isOriginal"])
        before = list(TaskTodoTimelineVersion.objects.values())
        daily.ensure_current(self.owner, today=self.day + timedelta(days=1))
        self.assertEqual(before, list(TaskTodoTimelineVersion.objects.values()))
        self.assertEqual(TaskItem.objects.count(), 2)

    def test_outgoing_tasks_stay_on_source_day_without_changing_content_or_collection(self):
        task = self.task("交办出去", assignee="someone-else")
        # The initiator is not the creator, and dates must not override this rule.
        task.origin_user_id = "another-initiator"
        task.start_date = self.day
        task.estimated_completion_date = self.day + timedelta(days=8)
        task.save()
        rows, state = self.state()
        self.position(task, state)
        self.save(rows, state)
        rows, state = todo_timeline.state_for_date(self.owner, self.day)
        self.position(task, state)
        todo_timeline.save_state(self.owner, self.day, rows, state, self.owner)
        collection = TaskTodoTimelineVersion.objects.get(owner_user_id=self.owner, date_only=False)
        collection_before = (collection.categories, collection.task_placements, collection.version)
        task_before = TaskItem.objects.values().get(pk=task.pk)
        source_before = self.state()[1].revision

        daily.ensure_current(self.owner, today=self.day + timedelta(days=3))

        self.assertTrue(self.state()[1].placements[task.pk]["isOriginal"])
        self.assertEqual(self.state()[1].revision, source_before)
        for offset in range(1, 4):
            rows, state = self.state(self.day + timedelta(days=offset))
            self.assertNotIn(task.pk, daily.content_map(rows, state).values())
        self.assertEqual(TaskItem.objects.values().get(pk=task.pk), task_before)
        collection.refresh_from_db()
        self.assertEqual((collection.categories, collection.task_placements, collection.version), collection_before)
        before = list(TaskTodoTimelineVersion.objects.values())
        daily.ensure_current(self.owner, today=self.day + timedelta(days=3))
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before)

    def test_own_unassigned_and_external_references_keep_rolling_without_outgoing_siblings(self):
        own = self.task("自己负责")
        unassigned = self.task("未分配", assignee="")
        incoming = self.task("别人给我", owner="another-creator")
        external = self.task("主动放入的外部引用", owner="another-creator", assignee="someone-else")
        external.origin_user_id = self.owner
        external.save(update_fields=["origin_user_id"])
        outgoing = self.task("我交给别人", assignee="someone-else")
        rows, state = self.state()
        label = self.label("共用标签", rows)
        for task in [own, unassigned, incoming, external, outgoing]:
            self.position(task, state, category=label, original=task in [own, unassigned, outgoing])
        self.save(rows, state)

        tomorrow = self.day + timedelta(days=1)
        daily.ensure_current(self.owner, today=tomorrow)

        target_rows, target = self.state(tomorrow)
        self.assertEqual(set(target.placements), {own.pk, unassigned.pk, incoming.pk, external.pk})
        self.assertEqual(len(target_rows), 1)
        self.assertEqual({p["categoryId"] for p in target.placements.values()}, {target_rows[0].pk})
        self.assertFalse(target.placements[incoming.pk]["isOriginal"])
        self.assertFalse(target.placements[external.pk]["isOriginal"])
        self.assertEqual(set(self.state()[1].placements), {outgoing.pk})

    def test_rollover_uses_canonical_assignees_before_legacy_single_column(self):
        rows, state = self.state()
        expected = set()
        cases = [
            (self.owner, ["someone-else"], False),
            ("someone-else", [self.owner], True),
            ("someone-else", ["someone-else", self.owner], True),
            ("", ["someone-else"], False),
            ("someone-else", [], False),
            ("", [], True),
            (self.owner, [], True),
        ]
        for index, (legacy, assignees, rolls) in enumerate(cases):
            task = self.task(f"负责人兼容 {index}", assignee=legacy)
            TaskAssignee.objects.bulk_create([TaskAssignee(task=task, user_id=uid) for uid in assignees])
            self.position(task, state)
            if rolls:
                expected.add(task.pk)
        self.save(rows, state)
        tasks = daily._tasks_for(rows, state)
        with self.assertNumQueries(0):
            self.assertEqual({task.pk for task in tasks.values()
                              if daily.rollover_seed(task, self.day, self.owner)}, expected)
        tomorrow = self.day + timedelta(days=1)
        daily.ensure_current(self.owner, today=tomorrow)
        self.assertEqual(set(self.state(tomorrow)[1].placements), expected)

    def test_outgoing_category_task_positions_do_not_roll_as_originals_or_references(self):
        rows, state = self.state()
        originals = []
        for original in [True, False]:
            task = self.task(f"标签形态任务 {original}", assignee="someone-else")
            row = self.label(task.content, rows)
            row.content_task_id, row.display_type, row.is_original = task.pk, "task", original
            originals.append((row.pk, task.pk, original))
        self.save(rows, state)
        tomorrow = self.day + timedelta(days=1)
        daily.ensure_current(self.owner, today=tomorrow)
        self.assertFalse(daily.content_map(*self.state(tomorrow)))
        self.assertEqual([(row.pk, row.content_task_id, row.is_original) for row in self.state()[0]], originals)

    def test_outgoing_ancestors_and_descendants_still_carry_but_siblings_do_not(self):
        parent = self.task("交办父任务", assignee="someone-else")
        own = self.task("自己负责的子任务")
        child = self.task("交办下级", assignee="someone-else")
        sibling = self.task("交办兄弟", assignee="someone-else")
        rows, state = self.state()
        self.position(parent, state)
        self.position(own, state, parent_task=parent)
        self.position(child, state, parent_task=own)
        self.position(sibling, state, parent_task=parent)
        note = self.label("下级的说明", rows)
        note.parent_task_id = child.pk
        self.save(rows, state)
        tomorrow = self.day + timedelta(days=1)
        daily.ensure_current(self.owner, today=tomorrow)
        target_rows, target = self.state(tomorrow)
        self.assertEqual(set(target.placements), {parent.pk, own.pk, child.pk})
        self.assertEqual(target.placements[own.pk]["parentTaskId"], parent.pk)
        self.assertEqual(target.placements[child.pk]["parentTaskId"], own.pk)
        self.assertTrue(all(p["isOriginal"] for p in target.placements.values()))
        self.assertEqual([(row.name, row.parent_task_id) for row in target_rows], [(note.name, child.pk)])
        self.assertEqual(set(self.state()[1].placements), {sibling.pk})

    def test_manually_arranged_outgoing_future_position_is_retained_but_does_not_roll(self):
        outgoing = self.task("已经排到后天", assignee="someone-else")
        rows, state = self.state()
        self.position(outgoing, state)
        self.save(rows, state)
        future = self.day + timedelta(days=2)
        rows, state = self.state(future)
        note = self.label("手工安排", rows)
        self.position(outgoing, state, category=note, original=False)
        self.save(rows, state, future)
        before = self.state(future)[1].revision
        daily.ensure_current(self.owner, today=future + timedelta(days=1))
        self.assertEqual(self.state(future)[1].revision, before)
        self.assertEqual(self.state(future)[1].placements[outgoing.pk]["categoryId"], note.pk)
        self.assertFalse(self.state(future)[1].placements[outgoing.pk]["isOriginal"])
        self.assertTrue(self.state()[1].placements[outgoing.pk]["isOriginal"])
        self.assertFalse(daily.content_map(*self.state(future + timedelta(days=1))))

    def test_reassignment_before_rollover_uses_current_owner_and_does_not_rescan_history(self):
        task = self.task("先自己做再交办")
        rows, state = self.state()
        self.position(task, state)
        self.save(rows, state)
        tomorrow = self.day + timedelta(days=1)
        daily.ensure_current(self.owner, today=tomorrow)
        TaskAssignee.objects.create(task=task, user_id="someone-else")
        daily.ensure_current(self.owner, today=tomorrow + timedelta(days=1))
        self.assertIn(task.pk, self.state(tomorrow)[1].placements)
        self.assertFalse(daily.content_map(*self.state(tomorrow + timedelta(days=1))))
        task.assignees.all().delete()
        daily.ensure_current(self.owner, today=tomorrow + timedelta(days=2))
        self.assertNotIn(task.pk, self.state(tomorrow)[1].placements)
        self.assertIn(task.pk, daily.content_map(*self.state(tomorrow + timedelta(days=2))).values())

    def test_bounded_rollover_resumes_from_committed_day(self):
        task = self.task("分批补齐")
        rows, state = self.state()
        self.position(task, state)
        self.save(rows, state)
        target = self.day + timedelta(days=3)
        daily.ensure_current(self.owner, today=target, max_days=1)
        self.assertEqual(TaskTodoTimelineCursor.objects.get(owner_user_id=self.owner).rolled_through,
                         self.day + timedelta(days=1))
        self.assertEqual(set(self.state(self.day + timedelta(days=1))[1].placements), {task.pk})
        daily.ensure_current(self.owner, today=target)
        self.assertEqual(set(self.state(target)[1].placements), {task.pk})
        self.assertFalse(self.state(self.day + timedelta(days=1))[1].placements)
        self.assertEqual(TaskItem.objects.count(), 1)

    def test_failed_day_keeps_prior_committed_progress_and_can_retry(self):
        task = self.task("失败后续传")
        rows, state = self.state()
        self.position(task, state)
        self.save(rows, state)
        transfer = daily.transfer
        calls = 0

        def fail_second(*args, **kwargs):
            nonlocal calls
            calls += 1
            result = transfer(*args, **kwargs)
            if calls == 2:
                raise ValueError("second day failed")
            return result

        with patch.object(daily, 'transfer', side_effect=fail_second), self.assertRaises(ValueError):
            daily.ensure_current(self.owner, today=self.day + timedelta(days=3))
        self.assertEqual(TaskTodoTimelineCursor.objects.get(owner_user_id=self.owner).rolled_through,
                         self.day + timedelta(days=1))
        self.assertEqual(set(self.state(self.day + timedelta(days=1))[1].placements), {task.pk})
        self.assertFalse(self.state(self.day + timedelta(days=2))[1].placements)
        daily.ensure_current(self.owner, today=self.day + timedelta(days=3))
        self.assertEqual(set(self.state(self.day + timedelta(days=3))[1].placements), {task.pk})

    def test_reference_moves_without_touching_original_or_task_dates(self):
        task = self.task("外部任务", owner="another-owner")
        rows, state = self.state()
        self.position(task, state, original=False)
        self.save(rows, state)
        before = TaskItem.objects.values().get(pk=task.pk)
        daily.ensure_current(self.owner, today=self.day + timedelta(days=2))
        self.assertFalse(self.state()[1].placements)
        self.assertFalse(self.state(self.day + timedelta(days=1))[1].placements)
        self.assertFalse(self.state(self.day + timedelta(days=2))[1].placements[task.pk]["isOriginal"])
        self.assertEqual(before, TaskItem.objects.values().get(pk=task.pk))

    def test_target_existing_task_keeps_placement_and_rollover_appends_original(self):
        task = self.task("A")
        rows, state = self.state()
        self.position(task, state)
        self.save(rows, state)
        tomorrow = self.day + timedelta(days=1)
        rows, state = self.state(tomorrow)
        label = self.label("明天已安排", rows)
        self.position(task, state, category=label, original=False)
        self.save(rows, state, tomorrow)
        daily.ensure_current(self.owner, today=tomorrow)
        result_rows, result = self.state(tomorrow)
        placement = result.placements[task.pk]
        self.assertEqual(placement["categoryId"], label.pk)
        self.assertFalse(placement["isOriginal"])
        appended = [row for row in result_rows if getattr(row, "content_task_id", None) == task.pk]
        self.assertEqual(len(appended), 1)
        self.assertTrue(appended[0].is_original)
        self.assertIsNone(appended[0].parent_id)
        self.assertFalse(self.state()[1].placements)
        snapshot = list(TaskTodoTimelineVersion.objects.values())
        daily.ensure_current(self.owner, today=tomorrow)
        self.assertEqual(snapshot, list(TaskTodoTimelineVersion.objects.values()))
        self.assertEqual(TaskItem.objects.count(), 1)

    def test_existing_terminal_ancestor_does_not_swallow_carried_parent_path(self):
        a, b, c = self.task("A", terminal=True), self.task("B", terminal=True), self.task("C")
        rows, state = self.state()
        one = self.label("1", rows)
        two = self.label("2", rows, parent=one)
        self.position(a, state, category=two)
        self.position(b, state, parent_task=a)
        self.position(c, state, parent_task=b)
        self.save(rows, state)
        tomorrow = self.day + timedelta(days=1)
        target_rows, target_state = self.state(tomorrow)
        self.position(b, target_state, original=False)
        self.save(target_rows, target_state, tomorrow)
        daily.ensure_current(self.owner, today=tomorrow)
        result_rows, result = self.state(tomorrow)
        by_title = {row.name: row for row in result_rows}
        self.assertEqual(set(by_title), {"1", "2", "A", "B"})
        self.assertEqual(set(result.placements), {b.pk, c.pk})
        self.assertEqual(by_title["2"].parent_id, by_title["1"].pk)
        self.assertEqual(by_title["A"].parent_id, by_title["2"].pk)
        self.assertEqual(by_title["B"].parent_id, by_title["A"].pk)
        self.assertEqual(result.placements[c.pk]["categoryId"], by_title["B"].pk)
        self.assertTrue(result.placements[b.pk]["inDay"])
        self.assertEqual(set(self.state()[1].placements), {a.pk, b.pk})

    def test_existing_target_seed_keeps_source_subtree_in_a_separate_branch(self):
        parent = self.task("已经安排到明天")
        done, pending = self.task("昨天完成的下级", terminal=True), self.task("缺少的未完成下级")
        rows, state = self.state()
        self.position(parent, state)
        self.position(done, state, parent_task=parent)
        self.position(pending, state, parent_task=parent)
        self.save(rows, state)
        tomorrow = self.day + timedelta(days=1)
        rows, state = self.state(tomorrow)
        self.position(parent, state, original=False)
        self.save(rows, state, tomorrow)
        daily.ensure_current(self.owner, today=tomorrow)
        rows, state = self.state(tomorrow)
        self.assertEqual(set(daily.content_map(rows, state).values()), {parent.pk, done.pk, pending.pk})
        carried_parent = next(row for row in rows if row.content_task_id == parent.pk)
        carried_done = next(row for row in rows if row.content_task_id == done.pk)
        self.assertEqual(state.placements[pending.pk]["categoryId"], carried_parent.pk)
        self.assertEqual(carried_done.parent_id, carried_parent.pk)
        self.assertTrue(state.placements[parent.pk]["inDay"])
        self.assertEqual(set(self.state()[1].placements), {done.pk})

    def test_rollover_preserves_multiple_references_of_one_task_and_their_children(self):
        task, child = self.task("同一个业务任务"), self.task("下级")
        rows, state = self.state()
        self.position(task, state)
        reference = self.label("引用位置", rows)
        reference.content_task_id, reference.display_type, reference.is_original = task.pk, "task", False
        self.position(child, state, category=reference)
        self.save(rows, state)
        tomorrow = self.day + timedelta(days=1)
        target_rows, target_state = self.state(tomorrow)
        # Simulate a historical occurrence sharing the category identity.
        existing = self.label("明天原来的分支", target_rows)
        existing.pk = reference.pk
        existing.content_task_id, existing.display_type, existing.is_original = task.pk, "task", False
        self.save(target_rows, target_state, tomorrow)
        daily.ensure_current(self.owner, today=tomorrow)
        rows, state = self.state(tomorrow)
        self.assertEqual(list(daily.content_map(rows, state).values()).count(task.pk), 3)
        self.assertEqual(len({row.pk for row in rows}), len(rows))
        original_target = next(row for row in rows if row.pk == reference.pk)
        self.assertEqual(original_target.name, "明天原来的分支")
        new_parent = state.placements[child.pk]["categoryId"]
        self.assertNotEqual(new_parent, reference.pk)
        self.assertFalse(next(row for row in rows if row.pk == new_parent).is_original)
        self.assertTrue(state.placements[task.pk]["isOriginal"])
        self.assertFalse(daily.content_map(*self.state()))

    def test_common_label_copied_once_and_old_label_changes_are_independent(self):
        a, b, c = self.task("B"), self.task("C"), self.task("已完成兄弟", terminal=True)
        rows, state = self.state()
        label = self.label("共同父级", rows)
        for task in [a, b, c]:
            self.position(task, state, category=label)
        self.save(rows, state)
        tomorrow = self.day + timedelta(days=1)
        daily.ensure_current(self.owner, today=tomorrow)
        copied, result = self.state(tomorrow)
        self.assertEqual([row.name for row in copied], ["共同父级"])
        self.assertNotEqual(copied[0].pk, label.pk)
        self.assertEqual(set(result.placements), {a.pk, b.pk})
        self.assertEqual({row["categoryId"] for row in result.placements.values()}, {copied[0].pk})
        old_rows, old_state = self.state()
        old_rows[0].name = "仅改昨天"
        self.save(old_rows, old_state)
        self.assertEqual(self.state(tomorrow)[0][0].name, "共同父级")

    def test_unfinished_parent_carries_all_descendants_including_terminal(self):
        parent, done, pending = self.task("主任务"), self.task("已完成", terminal=True), self.task("未开始")
        pending.start_date = self.day + timedelta(days=8)
        pending.save(update_fields=["start_date"])
        rows, state = self.state()
        self.position(parent, state)
        self.position(done, state, parent_task=parent)
        self.position(pending, state, parent_task=parent)
        label = self.label("纯说明", rows)
        label.parent_task_id = pending.pk
        self.save(rows, state)
        tomorrow = self.day + timedelta(days=1)
        daily.ensure_current(self.owner, today=tomorrow)
        rows, state = self.state(tomorrow)
        self.assertEqual(set(daily.content_map(rows, state).values()), {parent.pk, done.pk, pending.pk})
        terminal_ref = next(row for row in rows if getattr(row, "content_task_id", None) == done.pk)
        self.assertFalse(terminal_ref.is_original)
        self.assertEqual(terminal_ref.parent_task_id, parent.pk)
        self.assertTrue(self.state()[1].placements[done.pk]["isOriginal"])
        self.assertIsNone(self.state()[1].placements[done.pk].get("parentTaskId"))

    def test_unarranged_collection_work_never_auto_populates_days(self):
        task = self.task("仅在合集")
        rows, state = todo_timeline.state_for_date(self.owner, self.day)
        self.position(task, state)
        todo_timeline.save_state(self.owner, self.day, rows, state, self.owner)
        daily.ensure_current(self.owner, today=self.day + timedelta(days=3))
        self.assertFalse(self.state(self.day + timedelta(days=3))[1].placements)

    def test_future_arrangements_untouched_until_their_day_arrives(self):
        task = self.task("未来安排")
        future = self.day + timedelta(days=5)
        rows, state = self.state(future)
        self.position(task, state)
        self.save(rows, state, future)
        daily.ensure_current(self.owner, today=future)
        self.assertIn(task.pk, self.state(future)[1].placements)
        self.assertFalse(self.state(future - timedelta(days=1))[1].placements)
        daily.ensure_current(self.owner, today=future + timedelta(days=1))
        self.assertFalse(self.state(future)[1].placements)
        self.assertIn(task.pk, self.state(future + timedelta(days=1))[1].placements)

    def test_worker_catchup_stops_on_actual_terminal_day(self):
        end = self.day + timedelta(days=2)
        task = self.task("延迟处理的完成", terminal=True, end=end)
        rows, state = self.state()
        self.position(task, state)
        self.save(rows, state)
        daily.ensure_current(self.owner, today=self.day + timedelta(days=4))
        self.assertEqual(set(self.state(end)[1].placements), {task.pk})
        self.assertFalse(self.state()[1].placements)
        self.assertFalse(self.state(end + timedelta(days=1))[1].placements)

    def test_plain_labels_stay_on_created_day(self):
        rows, state = self.state()
        self.label("当天笔记", rows)
        self.save(rows, state)
        daily.ensure_current(self.owner, today=self.day + timedelta(days=1))
        self.assertEqual(len(self.state()[0]), 1)
        self.assertEqual(self.state(self.day + timedelta(days=1))[0], [])

    def test_restart_moves_the_old_original_to_today_without_creating_a_task(self):
        task = self.task("重启", terminal=True)
        rows, state = self.state()
        self.position(task, state)
        self.save(rows, state)
        today = self.day + timedelta(days=4)
        daily.ensure_current(self.owner, today=today)
        TaskItem.objects.filter(pk=task.pk).update(workflow_stage="processing", ended_at=None)
        task.refresh_from_db()
        with patch("django.utils.timezone.localdate", return_value=today):
            self.assertTrue(daily.on_restart(task, actor=self.owner))
            self.assertFalse(daily.on_restart(task, actor=self.owner))
        self.assertFalse(self.state()[1].placements)
        self.assertTrue(self.state(today)[1].placements[task.pk]["isOriginal"])
        self.assertEqual(TaskItem.objects.count(), 1)

    def test_restart_does_not_automatically_arrange_collection_only_work(self):
        task = self.task("只在合集")
        self.assertFalse(daily.on_restart(task, actor=self.owner))
        self.assertFalse(self.state()[1].placements)

    def test_cutover_preserves_collection_and_has_one_daily_original_per_task(self):
        owner = "cutover-user"
        parent = TaskItem.objects.create(content="原任务", created_by_user_id=owner, personal_work_owner_id=owner,
            assignee_user_id=owner, workflow_stage="processing", start_date=self.day)
        child = TaskItem.objects.create(content="未来下级", created_by_user_id=owner, personal_work_owner_id=owner,
            assignee_user_id=owner, workflow_stage="processing", start_date=self.day + timedelta(days=3))
        finished = TaskItem.objects.create(content="当天完成", created_by_user_id=owner, personal_work_owner_id=owner,
            assignee_user_id=owner, workflow_stage="completed", start_date=self.day,
            ended_at=datetime.combine(self.day, datetime.min.time(), dt_timezone.utc))
        rows, state = todo_timeline.state_for_date(owner, self.day)
        for task in [parent, child, finished]:
            self.position(task, state, parent_task=parent if task == child else None)
        todo_timeline.save_state(owner, self.day, rows, state, owner)
        before = TaskTodoTimelineVersion.objects.get(owner_user_id=owner)
        original = (before.categories, before.task_placements, before.version)
        todo_daily.ensure_current(owner, today=self.day, enable_daily=True)
        before.refresh_from_db()
        self.assertEqual(original, (before.categories, before.task_placements, before.version))
        counts = {}
        for version in todo_timeline.active_versions(owner).filter(date_only=True):
            current_rows, current = todo_timeline.state_for_date(owner, version.effective_date, daily=True)
            for ref, pk in daily.content_map(current_rows, current).items():
                is_original = current.placements[pk].get("isOriginal") if ref[0] == "task" else next(
                    row.is_original for row in current_rows if row.pk == ref[1])
                if is_original:
                    counts[pk] = counts.get(pk, 0) + 1
        self.assertEqual(counts, {parent.pk: 1, child.pk: 1, finished.pk: 1})

    def test_cutover_keeps_historical_endings_and_dated_notes_without_old_unfinished_positions(self):
        owner = "history-cutover"
        past = self.day - timedelta(days=2)
        parent = TaskItem.objects.create(content="还没完成", created_by_user_id=owner,
            personal_work_owner_id=owner, assignee_user_id=owner, start_date=past)
        child = TaskItem.objects.create(content="之前完成", created_by_user_id=owner,
            personal_work_owner_id=owner, assignee_user_id=owner, workflow_stage="completed",
            ended_at=datetime.combine(past, datetime.min.time(), dt_timezone.utc))
        rows, state = todo_timeline.state_for_date(owner, self.day)
        self.position(parent, state)
        self.position(child, state, parent_task=parent)
        note = TaskTodoCategory.objects.create(owner_user_id=owner, name="以前的笔记")
        note.start_date = past
        rows.append(note)
        todo_timeline.save_state(owner, self.day, rows, state, owner)
        todo_daily.ensure_current(owner, today=self.day, enable_daily=True)
        old_rows, old_state = todo_timeline.state_for_date(owner, past, daily=True)
        self.assertNotIn(parent.pk, daily.content_map(old_rows, old_state).values())
        completed = next(row for row in old_rows if getattr(row, "content_task_id", None) == child.pk)
        self.assertTrue(completed.is_original)
        self.assertIsNone(completed.parent_id)
        self.assertTrue(any(row.name == note.name for row in old_rows))
        current_rows, current = todo_timeline.state_for_date(owner, self.day, daily=True)
        self.assertTrue(current.placements[parent.pk]["isOriginal"])
        self.assertFalse(next(row for row in current_rows if getattr(row, "content_task_id", None) == child.pk).is_original)


class DailyArrangementApiTests(TestCase):
    day = date(2026, 11, 5)
    owner = "member-1"

    def setUp(self):
        clock = patch("django.utils.timezone.localdate", return_value=self.day)
        clock.start()
        self.addCleanup(clock.stop)
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        todo_daily.ensure_current(self.owner, today=self.day, enable_daily=True)
        self.task = self.fixture.make_task("共享任务", assignee_user_id=self.owner)
        rows, state = todo_timeline.state_for_date(self.owner, self.day, daily=True)
        state.placements[self.task.pk] = {"inDay": True, "isOriginal": False, "sortOrder": 0}
        todo_timeline.save_state(self.owner, self.day, rows, state, self.owner)

    def move(self, *, overrides=None):
        tomorrow = self.day + timedelta(days=1)
        source = todo_timeline.state_for_date(self.owner, self.day, daily=True)[1]
        target = todo_timeline.state_for_date(self.owner, tomorrow, daily=True)[1]
        payload = {"effectiveDate": tomorrow.isoformat(), "sourceDate": self.day.isoformat(),
            "dailyArrangement": True, "sourceDailyArrangement": True, **target.revision,
            "sourceRevision": source.revision, "sources": [{"kind": "task", "id": str(self.task.pk)}],
            "target": {"kind": "day"}, **(overrides or {})}
        return task_views.todo_timeline_nodes_move(self.fixture.request("post", "/api/task-management/todo-timeline/nodes/move",
            payload, user_id=self.owner, include_write_context=False))

    def act(self, action, sources, *, day=None, **extra):
        from .todo_node_actions import todo_node_actions
        day = day or self.day
        state = todo_timeline.state_for_date(self.owner, day, daily=True)[1]
        return todo_node_actions(self.fixture.request("post", "/api/task-management/todo-timeline/nodes/actions", {
            "action": action, "sources": sources, "effectiveDate": day.isoformat(), "dailyArrangement": True,
            **state.revision, **extra}, user_id=self.owner,
            include_write_context=action in {"convert", "delete-selection"}))

    def test_copy_category_task_and_descendants_keeps_structure_without_copying_attached_files(self):
        child = self.fixture.make_task("有附件的下级", assignee_user_id=self.owner)
        rows, state = todo_timeline.state_for_date(self.owner, self.day, daily=True)
        root = TaskTodoCategory.objects.create(owner_user_id=self.owner, name=self.task.content)
        root.content_task_id, root.display_type, root.is_original = self.task.pk, "task", False
        rows.append(root)
        state.placements[self.task.pk] = {"hidden": True}
        state.placements[child.pk] = {"categoryId": root.pk, "isOriginal": False}
        todo_timeline.save_state(self.owner, self.day, rows, state, self.owner)
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            source_files = []
            for task in [self.task, child]:
                source_files.append(TaskAttachment.objects.create(task=task, file=ContentFile(b"daily-copy", name="proof.txt"),
                    original_name="proof.txt", mime_type="text/plain", size=10, uploaded_by_user_id=self.owner))
            before = set(TaskItem.objects.values_list("pk", flat=True))
            source_tasks = list(TaskItem.objects.filter(pk__in=[self.task.pk, child.pk]).order_by("pk").values())
            for day in [self.day, self.day + timedelta(days=1)]:
                prior_ids = set(TaskItem.objects.values_list("pk", flat=True))
                source = todo_timeline.state_for_date(self.owner, self.day, daily=True)[1]
                response = self.act("copy", [{"kind": "category", "id": str(root.pk)}], day=day,
                    sourceDate=self.day.isoformat(), sourceDailyArrangement=True, sourceRevision=source.revision,
                    includeDescendants=True, target={"kind": "day"})
                self.assertEqual(response.status_code, 200, response.content)
                batch = {task.pk: task for task in TaskItem.objects.exclude(pk__in=prior_ids)}
                self.assertEqual(len(batch), 2)
                copied_rows = [row for row in todo_timeline.state_for_date(self.owner, day, daily=True)[0]
                    if getattr(row, "content_task_id", None) in batch]
                copied_root = next(row for row in copied_rows if batch[row.content_task_id].content == self.task.content)
                copied_child = next(row for row in copied_rows if batch[row.content_task_id].content == child.content)
                self.assertEqual(copied_child.parent_id, copied_root.pk)
                self.assertTrue(all(row.is_original for row in copied_rows))
            copied = list(TaskItem.objects.exclude(pk__in=before))
            self.assertEqual(len(copied), 4)
            for task in copied:
                self.assertFalse(task.attachments.exists())
                self.assertFalse(task.assignees.exists())
                self.assertEqual(task.assignee_user_id, "")
                self.assertIsNone(task.start_date)
                self.assertIsNone(task.estimated_completion_date)
                self.assertEqual(task_views._task_workflow_state(task), "unassigned")
            for attachment in source_files:
                attachment.refresh_from_db()
                with attachment.file.open("rb") as stream:
                    self.assertEqual(stream.read(), b"daily-copy")
            self.assertEqual(TaskAttachment.objects.values("file").distinct().count(), 2)
            self.assertEqual(source_tasks, list(TaskItem.objects.filter(pk__in=[self.task.pk, child.pk]).order_by("pk").values()))

    def test_daily_actions_cannot_resurrect_absent_position_from_client_ids(self):
        tomorrow = self.day + timedelta(days=1)
        before = list(TaskTodoTimelineVersion.objects.values())
        for action in ["copy", "reference", "remove"]:
            response = self.act(action, [{"kind": "task", "id": str(self.task.pk)}], day=tomorrow,
                dayTaskIds=[str(self.task.pk)], target={"kind": "day"})
            self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(before, list(TaskTodoTimelineVersion.objects.values()))

    def test_revoked_content_permission_rejects_whole_cross_date_transfer(self):
        before = list(TaskTodoTimelineVersion.objects.values())
        with patch.object(task_views, "can_view_task", return_value=False):
            response = self.move()
        self.assertEqual(response.status_code, 404, response.content)
        self.assertEqual(before, list(TaskTodoTimelineVersion.objects.values()))

    def test_global_conversion_detaches_every_daily_reference_and_keeps_children(self):
        own = TaskItem.objects.create(content="自己的本体", personal_work_owner_id=self.owner,
            created_by_user_id=self.owner, assignee_user_id=self.owner, origin_scope="person", origin_user_id=self.owner)
        for day in [self.day, self.day + timedelta(days=1)]:
            rows, state = todo_timeline.state_for_date(self.owner, day, daily=True)
            state.placements[own.pk] = {"inDay": True, "isOriginal": day == self.day}
            child = TaskTodoCategory.objects.create(owner_user_id=self.owner, name="保留下级")
            child.parent_task_id = own.pk
            rows.append(child)
            todo_timeline.save_state(self.owner, day, rows, state, self.owner)
        response = self.act("convert", [{"kind": "task", "id": str(own.pk)}], displayType="label")
        self.assertEqual(response.status_code, 200, response.content)
        own.refresh_from_db()
        self.assertTrue(own.is_deleted)
        identities = []
        for day in [self.day, self.day + timedelta(days=1)]:
            rows, state = todo_timeline.state_for_date(self.owner, day, daily=True)
            converted = next(row for row in rows if row.name == own.content)
            self.assertIsNone(converted.content_task_id)
            self.assertEqual(next(row for row in rows if row.name == "保留下级").parent_id, converted.pk)
            identities.append(converted.pk)
        self.assertNotEqual(*identities)

    def test_original_removal_denied_and_global_delete_promotes_surviving_children(self):
        own = TaskItem.objects.create(content="删除本体", personal_work_owner_id=self.owner,
            created_by_user_id=self.owner, assignee_user_id=self.owner, origin_scope="person", origin_user_id=self.owner)
        for day in [self.day, self.day + timedelta(days=1)]:
            rows, state = todo_timeline.state_for_date(self.owner, day, daily=True)
            state.placements[own.pk] = {"inDay": True, "isOriginal": day == self.day}
            label = TaskTodoCategory.objects.create(owner_user_id=self.owner, name="存活下级")
            label.parent_task_id = own.pk
            rows.append(label)
            todo_timeline.save_state(self.owner, day, rows, state, self.owner)
        ref = {"kind": "task", "id": str(own.pk), "taskVersion": own.version}
        self.assertEqual(self.act("remove", [ref]).status_code, 409)
        response = self.act("delete-selection", [ref])
        self.assertEqual(response.status_code, 200, response.content)
        own.refresh_from_db()
        self.assertTrue(own.is_deleted)
        for day in [self.day, self.day + timedelta(days=1)]:
            rows, state = todo_timeline.state_for_date(self.owner, day, daily=True)
            self.assertNotIn(own.pk, state.placements)
            self.assertIsNone(next(row for row in rows if row.name == "存活下级").parent_task_id)

    def test_manual_transfer_moves_position_not_business_dates(self):
        before = TaskItem.objects.values().get(pk=self.task.pk)
        response = self.move()
        self.assertEqual(response.status_code, 200, response.content)
        payload = self.fixture.payload(response)
        self.assertTrue(payload["timelineVersion"]["dailyArrangement"])
        self.assertEqual(len(payload["timelineVersion"]["preservedVersions"]), 1)
        self.assertFalse(todo_timeline.state_for_date(self.owner, self.day, daily=True)[1].placements)
        self.assertEqual(before, TaskItem.objects.values().get(pk=self.task.pk))

    def test_stale_source_revision_rolls_back_target(self):
        before = list(TaskTodoTimelineVersion.objects.values())
        response = self.move(overrides={"sourceRevision": {"baseEffectiveDate": self.day.isoformat(), "baseVersion": 0}})
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(before, list(TaskTodoTimelineVersion.objects.values()))

    def test_calendar_transfer_preserves_empty_and_future_dates_and_parent_child_content(self):
        self.task.start_date = None
        self.task.estimated_completion_date = self.day
        self.task.save(update_fields=["start_date", "estimated_completion_date"])
        parent = self.fixture.make_task("不移动的父任务", assignee_user_id=self.owner)
        child = self.fixture.make_task("未来才开始的子任务", assignee_user_id=self.owner)
        child.start_date = self.day + timedelta(days=10)
        child.estimated_completion_date = self.day + timedelta(days=12)
        child.save(update_fields=["start_date", "estimated_completion_date"])
        rows, state = todo_timeline.state_for_date(self.owner, self.day, daily=True)
        state.placements[parent.pk] = {"inDay": True, "isOriginal": False, "sortOrder": 0}
        state.placements[self.task.pk] = {"parentTaskId": parent.pk, "isOriginal": False, "sortOrder": 0}
        state.placements[child.pk] = {"parentTaskId": self.task.pk, "isOriginal": False, "sortOrder": 0}
        todo_timeline.save_state(self.owner, self.day, rows, state, self.owner)
        before = list(TaskItem.objects.filter(pk__in=[parent.pk, self.task.pk, child.pk]).order_by("pk").values())

        response = self.move()

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(before, list(TaskItem.objects.filter(pk__in=[parent.pk, self.task.pk, child.pk]).order_by("pk").values()))
        source = todo_timeline.state_for_date(self.owner, self.day, daily=True)[1]
        target = todo_timeline.state_for_date(self.owner, self.day + timedelta(days=1), daily=True)[1]
        self.assertEqual(set(source.placements), {parent.pk})
        self.assertEqual(set(target.placements), {self.task.pk, child.pk})
        self.assertEqual(target.placements[child.pk]["parentTaskId"], self.task.pk)
        self.task.refresh_from_db()
        child.refresh_from_db()
        from .task_acceptance import schedule_state
        self.assertEqual(schedule_state(self.task), "not_started")
        self.assertEqual(schedule_state(child), "not_started")

    def test_guessed_source_id_is_rejected(self):
        response = self.move(overrides={"sources": [{"kind": "task", "id": "999999"}]})
        self.assertEqual(response.status_code, 409, response.content)

    def test_daily_label_write_does_not_change_collection_or_another_day(self):
        _, state = todo_timeline.state_for_date(self.owner, self.day, daily=True)
        before = todo_timeline.state_for_date(self.owner, self.day)[1].placements
        response = task_views.todo_categories_collection(self.fixture.request("post", "/api/task-management/todo-categories",
            {"name": "当天标签", "effectiveDate": self.day.isoformat(), "dailyArrangement": True, **state.revision},
            user_id=self.owner, include_write_context=False))
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual([row.name for row in todo_timeline.state_for_date(self.owner, self.day, daily=True)[0]], ["当天标签"])
        self.assertFalse(todo_timeline.state_for_date(self.owner, self.day + timedelta(days=1), daily=True)[0])
        self.assertEqual(before, todo_timeline.state_for_date(self.owner, self.day)[1].placements)

    def test_empty_today_does_not_fall_back_to_yesterdays_labels(self):
        rows, state = todo_timeline.state_for_date(self.owner, self.day, daily=True)
        state.placements = {}
        rows.append(TaskTodoCategory.objects.create(owner_user_id=self.owner, name="昨天的独立笔记"))
        todo_timeline.save_state(self.owner, self.day, rows, state, self.owner)
        with patch("django.utils.timezone.localdate", return_value=self.day + timedelta(days=1)):
            response = task_views.workspace(self.fixture.request("get",
                "/api/task-management/workspace?view=personal_work&dailyArrangements=1&unifiedPersonalTree=1", user_id=self.owner))
        self.assertEqual(response.status_code, 200, response.content)
        data = self.fixture.payload(response)
        self.assertFalse(data["todoCategories"])
        self.assertTrue(data["personalDailyArrangements"])
        self.assertTrue(any(version["categories"] for version in data["todoTimelineVersions"]))

    def test_date_created_task_has_one_original_and_stays_in_complete_collection(self):
        tomorrow = self.day + timedelta(days=1)
        state = todo_timeline.state_for_date(self.owner, tomorrow, daily=True)[1]
        response = task_views.tasks_collection(self.fixture.request("post", "/api/task-management/tasks", {
            "content": "明天新建", "originScope": "person", "treeScope": "person", "treeUserId": self.owner,
            "recipients": [{"type": "employee", "id": self.owner}], "todoTimelineParentDay": True,
            "todoTimelineDate": tomorrow.isoformat(), "todoTimelineRevision": {**state.revision, "dailyArrangement": True},
        }, user_id=self.owner))
        self.assertEqual(response.status_code, 201, response.content)
        pk = int(self.fixture.payload(response)["item"]["id"])
        self.assertTrue(todo_timeline.state_for_date(self.owner, tomorrow, daily=True)[1].placements[pk]["isOriginal"])
        self.assertNotIn(pk, todo_timeline.state_for_date(self.owner, self.day, daily=True)[1].placements)
        response = task_views.workspace(self.fixture.request("get",
            "/api/task-management/workspace?view=personal_work&dailyArrangements=1&unifiedPersonalTree=1", user_id=self.owner))
        self.assertEqual(response.status_code, 200, response.content)
        data = self.fixture.payload(response)
        self.assertTrue(data["personalDailyArrangements"])
        self.assertIn(str(pk), {item["id"] for item in data["tasks"]})
        self.assertTrue(all(row["dailyArrangement"] for row in data["todoTimelineVersions"]))
        self.assertTrue(all(row["sharedTree"] for row in data["personalCollectionVersions"]))

    def test_reference_and_hard_copy_across_dates_have_distinct_business_identity(self):
        from .todo_node_actions import todo_node_actions
        tomorrow = self.day + timedelta(days=1)
        for action in ["reference", "copy"]:
            source = todo_timeline.state_for_date(self.owner, self.day, daily=True)[1]
            target = todo_timeline.state_for_date(self.owner, tomorrow, daily=True)[1]
            response = todo_node_actions(self.fixture.request("post", "/api/task-management/todo-timeline/nodes/actions", {
                "action": action, "effectiveDate": tomorrow.isoformat(), "sourceDate": self.day.isoformat(),
                "dailyArrangement": True, "sourceDailyArrangement": True, **target.revision,
                "sourceRevision": source.revision, "sources": [{"kind": "task", "id": str(self.task.pk)}],
                "target": {"kind": "day"}, "includeDescendants": True,
            }, user_id=self.owner, include_write_context=False))
            self.assertEqual(response.status_code, 200, response.content)
        rows, state = todo_timeline.state_for_date(self.owner, tomorrow, daily=True)
        self.assertEqual(len(rows), 2)
        reference = next(row for row in rows if row.content_task_id == self.task.pk)
        copied = next(row for row in rows if row.content_task_id != self.task.pk)
        self.assertFalse(reference.is_original)
        self.assertTrue(copied.is_original)
        self.assertEqual(TaskItem.objects.get(pk=copied.content_task_id).workflow_stage, "processing")
        self.assertIn(self.task.pk, todo_timeline.state_for_date(self.owner, self.day, daily=True)[1].placements)

    def test_completed_copy_starts_unassigned_without_dates_within_and_across_daily_views(self):
        self.task.start_date = self.day - timedelta(days=3)
        self.task.estimated_completion_date = self.day - timedelta(days=1)
        self.task.workflow_stage = "completed"
        self.task.ended_at = datetime(2026, 11, 4, 8, tzinfo=dt_timezone.utc)
        self.task.save()
        source_values = TaskItem.objects.filter(pk=self.task.pk).values().get()
        for day in [self.day, self.day + timedelta(days=1)]:
            with self.subTest(day=day):
                before = set(TaskItem.objects.values_list("pk", flat=True))
                source = todo_timeline.state_for_date(self.owner, self.day, daily=True)[1]
                response = self.act("copy", [{"kind": "task", "id": str(self.task.pk)}], day=day,
                    sourceDate=self.day.isoformat(), sourceDailyArrangement=True, sourceRevision=source.revision,
                    target={"kind": "day"})
                self.assertEqual(response.status_code, 200, response.content)
                copied = TaskItem.objects.exclude(pk__in=before).get()
                self.assertNotEqual(copied.pk, self.task.pk)
                self.assertEqual(copied.content, self.task.content)
                self.assertEqual(copied.workflow_stage, "processing")
                self.assertEqual(task_views._task_workflow_state(copied), "unassigned")
                self.assertEqual(copied.assignee_user_id, "")
                self.assertIsNone(copied.assignee_department_id)
                for field in ("start_date", "estimated_completion_date", "ended_at"):
                    self.assertIsNone(getattr(copied, field))
                rows, _state = todo_timeline.state_for_date(self.owner, day, daily=True)
                self.assertTrue(any(row.content_task_id == copied.pk and row.is_original for row in rows))
                self.assertEqual(source_values, TaskItem.objects.filter(pk=self.task.pk).values().get())

    def test_removing_daily_reference_does_not_repopulate_date(self):
        from .todo_node_actions import todo_node_actions
        _, state = todo_timeline.state_for_date(self.owner, self.day, daily=True)
        response = todo_node_actions(self.fixture.request("post", "/api/task-management/todo-timeline/nodes/actions", {
            "action": "remove", "effectiveDate": self.day.isoformat(), "dailyArrangement": True, **state.revision,
            "sources": [{"kind": "task", "id": str(self.task.pk)}],
        }, user_id=self.owner, include_write_context=False))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(daily.content_map(*todo_timeline.state_for_date(self.owner, self.day, daily=True)))
        self.assertTrue(TaskItem.objects.filter(pk=self.task.pk, is_deleted=False).exists())
        daily.ensure_current(self.owner, today=self.day + timedelta(days=1))
        self.assertFalse(daily.content_map(*todo_timeline.state_for_date(self.owner, self.day + timedelta(days=1), daily=True)))
