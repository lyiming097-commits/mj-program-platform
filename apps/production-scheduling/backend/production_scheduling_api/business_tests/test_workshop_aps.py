from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
from unittest.mock import patch
from django.utils import timezone
from django.test.utils import CaptureQueriesContext, override_settings
from django.db import connection
from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from ..workshops.aps.models import APSResource, APSPlan, APSCalendarDay, APSTransfer, APSMutex, APSTaskPolicy, APSCommand
from ..workshops.process_models import MaterialProcessRoute, MaterialProcessStep
from ..workshops.aps import queries as q, services as aps_services
from ..shared.errors import DomainError


class APSTests(WorkshopFixtures, ProcurementTests):
    def setUp(self):
        super().setUp()
        # TransactionTestCase suites flush seed rows; keepdb runs must still
        # construct the same three unconfirmed resources as migration 0079.
        APSMutex.objects.get_or_create(key='shared')
        for code, name in q.CODES.items():
            APSResource.objects.get_or_create(code=code, defaults={'name': name, 'created_by_user_id': 'test'})
        self.setup_workshops()
        self.today = timezone.localdate()
        self.end = self.today + timedelta(days=30)
        self.ws_task, _ = self.issue()
        route = MaterialProcessRoute.objects.create(item=self.item, unit=self.item.unit, enabled=True, created_by_user_id='manager')
        MaterialProcessStep.objects.create(route=route, position=0, process_code='cutting', piece_work_hours=Decimal('1'), created_by_user_id='manager')
        # Use the real process catalog key for the existing sheet workshop.
        from .process_fixtures import SAMPLES
        step = route.steps.get()
        step.process_code = next(code for code, value in SAMPLES.items() if value[0] == 'sheet')
        step.save()

    def confirm(self, staff=2):
        for obj in APSResource.objects.all():
            self.api('post', f'workshops/aps/resources/{obj.pk}', {'operationId': str(uuid4()), 'expectedVersion': str(obj.row_version),
                'staff': staff, 'dailyHours': '8', 'weekdays': list(range(7)), 'confirmed': True})

    def create_plan(self, items=None):
        return self.api('post', 'workshops/aps/plans', {'operationId': str(uuid4()), 'name': '测试排程',
            'start': self.today, 'end': self.end, 'items': items or []})['item']

    def plan_item(self, task=None):
        task = task or self.ws_task
        return {'taskId': str(task.pk), 'start': self.today, 'end': self.today, 'priority': 0, 'locked': False}

    def action(self, plan, action, user='manager', status=200, **kwargs):
        return self.api('post', f"workshops/aps/plans/{plan['id']}/{action}", {
            'operationId': str(uuid4()), 'expectedVersion': plan['version'], **kwargs}, user=user, status=status)

    def test_additive_queries_permissions_and_legacy_config_independence(self):
        before = self.ws_task.workshop.staff
        self.confirm(3)
        self.ws_task.workshop.refresh_from_db()
        self.assertEqual(before, self.ws_task.workshop.staff)
        data = self.api('post', 'workshops/aps/tasks/query', {})
        self.assertEqual(data['total'], 1)
        self.assertEqual(data['items'][0]['executionState'], 'pending')
        self.api('post', 'workshops/aps/tasks/query', {}, user='outsider', status=403)
        self.assertEqual(self.api('get', 'workshops/aps/context')['item']['resources'][0]['confirmed'], True)

    @override_settings(APS_AUTO_SCHEDULING_ENABLED=True)
    def test_calendar_required_auto_publish_and_atomic_legacy_projection(self):
        plan = self.create_plan()
        self.action(plan, 'auto', status=400)
        self.confirm()
        plan = self.create_plan()
        plan = self.action(plan, 'auto')['item']
        self.assertEqual(len(plan['items']), 1)
        self.ws_task.refresh_from_db()
        self.assertEqual(self.ws_task.plan_details, {})
        result = self.action(plan, 'publish')['item']
        self.assertEqual(result['status'], 'published')
        self.ws_task.refresh_from_db()
        self.assertEqual(self.ws_task.plan_details['plannedStart'], self.today.isoformat())
        self.assertEqual(self.ws_task.status, 'scheduled')
        rows = self.api('post', 'workshops/aps/capacity/query', {'start': self.today, 'end': self.today})['items']
        self.assertEqual(Decimal(next(x['used'] for x in rows if x['workshop']=='sheet')), Decimal('10'))

    def test_legacy_date_change_invalidates_draft_without_changing_legacy_rules(self):
        self.confirm()
        plan = self.create_plan([self.plan_item()])
        self.task_command(self.ws_task, 'plan', plannedStart=self.today.isoformat())
        result = self.action(plan, 'publish', status=409)
        self.assertEqual(result['code'], 'APS_BASELINE_CONFLICT')
        self.assertEqual(APSPlan.objects.get(pk=plan['id']).status, 'draft')



    def test_transfer_conservation_overdraft_and_calendar_rollback(self):
        self.confirm(2)
        source = APSResource.objects.get(code='sheet')
        target = APSResource.objects.get(code='wood')
        payload = {'operationId': str(uuid4()), 'sourceId': str(source.pk), 'targetId': str(target.pk),
            'start': self.today, 'end': self.today, 'staff': 1, 'dailyHours': '4', 'reason': '临时支援'}
        self.api('post', 'workshops/aps/transfers', payload)
        facts = q.CapacityFacts(self.today, self.today)
        self.assertEqual(facts.available('sheet', self.today), Decimal('12'))
        self.assertEqual(facts.available('wood', self.today), Decimal('20'))
        self.api('post', 'workshops/aps/transfers', {**payload, 'operationId': str(uuid4()), 'staff': 2}, status=400)
        self.assertEqual(APSTransfer.objects.count(), 1)
        source.refresh_from_db()
        self.api('post', 'workshops/aps/calendars', {'operationId': str(uuid4()), 'resourceId': str(source.pk), 'expectedVersion': str(source.row_version),
            'date': self.today, 'staff': 0, 'dailyHours': '8', 'reason': '请假'}, status=400)
        self.assertEqual(APSCalendarDay.objects.count(), 0)

    def test_draft_publication_preserves_history_and_rejects_old_version(self):
        self.confirm()
        plan = self.create_plan([self.plan_item()])
        self.action(plan, 'publish')
        current = self.api('get', f"workshops/aps/plans/{plan['id']}")['item']
        self.assertEqual(current['status'], 'published')
        self.assertEqual(len(current['history']), 1)
        self.assertEqual(len(current['items']), 1)
        self.action(current, 'publish', status=409)

    @override_settings(MIDDLEWARE=[])
    def test_removed_bulk_and_restore_endpoints_are_404_and_cannot_publish(self):
        from django.test import Client
        self.confirm()
        plan = self.create_plan([self.plan_item()])
        for suffix in ('master-tasks/include-preview', 'production-sheets/include-preview',
                       f"plans/{plan['id']}/include", f"plans/{plan['id']}/restore", f"plans/{plan['id']}/validate"):
            response = Client().post('/api/production-scheduling/workshops/aps/' + suffix,
                                     data={'operationId': str(uuid4()), 'expectedVersion': plan['version']},
                                     content_type='application/json')
            self.assertEqual(response.status_code, 404, suffix)
        self.assertEqual(APSPlan.objects.count(), 1)
        current = self.api('get', f"workshops/aps/plans/{plan['id']}")['item']
        self.assertEqual(current['status'], 'draft')
        self.assertEqual(current['items'], plan['items'])
        self.ws_task.refresh_from_db()
        self.assertFalse(self.ws_task.plan_details.get('plannedStart'))

    def test_page_projection_has_bounded_queries(self):
        with CaptureQueriesContext(connection) as capture:
            q.task_page(self.ctx(), {'page':1, 'pageSize':20})
        self.assertLess(len(capture), 12)

    def test_legacy_ledger_filter_is_ignored_and_all_tasks_share_capacity(self):
        second, _ = self.issue()
        self.confirm()
        for task in [self.ws_task, second]:
            self.task_command(task, 'plan', plannedStart=self.today.isoformat(), plannedEnd=self.today.isoformat())
        result = self.api('post', 'workshops/aps/capacity/query', {
            'start': self.today, 'end': self.today, 'ledgerIds': [str(self.other.pk)]})
        sheet = next(x for x in result['items'] if x['workshop']=='sheet')
        self.assertEqual(Decimal(sheet['used']), Decimal('20'))
        self.assertEqual(Decimal(sheet['selected']), Decimal('20'))
        self.assertTrue(sheet['overloaded'])

    def test_remaining_hours_are_per_operation_not_final_quantity(self):
        task = self.ws_task
        task.scheduling_mode = 'operation'
        task.operation_totals = ['4.000001', '1.000001']
        task.save()
        for position, hours in [(0, '0.25'), (1, '0.75')]:
            task.execution_steps.create(ledger=task.ledger, position=position, route_position=position,
                process_code='cutting', name='测试工序', unit_hours=hours, created_by_user_id='manager')
        loaded = q.prepared(q.base(self.ctx()).filter(pk=task.pk)).get()
        self.assertEqual(q.remaining(loaded, {}), Decimal('8.24999900'))

    def test_manual_predecessor_move_can_overlap_fixed_successor(self):
        first = self.ws_task
        successor, _ = self.issue(['wood'])
        successor.predecessor = first
        successor.save()
        self.confirm()
        self.task_command(successor, 'plan', plannedStart=(self.today+timedelta(days=1)).isoformat(),
                          plannedEnd=(self.today+timedelta(days=2)).isoformat())
        item = self.plan_item()
        item['end'] = self.today + timedelta(days=2)
        plan = self.create_plan([item])
        published = self.action(plan, 'publish', user='buyer')['item']
        self.assertEqual(published['status'], 'published')
        self.assertEqual(published['validation'], {})
        successor.refresh_from_db()
        self.assertEqual(successor.plan_details['plannedStart'], (self.today+timedelta(days=1)).isoformat())

    def test_pagination_query_count_stays_constant_as_page_grows(self):
        for _ in range(3):
            self.issue()
        counts = []
        for size in [1, 20]:
            with CaptureQueriesContext(connection) as capture:
                result = q.task_page(self.ctx(), {'page':1, 'pageSize':size})
            counts.append(len(capture))
            self.assertEqual(result['total'], 4)
        self.assertEqual(counts[0], counts[1])

    def test_gantt_uses_draft_interval_instead_of_old_window(self):
        self.task_command(self.ws_task, 'plan', plannedStart=self.today.isoformat(), plannedEnd=self.today.isoformat())
        item = self.plan_item()
        item['start'] = item['end'] = self.today + timedelta(days=5)
        plan = self.create_plan([item])
        data = {'start': self.today, 'end': self.today, 'planId': plan['id']}
        self.assertEqual(self.api('post', 'workshops/aps/gantt/query', data)['total'], 0)
        data['start'] = data['end'] = item['start']
        result = self.api('post', 'workshops/aps/gantt/query', data)
        self.assertEqual(result['total'], 1)
        self.assertEqual(result['items'][0]['start'], item['start'].isoformat())
        self.assertEqual(result['pool']['total'], 0)

    @override_settings(APS_AUTO_SCHEDULING_ENABLED=True)
    def test_explicit_auto_invalid_ids_does_not_mutate_draft(self):
        self.confirm()
        plan = self.create_plan([self.plan_item()])
        self.action(plan, 'auto', taskIds=[str(uuid4())], replace=True, status=409)
        current = self.api('get', f"workshops/aps/plans/{plan['id']}")['item']
        self.assertEqual(current['version'], plan['version'])
        self.assertEqual(current['items'], plan['items'])

    @override_settings(APS_AUTO_SCHEDULING_ENABLED=True)
    def test_daily_override_priority_zero_capacity_and_missing_auto(self):
        self.confirm()
        obj = APSResource.objects.get(code='sheet')
        self.api('post', 'workshops/aps/calendars', {'operationId': str(uuid4()), 'resourceId': str(obj.pk),
            'expectedVersion': str(obj.row_version), 'date': self.today, 'staff': 0, 'dailyHours': '8', 'reason': '停工'})
        self.assertEqual(q.CapacityFacts(self.today, self.today).available('sheet', self.today), 0)
        plan = self.action(self.create_plan(), 'auto')['item']
        self.assertEqual(plan['items'][0]['start'], (self.today+timedelta(days=1)).isoformat())
        MaterialProcessStep.objects.all().update(piece_work_hours=None)
        plan = self.action(self.create_plan(), 'auto')['item']
        self.assertEqual(plan['items'], [])
        self.assertEqual(plan['skipped'][0]['reason'], '缺少工时')

    def test_rework_ignores_completed_earlier_operations(self):
        task = self.ws_task
        task.scheduling_mode, task.cycle, task.rework_start = 'operation', 2, 1
        task.operation_totals = ['10', '1.000001']
        task.save()
        for position in [0, 1]:
            task.execution_steps.create(ledger=task.ledger, position=position, route_position=position,
                process_code='cutting', name='返工工序', unit_hours=None if position == 0 else '0.75', created_by_user_id='manager')
        loaded = q.prepared(q.base(self.ctx()).filter(pk=task.pk)).get()
        self.assertEqual(q.remaining(loaded, {}), Decimal('6.74999925'))

    def test_business_denial_precedes_resource_lookup(self):
        obj = APSResource.objects.get(code='sheet')
        payload = {'operationId': str(uuid4()), 'expectedVersion': str(obj.row_version), 'staff': 1,
                   'dailyHours': '8', 'weekdays': [0], 'confirmed': True}
        self.api('post', f'workshops/aps/resources/{uuid4()}', payload, user='outsider', status=403)

    def test_transfer_preview_is_read_only_and_cancel_restores_capacity(self):
        self.confirm()
        source, target = [APSResource.objects.get(code=code) for code in ['sheet', 'wood']]
        payload = {'sourceId': str(source.pk), 'targetId': str(target.pk), 'start': self.today,
                   'end': self.today, 'staff': 1, 'dailyHours': '4', 'reason': '影响预览'}
        preview = self.api('post', 'workshops/aps/transfers/preview', payload)['item']
        self.assertTrue(preview['valid'])
        self.assertEqual(Decimal(preview['items'][0]['after']), Decimal('12'))
        self.assertEqual(APSTransfer.objects.count(), 0)
        created = self.api('post', 'workshops/aps/transfers', {**payload, 'operationId': str(uuid4())})['item']
        self.api('post', 'workshops/aps/transfers/'+created['id'], {**payload, 'operationId': str(uuid4()),
            'expectedVersion': created['version'], 'cancelled': True})
        self.assertEqual(q.CapacityFacts(self.today, self.today).available('sheet', self.today), Decimal('16'))
        self.assertEqual(self.api('get', 'workshops/aps/calendars')['history'][0]['action'], 'aps.resource')

    def test_exception_close_keeps_owner_notes_and_version_guard(self):
        payload = {'operationId': str(uuid4()), 'title': '待齐料', 'kind': 'material',
                   'ownerUserId': 'buyer', 'taskId': str(self.ws_task.pk), 'note': '联系仓库确认'}
        created = self.api('post', 'workshops/aps/exceptions', payload)['item']
        closed = self.api('post', 'workshops/aps/exceptions/'+created['id'], {**payload,
            'operationId': str(uuid4()), 'expectedVersion': created['version'], 'status': 'closed', 'note': '已核对实领'})['item']
        self.assertEqual(closed['status'], 'closed')
        self.assertEqual([x['note'] for x in closed['notes']], ['联系仓库确认', '已核对实领'])
        self.api('post', 'workshops/aps/exceptions/'+created['id'], {**payload,
            'operationId': str(uuid4()), 'expectedVersion': created['version']}, status=409)

    def test_normal_purchaser_can_publish_with_optional_explanation(self):
        self.confirm()
        plan = self.create_plan([self.plan_item()])
        result = self.action(plan, 'publish', user='buyer', reason='正常排程备注')['item']
        self.assertEqual(result['status'], 'published')


    def test_exception_task_and_manual_pages_are_independent(self):
        from ..workshops.models import WorkshopTask
        values = {f.attname: getattr(self.ws_task, f.attname) for f in WorkshopTask._meta.concrete_fields
                  if f.name not in ('id', 'created_at', 'updated_at')}
        WorkshopTask.objects.bulk_create([WorkshopTask(**{**values, 'scheduling_mode': 'operation', 'route_segment': i+1}) for i in range(20)])
        result = self.api('post', 'workshops/aps/exceptions/query', {'page': 99, 'riskPage': 2})
        self.assertEqual(result['page'], 1)
        self.assertEqual(result['taskPage']['page'], 2)
        self.assertEqual(len(result['taskPage']['items']), 1)


    def test_automatic_suspended_rejects_requests_and_historical_replay(self):
        self.confirm()
        plan = self.create_plan([self.plan_item()])
        path = f"workshops/aps/plans/{plan['id']}/auto"
        payload = {'operationId': str(uuid4()), 'expectedVersion': plan['version']}
        self.assertFalse(self.api('get', 'workshops/aps/context')['item']['scheduling']['automaticEnabled'])
        denied = self.api('post', path, payload, status=409)
        self.assertEqual(denied['code'], 'APS_AUTO_SCHEDULING_DISABLED')
        self.api('post', path, {**payload, 'taskIds': [self.ws_task.pk], 'replace': True}, status=409)
        current = self.api('get', f"workshops/aps/plans/{plan['id']}")['item']
        self.assertEqual(current['version'], plan['version'])
        self.assertEqual(current['items'], plan['items'])
        with self.settings(APS_AUTO_SCHEDULING_ENABLED=True):
            self.api('post', path, payload)
        # Replaying an old successful operation must also be denied.
        denied = self.api('post', path, payload, status=409)
        self.assertEqual(denied['code'], 'APS_AUTO_SCHEDULING_DISABLED')
        self.api('post', path, payload, user='outsider', status=403)
        with self.assertRaises(DomainError) as error:
            aps_services.auto_schedule(self.ctx(), APSPlan.objects.get(pk=plan['id']), {})
        self.assertEqual(error.exception.code, 'APS_AUTO_SCHEDULING_DISABLED')

    def test_manual_publish_without_capacity_keeps_measured_demand(self):
        plan = self.create_plan([self.plan_item()])
        # The optional load view still reports facts; publication does not call it.
        rows = self.api('post', 'workshops/aps/capacity/query', {'start': self.today, 'end': self.today})['items']
        row = next(x for x in rows if x['workshop'] == 'sheet')
        self.assertFalse(row['confirmed'])
        with patch.object(q, 'loads', side_effect=AssertionError('Publication must not calculate shared capacity')):
            published = self.action(plan, 'publish', user='buyer')['item']
        self.assertEqual(published['status'], 'published')
        self.assertEqual(published['validation'], {})
        self.assertFalse(published['requiresOverride'])
        self.ws_task.refresh_from_db()
        self.assertEqual(self.ws_task.plan_details['plannedStart'], self.today.isoformat())

    def test_manual_publish_allows_missing_hours_and_overload_without_approval(self):
        for confirmed in [False, True]:
            with self.subTest(confirmed=confirmed):
                task, _ = self.issue()
                APSResource.objects.update(confirmed=confirmed, staff=1, daily_hours=8, weekdays=list(range(7)))
                MaterialProcessStep.objects.all().update(piece_work_hours=1 if confirmed else None)
                plan = self.create_plan([self.plan_item(task)])
                with patch.object(q, 'loads', side_effect=AssertionError('No capacity gate')):
                    result = self.action(plan, 'publish', user='buyer')['item']
                self.assertEqual(result['status'], 'published')
                self.assertEqual(result['overrideReason'], '')
                self.assertEqual(result['validation'], {})
                self.assertFalse(result['requiresOverride'])

    def test_confirmed_closed_calendar_allows_manual_publish(self):
        self.confirm()
        APSResource.objects.filter(code='sheet').update(weekdays=[])
        plan = self.create_plan([self.plan_item()])
        self.assertEqual(self.action(plan, 'publish', user='buyer')['item']['status'], 'published')

    def test_manual_publish_allows_dependency_overlap_material_and_delivery_risks(self):
        successor, _ = self.issue(['wood'])
        successor.predecessor = self.ws_task
        successor.required_date = self.today-timedelta(days=1)
        successor.plan_details = {'materialReadyDate': (self.today+timedelta(days=7)).isoformat()}
        successor.save()
        first = self.plan_item()
        first['end'] = self.today+timedelta(days=2)
        plan = self.create_plan([first, self.plan_item(successor)])
        published = self.action(plan, 'publish', user='buyer')['item']
        self.assertEqual(published['validation'], {})
        successor.refresh_from_db()
        self.assertEqual(successor.plan_details['plannedStart'], self.today.isoformat())
        self.assertEqual(successor.plan_details['materialReadyDate'], (self.today+timedelta(days=7)).isoformat())

    def test_publish_keeps_empty_date_scope_version_and_permission_guards(self):
        self.action(self.create_plan(), 'publish', status=400)
        plan = self.create_plan([self.plan_item()])
        self.action(plan, 'publish', user='outsider', status=403)
        self.api('post', f"workshops/aps/plans/{plan['id']}/publish", {
            'operationId': str(uuid4()), 'expectedVersion': 'wrong'}, status=409)
        obj = APSPlan.objects.get(pk=plan['id'])
        for start, end in [(None, self.today), (self.today, None),
                           (self.today+timedelta(days=1), self.today),
                           (self.today-timedelta(days=1), self.today)]:
            with self.subTest(start=start, end=end):
                obj.items.update(start=start, end=end)
                self.action(plan, 'publish', status=400)
                self.ws_task.refresh_from_db()
                self.assertEqual(self.ws_task.plan_details, {})
        obj.refresh_from_db()
        self.assertEqual(obj.status, 'draft')
        self.assertEqual(obj.history, [])

    def test_publish_keeps_started_done_and_locked_task_guards(self):
        for state in ['running', 'done', 'handed_off', 'locked', 'partial-report', 'cancelled']:
            with self.subTest(state=state):
                task, _ = self.issue()
                if state == 'locked':
                    APSTaskPolicy.objects.create(task=task, locked=True, created_by_user_id='test')
                elif state == 'partial-report':
                    task.reports.create(ledger=task.ledger, cycle=task.cycle, operation_index=0,
                        operation_name='部分报工', quantity='0.000001', worker_user_id='production',
                        worker_name='production', created_by_user_id='test')
                else:
                    task.status = state
                    task.save()
                # Construct an existing draft directly so this tests publication,
                # not the independent guard in draft editing.
                plan = APSPlan.objects.create(name='旧草案', start=self.today, end=self.end,
                    base_token=q.baseline(self.ctx()), created_by_user_id='test')
                plan.items.create(task=task, start=self.today, end=self.today, created_by_user_id='test')
                row = aps_services.plan_row(plan, True)
                self.action(row, 'publish', status=404 if state == 'cancelled' else 409)
                plan.refresh_from_db()
                self.assertEqual(plan.status, 'draft')
                task.refresh_from_db()
                self.assertFalse(task.plan_details.get('plannedStart'))

    def test_publish_replay_history_and_atomic_rollback(self):
        plan = self.create_plan([self.plan_item()])
        operation = str(uuid4())
        path = f"workshops/aps/plans/{plan['id']}/publish"
        payload = {'operationId': operation, 'expectedVersion': plan['version'], 'reason': ''}
        saved = self.api('post', path, payload, user='buyer')['item']
        self.assertEqual(self.api('post', path, payload, user='buyer')['item'], saved)
        self.api('post', path, {**payload, 'reason': 'different'}, user='buyer', status=409)
        self.api('post', path, payload, user='outsider', status=403)
        # Old persisted receipts remain immutable but no longer require approval
        # on an authorized identical replay.
        command = APSCommand.objects.get(operation_id=operation)
        command.result = {**command.result, 'requiresOverride': True}
        command.save()
        self.assertEqual(self.api('post', path, payload, user='buyer')['item'], command.result)
        obj = APSPlan.objects.get(pk=plan['id'])
        obj.validation = {'errors': ['historical'], 'overrides': [{'kind': 'overload'}]}
        obj.override_reason = '历史审批原因'
        obj.save()
        historical = self.api('get', f"workshops/aps/plans/{plan['id']}")['item']
        self.assertEqual(historical['validation'], obj.validation)
        self.assertEqual(historical['overrideReason'], obj.override_reason)
        self.assertEqual(len(historical['history']), 1)
        task, _ = self.issue()
        draft = self.create_plan([self.plan_item(task)])
        def fail_after_write(*args, **kwargs):
            original(*args, **kwargs)
            raise DomainError('隔离注入写入失败')
        original = aps_services.planning.save_plan
        with patch.object(aps_services.planning, 'save_plan', side_effect=fail_after_write):
            self.action(draft, 'publish', status=400)
        task.refresh_from_db()
        obj = APSPlan.objects.get(pk=draft['id'])
        self.assertFalse(task.plan_details.get('plannedStart'))
        self.assertEqual(obj.status, 'draft')
        self.assertEqual(obj.history, [])
