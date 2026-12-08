"""Gantt page contracts: real document links, bounded hydration and shared loads."""
from copy import copy
from datetime import timedelta
from uuid import uuid4
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from .sheet_fixtures import production_document
from . import test_workshop_aps as aps_fixture
from ..workshops.aps.models import APSCalendarDay, APSResource, APSTaskPolicy
from ..workshops.process_models import MaterialProcessRoute, MaterialProcessStep, WorkshopExecutionStep
from ..workshops.aps import gantt
from ..workshops.aps.inputs import Query


class GanttQueryTests(WorkshopFixtures, ProcurementTests):
    create_plan = aps_fixture.APSTests.create_plan
    plan_item = aps_fixture.APSTests.plan_item

    def setUp(self):
        super().setUp()
        self.setup_workshops()
        self.today = timezone.localdate()
        self.end = self.today + timedelta(days=30)
        self.ws_task, _ = self.issue()
        route = MaterialProcessRoute.objects.create(item=self.item, unit=self.item.unit, created_by_user_id='manager')
        MaterialProcessStep.objects.create(route=route, position=0, process_code='sheet_cut', piece_work_hours=1, created_by_user_id='manager')
        APSResource.objects.update(confirmed=True, staff=2, daily_hours='8', weekdays=list(range(7)))

    def clone(self, n, **changes):
        task = copy(self.ws_task)
        task.pk, task.scheduling_mode, task.route_segment, task.sequence = uuid4(), 'operation', n, n
        for key, value in changes.items():
            setattr(task, key, value)
        task.save(force_insert=True)
        return task

    def read(self, name='gantt/query', **data):
        return self.api('post', 'workshops/aps/'+name, data)

    def test_pool_is_independently_paged_sorted_and_draft_aware(self):
        for n in range(1, 46):
            task = self.clone(n, required_date=self.today+timedelta(days=n%7))
            if n == 45:
                APSTaskPolicy.objects.create(task=task, priority=2, created_by_user_id='manager')
        first = self.read('gantt/pool/query')
        second = self.read('gantt/pool/query', page=2)
        self.assertEqual(first['total'], 46)
        self.assertEqual(len(first['items']), 20)
        self.assertEqual(first['items'][0]['priority'], 2)
        self.assertFalse({x['id'] for x in first['items']} & {x['id'] for x in second['items']})
        plan = self.create_plan([self.plan_item()])
        self.assertEqual(self.read('gantt/pool/query', planId=plan['id'])['total'], 45)
        self.assertEqual(self.read('gantt/pool/query', executionState='running')['total'], 0)
        self.api('post', 'workshops/aps/gantt/pool/query', {}, user='outsider', status=403)

    def test_multiple_real_sheet_references_search_and_legacy_compatibility(self):
        task = self.ws_task
        production_document('X-GANTT-1', task.procurement_task, task.workshop,
            [(task.production_line, [task])], issued_at=timezone.now())
        other = self.clone(1)
        production_document('X-GANTT-2', other.procurement_task, other.workshop,
            [(other.production_line, [other])], issued_at=timezone.now())
        production_document('X-NOT-ISSUED', task.procurement_task, task.workshop, [(task.production_line, [])])
        original = self.read(q='X-GANTT-1')
        row = original['pool']['items'][0]
        self.assertEqual([x['number'] for x in row['sheetRefs']], ['X-GANTT-1'])
        self.assertEqual(row['sheetRefs'][0]['productionNumber'], task.production_line.order.number)
        self.assertEqual(self.read(q=task.production_line.order.number)['pool']['total'], 2)
        self.assertEqual(self.read(q='X-NOT-ISSUED')['pool']['total'], 0)
        self.assertEqual(self.read(includePool=False)['pool'], {'items': [], 'total': 2})
        self.assertEqual(len(original['pool']['items']), 1)

    def test_dependency_dates_follow_draft_not_same_name(self):
        other = self.clone(1, predecessor=self.ws_task)
        unrelated = self.clone(2)
        plan = self.create_plan([{**self.plan_item(), 'start': self.today+timedelta(days=2),
                                 'end': self.today+timedelta(days=3)}])
        rows = self.read('gantt/pool/query', planId=plan['id'])['items']
        dependency = next(x for x in rows if x['id'] == str(other.pk))['dependencies'][0]
        self.assertEqual(dependency['id'], str(self.ws_task.pk))
        self.assertEqual(dependency['start'], (self.today+timedelta(days=2)).isoformat())
        self.assertEqual(next(x for x in rows if x['id'] == str(unrelated.pk))['dependencies'], [])
        self.assertEqual(self.read(planId=plan['id'])['items'][0]['dependencies'][0]['id'], str(other.pk))

    def test_calendar_override_transfer_unknown_and_full_scope_load(self):
        task = self.clone(1, plan_details={'plannedStart': self.today.isoformat(), 'plannedEnd': self.today.isoformat(),
                                        'materialReadyDate': (self.today+timedelta(days=2)).isoformat()})
        WorkshopExecutionStep.objects.create(ledger=self.ledger, task=task, position=0, route_position=0,
            process_code='sheet_cut', name='下料', unit_hours='0.123456', created_by_user_id='manager')
        self.clone(2, plan_details={'plannedStart': self.today.isoformat(), 'plannedEnd': self.today.isoformat()})
        resource = APSResource.objects.get(code='sheet')
        APSCalendarDay.objects.create(resource=resource, date=self.today, staff=1, daily_hours=0,
            reason='隔离停工', created_by_user_id='manager')
        data = self.read('capacity/query', start=self.today, end=self.today, q='不匹配任何任务')
        day = next(x for x in data['items'] if x['workshop']=='sheet')
        self.assertEqual(day['selected'], '0.000000')
        self.assertGreater(float(day['used']), 0)
        self.assertEqual(day['unknown'], 1)
        self.assertTrue(day['overloaded'])
        self.assertFalse(day['isWorkingDay'])
        self.assertEqual(day['calendarSource'], 'override')
        row = self.read(focusTaskId=str(task.pk))['items'][0]
        self.assertEqual(row['materialReadyDate'], (self.today+timedelta(days=2)).isoformat())
        self.assertTrue(any(x['code']=='material' for x in row['riskDetails']))

    def test_query_count_does_not_grow_per_row_or_sheet_link(self):
        serializer = Query(data={})
        serializer.is_valid(raise_exception=True)
        production_document('X-COUNT', self.ws_task.procurement_task, self.ws_task.workshop,
            [(self.ws_task.production_line, [self.ws_task])], issued_at=timezone.now())
        with CaptureQueriesContext(connection) as small:
            gantt.pool_page(self.ctx(), serializer.validated_data)
        for n in range(1, 25):
            task = self.clone(n)
            production_document('X-COUNT-'+str(n), task.procurement_task, task.workshop,
                [(task.production_line, [task])], issued_at=timezone.now())
        with CaptureQueriesContext(connection) as large:
            result = gantt.pool_page(self.ctx(), serializer.validated_data)
        self.assertEqual(result['total'], 25)
        self.assertLessEqual(len(large), len(small)+2)

    def calendar(self, **data):
        return self.read('gantt/calendar/query', workshop='sheet', start=self.today, end=self.today+timedelta(days=6), **data)

    def test_calendar_complete_daily_counts_preview_order_dedup_and_focus(self):
        tasks = [self.clone(n, required_date=self.today+timedelta(days=n%3), plan_details={
            'plannedStart': self.today.isoformat(), 'plannedEnd': (self.today+timedelta(days=2)).isoformat()})
            for n in range(1, 29)]
        APSTaskPolicy.objects.create(task=tasks[9], priority=2, created_by_user_id='manager')
        ordinary = self.calendar()
        self.assertEqual(ordinary['total'], 28)
        self.assertEqual([x['total'] for x in ordinary['days']], [28,28,28,0,0,0,0])
        self.assertEqual(len(ordinary['items']), 5)
        self.assertEqual(ordinary['days'][0]['taskIds'][0], str(tasks[9].pk))
        self.assertEqual(len({x['id'] for x in ordinary['items']}), 5)
        focus = tasks[-1]
        located = self.calendar(focusTaskId=str(focus.pk))
        self.assertEqual(located['total'], 28)
        self.assertEqual(located['focusedTaskId'], str(focus.pk))
        for day in located['days'][:3]:
            self.assertEqual(len(day['taskIds']), 5)
            self.assertIn(str(focus.pk), day['taskIds'])
        first = self.read(start=self.today, end=self.today, workshop='sheet', sort='calendar', includePool=False)
        second = self.read(start=self.today, end=self.today, workshop='sheet', sort='calendar', page=2, includePool=False)
        self.assertEqual(first['total'], 28)
        self.assertEqual([x['id'] for x in first['items'][:5]], ordinary['days'][0]['taskIds'])
        self.assertEqual(len(second['items']), 8)
        self.assertFalse({x['id'] for x in first['items']} & {x['id'] for x in second['items']})

    def test_calendar_draft_projection_filters_and_unscheduled_focus(self):
        plan = self.create_plan([{**self.plan_item(), 'start': self.today, 'end': self.today+timedelta(days=3)}])
        effective = self.calendar()
        self.assertEqual(effective['total'], 0)
        drafted = self.calendar(planId=plan['id'])
        self.assertEqual(drafted['total'], 1)
        self.assertEqual(drafted['planVersion'], plan['version'])
        self.assertEqual([x['total'] for x in drafted['days']], [1,1,1,1,0,0,0])
        self.assertEqual(self.calendar(planId=plan['id'], executionState='running')['total'], 0)
        unscheduled = self.calendar(focusTaskId=str(self.ws_task.pk))
        self.assertEqual(unscheduled['focusedTask']['id'], str(self.ws_task.pk))
        self.assertEqual(unscheduled['total'], 0)
        self.assertEqual(unscheduled['items'], [])
        self.assertTrue(self.calendar(focusTaskId=str(uuid4()))['focusMissing'])

    def test_calendar_requires_workshop_authorization_and_bounded_range(self):
        self.api('post', 'workshops/aps/gantt/calendar/query', {}, status=400)
        self.api('post', 'workshops/aps/gantt/calendar/query', {'workshop':''}, status=400)
        self.api('post', 'workshops/aps/gantt/calendar/query', {'workshop':'sheet'}, user='outsider', status=403)
        self.api('post', 'workshops/aps/gantt/calendar/query', {'workshop':'sheet','start':self.today,'end':self.today+timedelta(days=366)}, status=400)
        self.assertEqual(self.read('gantt/calendar/query', workshop='electronics')['total'], 0)

    def test_calendar_query_count_independent_of_days_and_tasks(self):
        from ..workshops.aps.inputs import CalendarQuery
        def data(span):
            serializer = CalendarQuery(data={'workshop':'sheet','start':self.today,'end':self.today+timedelta(days=span)})
            serializer.is_valid(raise_exception=True)
            return serializer.validated_data
        self.clone(1, plan_details={'plannedStart':self.today.isoformat(),'plannedEnd':self.end.isoformat()})
        with CaptureQueriesContext(connection) as small:
            gantt.calendar(self.ctx(), data(0))
        for n in range(2, 62):
            self.clone(n, plan_details={'plannedStart':self.today.isoformat(),'plannedEnd':self.end.isoformat()})
        with CaptureQueriesContext(connection) as large:
            result = gantt.calendar(self.ctx(), data(30))
        self.assertEqual(result['total'], 61)
        self.assertEqual(len(result['items']), 5)
        self.assertLessEqual(len(large), len(small)+2)

    def test_calendar_locates_authorized_other_workshop_without_counting_it(self):
        from ..workshops.models import Workshop
        wood = self.clone(1, workshop=Workshop.objects.get(ledger=self.ledger, code='wood'), plan_details={
            'plannedStart':self.today.isoformat(), 'plannedEnd':self.today.isoformat()})
        response = self.calendar(focusTaskId=str(wood.pk))
        self.assertEqual(response['focusedTaskId'], str(wood.pk))
        self.assertEqual(response['focusedTask']['workshop'], 'wood')
        self.assertEqual(response['total'], 0)
        self.assertEqual(response['items'], [])
        self.assertTrue(all(x['total']==0 and not x['taskIds'] for x in response['days']))
