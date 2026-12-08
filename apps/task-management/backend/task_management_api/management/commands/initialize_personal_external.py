"""One approved intake of existing external references; never a recurring reset."""
import hashlib
import json
from collections import Counter
from types import SimpleNamespace

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from task_management_api import todo_audit, todo_timeline
from task_management_api.models import (
    AppConfigurationRevision, TaskHistoryLog, TaskItem, TaskTodoCategory,
    TaskTodoTimelineVersion, TaskUserView, TaskWorkspace,
)
from task_management_api.personal_master_tree import fallback_role, prune_empty_inboxes
from task_management_api.personal_tree_fallback import FALLBACK_NAMES


RESET_KEY = 'personal-external-intake-20261104'


def arrange(owner, tasks, rows, assignments):
    """Plan in memory, retaining same-role task chains and ordinary descendants.

    Only existing live occurrences are moved. Missing/unreadable work continues
    to be admitted by the normal authorized workspace fallback, never this job.
    Negative category IDs are placeholders, allocated only when applying.
    """
    before = todo_audit.snapshot(rows, assignments)
    roles = {}
    for row in rows:
        if getattr(row, 'display_type', 'label') == 'task' and getattr(row, 'content_task_id', None) in tasks:
            role = fallback_role(tasks[row.content_task_id], owner)
            if role:
                roles[('category', row.pk)] = role
                row.is_original = False
    for pk, placement in assignments.placements.items():
        if pk in tasks and not placement.get('hidden'):
            role = fallback_role(tasks[pk], owner)
            if role:
                roles[('task', pk)] = role
    if not roles:
        return {'changed': False, 'positions': {}, 'moved': {}, 'newCategories': 0}
    inboxes = {}
    for role, name in FALLBACK_NAMES.items():
        if role not in roles.values():
            continue
        inbox = next((row for row in rows if getattr(row, 'default_role', '') == role
                      and not getattr(row, 'content_task_id', None)), None)
        if inbox is None:
            inbox = SimpleNamespace(pk=-len(inboxes)-1, name=name, parent_id=None,
                parent_task_id=None, parent_other=False, sort_order=0, default_role=role)
            rows.append(inbox)
        # Reset fallback roots first: an old fallback could be under one of the
        # external tasks that is about to move into it.
        inbox.name = name
        inbox.parent_id = inbox.parent_task_id = None
        inbox.parent_other = False
        inboxes[role] = inbox
    by_id = {row.pk: row for row in rows}
    parents = todo_timeline.parents(rows, assignments)
    moved = Counter()
    for ref, role in roles.items():
        parent, seen = parents.get(ref), set()
        ancestor_role = None
        while parent in parents and parent not in seen:
            seen.add(parent)
            if parent in roles:
                ancestor_role = roles[parent]
                break
            parent = parents.get(parent)
        if ancestor_role == role:
            continue
        target = ('category', inboxes[role].pk)
        if parents.get(ref) != target:
            todo_timeline.set_parent(by_id, assignments, ref, target)
            moved[role] += 1
    prune_empty_inboxes(rows, assignments)
    todo_timeline.pin_incoming_last(rows, assignments)
    todo_timeline.validate_structure(rows, assignments)
    return {'changed': before != todo_audit.snapshot(rows, assignments),
            'positions': dict(Counter(roles.values())), 'moved': dict(moved),
            'newCategories': sum(row.pk < 0 for row in rows)}


def allocate_categories(owner, rows, assignments):
    mapping = {}
    for row in rows:
        if row.pk < 0:
            created = TaskTodoCategory.objects.create(owner_user_id=owner, name=row.name,
                sort_order=row.sort_order, created_by=RESET_KEY, updated_by=RESET_KEY)
            mapping[row.pk] = created.pk
            row.pk = created.pk
    for row in rows:
        row.parent_id = mapping.get(row.parent_id, row.parent_id)
    for pk, placement in assignments.placements.items():
        if placement.get('categoryId') in mapping:
            placement['categoryId'] = mapping[placement['categoryId']]
        if pk in assignments:
            assignments[pk] = mapping.get(assignments[pk], assignments[pk])


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    default=str).encode()).hexdigest()


class Command(BaseCommand):
    help = 'Preview/apply once: collect existing external personal references into their fallback categories.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--expected-plan', default='', help='Require the exact preview digest when applying.')

    def handle(self, *args, **options):
        apply = options['apply']
        with transaction.atomic():
            if not apply and connection.vendor == 'postgresql':
                with connection.cursor() as cursor:
                    cursor.execute('SET TRANSACTION READ ONLY')
            if apply:
                workspace = TaskWorkspace.objects.select_for_update().first()
                if workspace is None:
                    raise CommandError('No workspace exists.')
            if AppConfigurationRevision.objects.filter(key=RESET_KEY).exists():
                self.stdout.write(json.dumps({'alreadyApplied': True, 'changedUsers': 0}))
                return
            versions = list(TaskTodoTimelineVersion.objects.filter(is_archived=False).order_by('owner_user_id'))
            if apply:
                owners = [row.owner_user_id for row in versions]
                list(TaskUserView.objects.select_for_update().filter(owner_user_id__in=owners,
                     key='todo_timeline').order_by('owner_user_id'))
                versions = list(TaskTodoTimelineVersion.objects.select_for_update().filter(
                    is_archived=False).order_by('owner_user_id'))
            tasks = {row.pk: row for row in TaskItem.objects.filter(is_task=True, is_deleted=False)
                     .select_related('source_view').prefetch_related('assignees').order_by('pk')}
            basis = {
                'versions': list(TaskTodoTimelineVersion.objects.filter(pk__in=[v.pk for v in versions])
                                 .order_by('pk').values()),
                'origins': [(t.pk, t.created_by_user_id, t.personal_work_owner_id,
                             t.source_view.key if t.source_view_id else '', t.assignee_user_id,
                             sorted(row.user_id for row in t.assignees.all())) for t in tasks.values()],
            }
            fingerprint = digest(basis)
            if apply and (not options['expected_plan'] or options['expected_plan'] != fingerprint):
                raise CommandError('Preview is missing or data changed. Run a fresh preview before applying.')
            plans, reports = [], []
            for version in versions:
                rows, assignments = todo_timeline.state_for_date(version.owner_user_id, timezone.localdate())
                before = todo_audit.snapshot(rows, assignments)
                summary = arrange(version.owner_user_id, tasks, rows, assignments)
                if not summary['changed']:
                    continue
                reports.append({'ownerUserId': version.owner_user_id, **summary})
                plans.append((version, rows, assignments, before))
            if apply:
                for version, rows, assignments, before in plans:
                    allocate_categories(version.owner_user_id, rows, assignments)
                    todo_timeline.validate_structure(rows, assignments)
                    result = todo_timeline.save_state(version.owner_user_id, timezone.localdate(), rows, assignments, RESET_KEY)
                    TaskHistoryLog.objects.create(target_type='category', target_id=version.owner_user_id,
                        node_id='timeline:external-intake', action='timeline_external_initialized',
                        action_label='统一收纳外来任务引用', actor_user_id=RESET_KEY, actor_name='系统初始化',
                        summary='按用户确认一次性收纳两类外来任务，内容及来源位置保留',
                        details={'ownerUserId': version.owner_user_id, 'before': before,
                            'after': todo_audit.snapshot(rows, assignments), 'versionAfter': result['version'],
                            'beforeVersionRecord': json.loads(json.dumps(next(row for row in basis['versions']
                                if row['id'] == version.pk), default=str))})
                AppConfigurationRevision.objects.create(key=RESET_KEY, revision=1)
            self.stdout.write(json.dumps({'apply': apply, 'planDigest': fingerprint,
                'changedUsers': len(plans), 'movedRoots': sum(sum(row['moved'].values()) for row in reports),
                'newCategories': sum(row['newCategories'] for row in reports), 'users': reports},
                ensure_ascii=False, default=str))


if __name__ == '__main__':
    import sys
    Command().run_from_argv(['manage.py', 'initialize_personal_external', *sys.argv[1:]])
