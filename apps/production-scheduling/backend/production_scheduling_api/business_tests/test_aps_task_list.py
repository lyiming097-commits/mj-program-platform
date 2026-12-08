from copy import copy
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from uuid import uuid4
from django.db import connection
from django.test.utils import CaptureQueriesContext
from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from . import test_workshop_aps as aps_fixture
from ..workshops.aps import queries as q, task_list
from ..workshops.aps.inputs import Query
from ..workshops.aps.models import APSTaskPolicy, APSPlanItem
from ..workshops.models import WorkshopTask
from ..workshops.process_models import WorkshopExecutionStep


class APSTaskListTests(WorkshopFixtures, ProcurementTests):
    create_plan = aps_fixture.APSTests.create_plan
    plan_item = aps_fixture.APSTests.plan_item
    action = aps_fixture.APSTests.action

    def setUp(self):
        from django.utils import timezone
        from ..workshops.aps.models import APSMutex, APSResource
        from ..workshops.process_models import MaterialProcessRoute, MaterialProcessStep
        super().setUp()
        APSMutex.objects.get_or_create(key='shared')
        for code, name in q.CODES.items():
            APSResource.objects.get_or_create(code=code, defaults={'name': name, 'created_by_user_id': 'test'})
        self.setup_workshops()
        self.today = timezone.localdate()
        self.end = self.today+timedelta(days=30)
        self.ws_task, _ = self.issue()
        route = MaterialProcessRoute.objects.create(item=self.item, unit=self.item.unit, created_by_user_id='manager')
        MaterialProcessStep.objects.create(route=route, position=0, process_code='sheet_cut', piece_work_hours=1, created_by_user_id='manager')

    def clone(self, n, **changes):
        task = copy(self.ws_task)
        task.pk = uuid4()
        task.scheduling_mode, task.route_segment = 'operation', n
        for key, value in changes.items():
            setattr(task, key, value)
        task.save(force_insert=True)
        return task

    def query(self, **data):
        return self.api('post', 'workshops/aps/tasks/query', data)

    def test_global_metrics_and_group_counts_are_not_page_counts(self):
        for n in range(1, 26):
            self.clone(n, status='running' if n == 25 else 'pending')
        first = self.query(group='order')
        self.assertEqual(first['total'], 26)
        self.assertEqual(len(first['items']), 20)
        self.assertEqual(first['metrics'], {'total': 26, 'unscheduled': 26, 'running': 1, 'risk': 25})
        self.assertEqual(first['groupMeta'][0]['total'], 26)
        second = self.query(group='order', page=2)
        self.assertEqual(second['metrics'], first['metrics'])
        self.assertEqual(len(second['items']), 6)
        quick = self.query(metric='running')
        self.assertEqual(quick['total'], 1)
        self.assertEqual(quick['metrics'], first['metrics'])

    def test_draft_projection_nulls_states_priority_lock_risks_and_precision(self):
        date = self.today.isoformat()
        self.ws_task.plan_details = {'plannedStart': date, 'plannedEnd': date}
        self.ws_task.quantity = Decimal('10.000001')
        self.ws_task.completed_quantity = Decimal('0.000001')
        self.ws_task.save()
        plan = self.create_plan([{**self.plan_item(), 'start': None, 'end': None, 'priority': 2, 'locked': True}])
        data = self.query(planId=plan['id'], scheduleState='none', executionState='pending', priority='2', locked='true')
        item = data['items'][0]
        self.assertIsNone(item['start'])
        self.assertIsNone(item['end'])
        self.assertTrue(item['draftChanged'])
        self.assertEqual(item['effectivePlan']['start'], date)
        self.assertEqual(item['completedQuantity'], '0.000001')
        self.assertEqual(item['quantity'], '10.000001')
        self.assertTrue(item['locked'])
        self.assertTrue(item['canSchedule'])  # A draft lock can still be removed before publication.
        self.assertEqual(self.query(scheduleState='full')['total'], 1)
        self.assertEqual(self.query(planId=plan['id'], scheduleState='full')['total'], 0)
        self.ws_task.refresh_from_db()
        self.assertEqual(self.ws_task.plan_details['plannedStart'], date)
        self.assertFalse(APSTaskPolicy.objects.exists())

    def test_filters_sort_null_last_and_stable_ties(self):
        late = self.clone(1, required_date=self.today+timedelta(days=10))
        early = self.clone(2, required_date=self.today+timedelta(days=1))
        self.clone(3, required_date=None)
        APSTaskPolicy.objects.create(task=late, priority=2, locked=True, created_by_user_id='manager')
        by_due = self.query(sort='due')['items']
        self.assertEqual(by_due[0]['id'], str(early.pk))
        self.assertIsNone(by_due[-1]['due'])
        self.assertIsNone(self.query(sort='-due')['items'][-1]['due'])
        self.assertEqual(self.query(sort='priority')['items'][0]['id'], str(late.pk))
        self.assertEqual(self.query(locked='true')['total'], 1)
        self.assertEqual(self.query(dueStart=self.today, dueEnd=self.today+timedelta(days=2))['total'], 1)
        missing = self.query(risk='hours')['items']
        self.assertEqual(len(missing), 3)
        self.assertEqual([x['id'] for x in missing], sorted(x['id'] for x in missing))
        self.api('post', 'workshops/aps/tasks/query', {'dueStart': self.end, 'dueEnd': self.today}, status=400)

    def test_frozen_remaining_hours_and_rework_match_existing_projection(self):
        task = self.clone(1, quantity=Decimal('10.000001'), cycle=2, rework_start=1,
                          operation_totals=['10.000001', '0.000001'])
        WorkshopExecutionStep.objects.create(ledger=self.ledger, task=task, position=0, route_position=0,
            process_code='sheet_cut', name='已跳过工序', unit_hours=None, created_by_user_id='manager')
        WorkshopExecutionStep.objects.create(ledger=self.ledger, task=task, position=1, route_position=1,
            process_code='sheet_bend', name='折弯', unit_hours=None, estimate_hours='0.123456', estimate_cycle=2, created_by_user_id='manager')
        with CaptureQueriesContext(connection) as captured:
            data = self.query(sort='-hours')
        item = next(x for x in data['items'] if x['id'] == str(task.pk))
        self.assertEqual(item['remainingHours'], '1.234560')
        direct = q.row(q.prepared(q.base(self.ctx()).filter(pk=task.pk)).get(), {})
        self.assertEqual(item['remainingHours'], direct['remainingHours'])
        self.assertLess(len(captured), 25)

    def test_individual_save_preserves_entries_and_replays_idempotently(self):
        added = self.clone(1)
        plan = self.create_plan([self.plan_item()])
        payload = {'operationId': str(uuid4()), 'expectedVersion': plan['version'],
                   'name': plan['name'], 'start': plan['start'], 'end': plan['end'],
                   'items': [self.plan_item(), self.plan_item(added)]}
        path = 'workshops/aps/plans/' + plan['id']
        saved = self.api('post', path, payload)['item']
        self.assertEqual(len(saved['items']), 2)
        self.assertEqual({row['taskId'] for row in saved['items']}, {str(self.ws_task.pk), str(added.pk)})
        self.assertEqual(saved, self.api('post', path, payload)['item'])
        self.api('post', path, {**payload, 'operationId': str(uuid4())}, status=409)
        self.assertEqual(APSPlanItem.objects.filter(plan_id=plan['id']).count(), 2)
        self.api('post', path, {**payload, 'operationId': str(uuid4())}, user='outsider', status=403)
        self.ws_task.refresh_from_db()
        self.assertEqual(self.ws_task.plan_details, {})

    def test_exact_gantt_focus_beyond_first_page_and_unscheduled_pool(self):
        date = self.today.isoformat()
        for n in range(1, 26):
            self.clone(n, sequence=n, plan_details={'plannedStart': date, 'plannedEnd': date})
        target = WorkshopTask.objects.get(route_segment=25)
        data = self.api('post', 'workshops/aps/gantt/query', {'start': date, 'end': date, 'focusTaskId': str(target.pk)})
        self.assertEqual(data['page'], 2)
        self.assertIn(str(target.pk), [x['id'] for x in data['items']])
        self.assertEqual(data['focusedTaskId'], str(target.pk))
        WorkshopTask.objects.update(plan_details={})
        data = self.api('post', 'workshops/aps/gantt/query', {'focusTaskId': str(target.pk)})
        self.assertEqual(data['pool']['items'][0]['id'], str(target.pk))
        WorkshopTask.objects.filter(pk=target.pk).update(status='done')
        data = self.api('post', 'workshops/aps/gantt/query', {'focusTaskId': str(target.pk)})
        self.assertEqual(data['focusedTask']['id'], str(target.pk))
        data = self.api('post', 'workshops/aps/gantt/query', {'focusTaskId': str(uuid4())})
        self.assertTrue(data['focusMissing'])

    def test_material_unknown_is_not_confirmed_shortage(self):
        task = NS(status='pending', assembly_line_id=None, feeding_lines=task_list.Rows())
        line = NS(pk=uuid4(), task_id=uuid4(), quantity=Decimal('2'), plan=NS(source_signature='a',
            owner=NS(source_signature='a', facts={})))
        task.feeding_lines.append(line)
        self.assertEqual(task_list.material(task), ('材料待核对', 'material'))
        line.plan.owner.facts = {'consumedQuantity': '0', 'productionConsumptions': []}
        self.assertEqual(task_list.material(task), ('实领未齐', 'shortage'))
        line.plan.owner.facts = {'consumedQuantity': '2', 'productionConsumptions': [
            {'taskId': str(line.task_id), 'feedingLineId': str(line.pk), 'consumedQuantity': '2'}]}
        self.assertEqual(task_list.material(task), ('直接投料已实领', ''))
        line.plan.owner.source_signature = 'stale'
        self.assertEqual(task_list.material(task), ('材料待核对', 'material'))

    def test_query_count_does_not_grow_per_task(self):
        serializer = Query(data={})
        serializer.is_valid(raise_exception=True)
        with CaptureQueriesContext(connection) as small:
            task_list.page(self.ctx(), serializer.validated_data)
        for n in range(1, 27):
            self.clone(n)
        with CaptureQueriesContext(connection) as large:
            data = task_list.page(self.ctx(), serializer.validated_data)
        self.assertEqual(data['total'], 27)
        self.assertEqual(len(data['items']), 20)
        self.assertLessEqual(len(large), len(small)+2)
