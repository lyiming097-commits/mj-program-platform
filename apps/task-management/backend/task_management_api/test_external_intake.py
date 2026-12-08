import json
from io import StringIO
from datetime import date

from django.core.management import call_command, CommandError
from django.test import TestCase

from . import todo_timeline, test_personal_master_tree as helpers
from .models import TaskItem, TaskTreeNode, TaskTodoCategory, TaskTodoTimelineVersion, TaskHistoryLog
from .management.commands.initialize_personal_external import RESET_KEY


class ExternalIntakeTests(TestCase):
    owner = helpers.PersonalMasterTreeTests.owner
    setUp = helpers.PersonalMasterTreeTests.setUp
    task = helpers.PersonalMasterTreeTests.task
    read = helpers.PersonalMasterTreeTests.read
    state = helpers.PersonalMasterTreeTests.state
    day = date(2026, 11, 3)

    def run_command(self, **options):
        output = StringIO()
        call_command('initialize_personal_external', stdout=output, **options)
        return json.loads(output.getvalue())

    def own(self, name):
        return self.task(name, self.owner, self.owner)

    def save(self, rows, state):
        todo_timeline.save_state(self.owner, self.day, rows, state, self.owner)

    def test_preview_is_read_only_apply_preserves_content_and_rerun_keeps_later_edits(self):
        external, child, incoming = self.own('外来根'), self.own('外来下级'), self.task('收到任务')
        personal = self.own('个人本体')
        personal.personal_work_owner_id = self.owner
        personal.save(update_fields=['personal_work_owner_id'])
        self.read()
        rows, state = self.state()
        state.placements[external.pk] = {'inDay': True, 'sortOrder': 1}
        state.placements[child.pk] = {'parentTaskId': external.pk, 'sortOrder': 2}
        state.placements[incoming.pk] = {'inDay': True, 'sortOrder': 3}
        for task in (external, child, incoming):
            state.pop(task.pk, None)
        self.save(rows, state)
        original_tasks, original_nodes = list(TaskItem.objects.values()), list(TaskTreeNode.objects.values())
        original_versions, original_categories = list(TaskTodoTimelineVersion.objects.values()), list(TaskTodoCategory.objects.values())
        preview = self.run_command()
        self.assertEqual(preview['changedUsers'], 1)
        self.assertEqual(preview['movedRoots'], 2)
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), original_versions)
        self.assertEqual(list(TaskTodoCategory.objects.values()), original_categories)
        result = self.run_command(apply=True, expected_plan=preview['planDigest'])
        self.assertEqual(result['movedRoots'], 2)
        rows, state = self.state()
        inboxes = {row.default_role: row.pk for row in rows}
        self.assertEqual(state.placements[external.pk]['categoryId'], inboxes['external-created'])
        self.assertEqual(state.placements[incoming.pk]['categoryId'], inboxes['incoming'])
        self.assertEqual(state.placements[child.pk]['parentTaskId'], external.pk)
        self.assertIsNone(state.placements[personal.pk]['categoryId'])
        self.assertEqual(list(TaskItem.objects.values()), original_tasks)
        self.assertEqual(list(TaskTreeNode.objects.values()), original_nodes)
        log = TaskHistoryLog.objects.get(actor_user_id=RESET_KEY)
        self.assertEqual(log.details['beforeVersionRecord']['id'], original_versions[0]['id'])
        todo_timeline.set_parent({row.pk: row for row in rows}, state, ('task', external.pk), ('day', None))
        self.save(rows, state)
        after = list(TaskTodoTimelineVersion.objects.values())
        self.assertTrue(self.run_command(apply=True)['alreadyApplied'])
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), after)

    def test_nested_fallback_and_cross_role_task_chain_do_not_cycle(self):
        outer, inner, incoming = self.own('外来A'), self.own('外来C'), self.task('交办B')
        self.read()
        rows, state = self.state()
        external = next(row for row in rows if row.default_role == 'external-created')
        label = TaskTodoCategory.objects.create(owner_user_id=self.owner, name='保留下级标签', parent_task_id=outer.pk)
        rows.append(label)
        external.parent_task_id = outer.pk
        state.placements[outer.pk] = {'inDay': True}
        state.placements[incoming.pk] = {'parentTaskId': outer.pk}
        state.placements[inner.pk] = {'parentTaskId': incoming.pk}
        state.clear()
        self.save(rows, state)
        preview = self.run_command()
        self.run_command(apply=True, expected_plan=preview['planDigest'])
        rows, state = self.state()
        roles = {row.default_role: row.pk for row in rows if getattr(row, 'default_role', '')}
        for task in (outer, inner):
            self.assertEqual(state.placements[task.pk]['categoryId'], roles['external-created'])
        self.assertEqual(state.placements[incoming.pk]['categoryId'], roles['incoming'])
        self.assertEqual(next(row for row in rows if row.pk == label.pk).parent_task_id, outer.pk)
        todo_timeline.validate_structure(rows, state)

    def test_all_live_references_move_while_tombstones_and_unrelated_nodes_stay(self):
        task, unrelated = self.own('多个引用'), self.task('无关携带', 'other-1', 'other-1')
        self.read()
        rows, state = self.state()
        reference = TaskTodoCategory.objects.create(owner_user_id=self.owner, name=task.content)
        reference.content_task_id, reference.display_type, reference.is_original = task.pk, 'task', True
        rows.append(reference)
        state.placements[task.pk] = {'hidden': True}
        state.placements[unrelated.pk] = {'inDay': True}
        state.clear()
        self.save(rows, state)
        preview = self.run_command()
        self.run_command(apply=True, expected_plan=preview['planDigest'])
        rows, state = self.state()
        ref = next(row for row in rows if row.pk == reference.pk)
        self.assertFalse(ref.is_original)
        self.assertEqual(ref.parent_id, next(row.pk for row in rows if row.default_role == 'external-created'))
        self.assertTrue(state.placements[task.pk]['hidden'])
        self.assertTrue(state.placements[unrelated.pk]['inDay'])

    def test_changed_preview_and_missing_digest_abort_without_partial_changes(self):
        task = self.own('待整理')
        self.read()
        preview = self.run_command()
        rows, state = self.state()
        todo_timeline.set_parent({row.pk: row for row in rows}, state, ('task', task.pk), ('day', None))
        self.save(rows, state)
        before = list(TaskTodoTimelineVersion.objects.values())
        for digest in ('', preview['planDigest']):
            with self.assertRaises(CommandError):
                self.run_command(apply=True, expected_plan=digest)
            self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before)

    def test_deleted_tasks_labels_and_personal_created_tasks_are_not_admitted(self):
        task = self.own('后来删除')
        self.read()
        task.is_deleted = True
        task.save(update_fields=['is_deleted'])
        personal = self.own('个人新任务')
        personal.personal_work_owner_id = self.owner
        personal.save(update_fields=['personal_work_owner_id'])
        rows, state = self.state()
        state.placements[task.pk] = {'inDay': True}
        state.placements[personal.pk] = {'inDay': True}
        state.clear()
        self.save(rows, state)
        preview = self.run_command()
        self.assertEqual(preview['changedUsers'], 0)
