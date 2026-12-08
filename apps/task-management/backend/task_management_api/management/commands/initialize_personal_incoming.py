"""One approved reset of incoming placements; default mode is read-only."""
import json
from collections import defaultdict

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from task_management_api import todo_timeline, todo_audit
from task_management_api.models import (
    AppConfigurationRevision, TaskItem, TaskTodoTimelineVersion,
    TaskUserView, TaskWorkspace, TaskHistoryLog,
)
from task_management_api.personal_master_tree import reconcile_state


RESET_KEY = 'personal-incoming-fallback-20261103'


def incoming_by_owner():
    result = defaultdict(list)
    for task in TaskItem.objects.filter(is_task=True, is_deleted=False).select_related('source_view').prefetch_related('assignees'):
        if task.source_view_id and task.source_view.key == 'memo':
            continue
        people = list(task.assignees.all())
        owners = {row.user_id for row in people} if people else {task.assignee_user_id}
        # Being the assignee independently grants content access. Originators,
        # followers and departmental membership are deliberately not used.
        for owner in owners - {'', task.created_by_user_id}:
            result[owner].append(task)
    return result


class Command(BaseCommand):
    help = 'Preview or apply the one-time incoming-task placement reset for all users.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Apply once, atomically; subsequent runs do nothing.')

    def handle(self, *args, **options):
        if AppConfigurationRevision.objects.filter(key=RESET_KEY).exists():
            self.stdout.write(json.dumps({'alreadyApplied': True, 'changedUsers': 0}))
            return
        if not options['apply']:
            incoming = incoming_by_owner()
            self.stdout.write(json.dumps({'apply': False, 'usersWithIncoming': len(incoming),
                'incomingTaskAssignments': sum(map(len, incoming.values()))}))
            return
        with transaction.atomic():
            workspace = TaskWorkspace.objects.select_for_update().first()
            if workspace is None:
                self.stdout.write(json.dumps({'apply': False, 'changedUsers': 0, 'reason': 'empty workspace'}))
                return
            if AppConfigurationRevision.objects.filter(key=RESET_KEY).exists():
                self.stdout.write(json.dumps({'alreadyApplied': True, 'changedUsers': 0}))
                return
            incoming = incoming_by_owner()
            owners = set(incoming) | set(TaskTodoTimelineVersion.objects.filter(is_archived=False)
                                        .values_list('owner_user_id', flat=True))
            changed = 0
            for owner in sorted(owners):
                view, _ = TaskUserView.objects.get_or_create(owner_user_id=owner, key='todo_timeline',
                    defaults={'name': '个人工作', 'sort_order': 1})
                TaskUserView.objects.select_for_update().get(pk=view.pk)
                rows, assignments = todo_timeline.state_for_date(owner, timezone.localdate())
                before = todo_audit.snapshot(rows, assignments)
                if not reconcile_state(owner, incoming.get(owner, []), rows, assignments, initialize_incoming=True):
                    continue
                todo_timeline.validate_structure(rows, assignments)
                todo_timeline.save_state(owner, timezone.localdate(), rows, assignments, RESET_KEY)
                TaskHistoryLog.objects.create(target_type='category', target_id=owner,
                    node_id='timeline:incoming-initialization', action='timeline_incoming_initialized',
                    action_label='统一整理他人交办引用', actor_user_id=RESET_KEY, actor_name='系统初始化',
                    summary='按确认规则一次性归入他人交办我的，任务内容及来源位置不变',
                    details={'ownerUserId': owner, 'before': before, 'after': todo_audit.snapshot(rows, assignments)})
                changed += 1
            AppConfigurationRevision.objects.create(key=RESET_KEY, revision=1)
            self.stdout.write(json.dumps({'apply': True, 'changedUsers': changed,
                'incomingTaskAssignments': sum(map(len, incoming.values()))}))
