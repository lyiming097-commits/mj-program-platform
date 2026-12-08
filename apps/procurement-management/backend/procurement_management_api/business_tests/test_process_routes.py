"""Retired settings cannot affect explicit commands or historical production facts."""
from django.urls import resolve, Resolver404
from .base import ProcurementTests, PREFIX
from .process_fixtures import ProcessFixtures
from ..workshops.models import WorkshopTask
from ..workshops.process_routes import resolve_route
from ..workshops.planning import statistics
from ..bom.calculation_services import _flatten_tree


class ProcessRouteTests(ProcessFixtures, ProcurementTests):
    def setUp(self):
        super().setUp()
        self.setup_processes()

    def test_configuration_endpoints_are_removed(self):
        for path in ('settings/process-routes', f'settings/process-routes/{self.item.pk}'):
            with self.assertRaises(Resolver404):
                resolve(PREFIX + path)

    def test_bom_keeps_identity_without_importing_manufacturing_configuration(self):
        source = {'id': 'node', 'materialId': 101, 'materialRevision': 9, 'unit': '件',
            'workshopProcess': ['钣金激光'], 'timedWorkHours': '1.5', 'pieceWorkHours': '1.2'}
        row = _flatten_tree([source])[0]
        for field in ('materialId', 'materialRevision'):
            self.assertEqual(row[field], source[field])
        for field in ('workshopProcess', 'timedWorkHours', 'pieceWorkHours'):
            self.assertNotIn(field, row)
        route = resolve_route(self.item, '件', source)
        self.assertEqual(route['steps'], [])
        self.assertFalse(route['canIssue'])
        self.assertIsNone(route['routeId'])

    def test_explicit_reentrant_route_is_atomic_idempotent_and_has_no_configured_hours(self):
        order, _ = self.source()
        current = self.api('get', f'production-tasks/{order.pk}')['item']
        self.issue_via_sheet(order.pk,
            self.cmd(order, routeSignature=current['routeSignature']), status=400)
        self.assertFalse(WorkshopTask.objects.exists())
        codes = ['sheet_cut', 'wood', 'sheet_bend', 'assembly']
        body = self.cmd(order, routeSignature=current['routeSignature'], routes=[{
            'lineId': str(order.lines.get().pk), 'steps': [{'processCode': code} for code in codes]}])
        result = self.issue_via_sheet(order.pk, body)['item']
        self.assertEqual(self.issue_via_sheet(order.pk, body)['item'], result)
        tasks = list(WorkshopTask.objects.filter(pk__in=result['taskIds']).order_by('route_segment'))
        self.assertEqual([task.workshop.code for task in tasks], ['sheet', 'wood', 'sheet', 'assembly'])
        self.assertEqual(tasks[2].predecessor_id, tasks[1].pk)
        for task in tasks:
            self.assertTrue(all(step.unit_hours is None for step in task.execution_steps.all()))
            self.assertEqual(statistics(task)['hoursSource'], 'missing')

    def test_unit_conflicts_and_changed_source_still_block_commands(self):
        order, _ = self.source()
        before = self.api('get', f'production-tasks/{order.pk}')['item']
        self.item.unit = '套'
        self.item.save()
        self.issue_via_sheet(order.pk, self.cmd(order,
            routeSignature=before['routeSignature'], routes=[{'lineId': str(order.lines.get().pk),
                'steps': [{'processCode': 'sheet_cut'}]}]), status=409)
        after = self.api('get', f'production-tasks/{order.pk}')['item']
        self.assertTrue(after['routes'][0]['unitMismatch'])
        self.assertEqual(after['routes'][0]['configuredUnit'], '套')
        self.assertFalse(WorkshopTask.objects.exists())

    def test_historical_execution_hours_and_reports_are_preserved(self):
        task, _ = self.process_issue(['wood'], piece='0.35')
        self.assertEqual(statistics(task)['unitHours'], '0.350000')
        snapshot = task.route_snapshot
        self.task_command(task, 'reports', operationIndex=0, quantity='1', workerUserId='production')
        task.refresh_from_db()
        self.assertEqual(task.route_snapshot, snapshot)
        self.assertEqual(statistics(task)['unitHours'], '0.350000')
        self.assertEqual(task.reports.count(), 1)
