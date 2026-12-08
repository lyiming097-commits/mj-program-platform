"""Regression coverage for the 2026-11-08 API and rollover audit."""
from datetime import date, timedelta
import json
import uuid
from unittest.mock import patch

from django.core.management import call_command, CommandError
from django.test import TestCase

from . import task_views, views, text_mindmaps, tests as helpers
from .models import TaskItem, TaskTodoTimelineCursor, TaskTodoTimelineVersion, TextMindMapDocument
from .test_text_mindmaps import payload as document_payload
from .timeline_queries import versions_for_tasks


class InvalidRequestTests(TestCase):
    def setUp(self):
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def test_invalid_text_and_deep_json_never_create_tasks(self):
        baseline = TaskItem.objects.count()
        for raw in [b'{"content":"a\\u0000b"}', b'{"detailHtml":"<p>a\\u0000b</p>"}',
                    b'{"content":"\\ud800"}', b'{"unknown":' + b'[' * 1200 + b'0' + b']' * 1200 + b'}']:
            with self.subTest(raw=raw[:40]):
                request = self.fixture.request('post', '/tasks', {}, user_id='member-1')
                request._body = raw
                self.assertIsNone(views._body(request))
                response = task_views.tasks_collection(request)
                self.assertEqual(response.status_code, 400, response.content)
                self.assertEqual(TaskItem.objects.count(), baseline)

    def test_invalid_edit_does_not_advance_task_version_or_replace_text(self):
        task = self.fixture.make_task('保持内容', origin_scope='person', origin_user_id='member-1',
                                      assignee_user_id='member-1')
        before = (task.content, task.version)
        for field in ['content', 'detailHtml', 'taskLabels']:
            value = ['坏\x00标签'] if field == 'taskLabels' else '坏\x00内容'
            response = task_views.task_item(self.fixture.request('patch', f'/tasks/{task.pk}',
                {field: value}, user_id='member-1'), task.pk)
            self.assertEqual(response.status_code, 400, response.content)
            task.refresh_from_db()
            self.assertEqual((task.content, task.version), before)

    def test_text_map_rejects_invalid_names_ids_and_deep_payload_before_write(self):
        for field in ['title', 'rootId', 'nodeId', 'deep']:
            data = document_payload()
            if field == 'title':
                data['title'] = 'a\x00b'
            elif field in ['rootId', 'nodeId']:
                data['document']['nodes'][0]['id'] = 'a\x00b'
                data['document']['rootId'] = 'a\x00b'
            request = self.fixture.request('put', '/text-mindmaps', {}, user_id='member-1')
            request._body = (b'{"unknown":' + b'[' * 1200 + b'0' + b']' * 1200 + b'}'
                             if field == 'deep' else json.dumps(data).encode())
            response = text_mindmaps.document_item(request, uuid.uuid4())
            self.assertEqual(response.status_code, 400, response.content)
        self.assertFalse(TextMindMapDocument.objects.exists())

    def test_chinese_emoji_and_normal_newlines_remain_valid(self):
        request = self.fixture.request('post', '/tasks', {'content': '中文🚀\n下一行'}, user_id='member-1')
        self.assertEqual(task_views._body(request)['content'], '中文🚀\n下一行')


class RolloverIsolationTests(TestCase):
    def test_failed_owner_does_not_skip_following_owner_or_kill_liveness(self):
        for owner in ['broken', 'healthy']:
            TaskTodoTimelineCursor.objects.create(owner_user_id=owner, arrangements_enabled=True,
                started_on=date(2026, 11, 1), rolled_through=date(2026, 11, 1))
        called = []

        def process(owner, **kwargs):
            called.append(owner)
            if owner == 'broken':
                raise ValueError('invalid branch')

        with patch('django.utils.timezone.localdate', return_value=date(2026, 11, 2)), \
             patch('task_management_api.daily_arrangements.ensure_current', side_effect=process), \
             patch('task_management_api.management.commands.rollover_todo_timeline.HEARTBEAT') as heartbeat, \
             self.assertLogs('task_management_api.management.commands.rollover_todo_timeline', level='ERROR'):
            with self.assertRaises(CommandError):
                call_command('rollover_todo_timeline')
            heartbeat.touch.assert_called_once()
        self.assertEqual(called, ['broken', 'healthy'])


class TimelineQueryTests(TestCase):
    def test_only_relevant_trees_are_loaded_including_legacy_and_parent_positions(self):
        def version(owner, **kwargs):
            return TaskTodoTimelineVersion.objects.create(owner_user_id=owner, effective_date=date(2026, 11, 1), **kwargs)
        direct = version('direct', task_placements={'12': {'hidden': True}})
        linked = version('linked', categories=[{'id': 1, 'contentTaskId': 12}])
        string_link = version('string', categories=[{'id': 2, 'contentTaskId': '12'}])
        parent = version('parent', categories=[{'id': 3, 'parentTaskId': 12}])
        placed_parent = version('placed-parent', task_placements={'13': {'parentTaskId': '12'}})
        legacy = version('legacy', assignments={'12': '9'})
        version('unrelated', categories=[{'id': 12, 'name': '12', 'contentTaskId': 120}], task_placements={'120': {}})
        version('archived', is_archived=True, task_placements={'12': {}})
        self.assertEqual(set(versions_for_tasks([12]).values_list('pk', flat=True)),
                         {direct.pk, linked.pk, string_link.pk})
        self.assertEqual(set(versions_for_tasks([12], include_parents=True).values_list('pk', flat=True)),
                         {direct.pk, linked.pk, string_link.pk, parent.pk, placed_parent.pk, legacy.pk})
        self.assertFalse(versions_for_tasks([]).exists())
