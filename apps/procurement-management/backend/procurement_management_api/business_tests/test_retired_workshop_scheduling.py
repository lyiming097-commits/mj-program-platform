"""Retired scheduling routes cannot mutate preserved execution or APS history."""
from datetime import date
from unittest.mock import patch
from uuid import uuid4

from django.test import Client, override_settings

from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from ..audit.models import BusinessAction
from ..workshops.aps.models import APSPlan, APSResource, APSTaskPolicy
from ..workshops.models import WorkshopTask


@override_settings(ALLOWED_HOSTS=['testserver'], MIDDLEWARE=[
    'procurement_management_api.platform.AuthTokenMiddleware'])
class RetiredWorkshopSchedulingTests(WorkshopFixtures, ProcurementTests):
    def setUp(self):
        super().setUp()
        self.setup_workshops()

    def test_all_roles_and_proxy_get_404_without_changing_history(self):
        task, _ = self.issue(['wood'])
        self.plan(task)
        APSResource.objects.create(code='RETIRED-TEST', name='历史资源')
        APSPlan.objects.create(name='历史方案', base_token='legacy', start=date(2026, 1, 1),
                               end=date(2026, 1, 2))
        APSTaskPolicy.objects.create(task=task, priority=3, locked=True)
        before = list(WorkshopTask.objects.values())
        plans = list(APSPlan.objects.values())
        resources = list(APSResource.objects.values())
        policies = list(APSTaskPolicy.objects.values())
        audits = BusinessAction.objects.count()
        routes = [
            ('get', 'sources'),
            ('get', f'sources/{task.production_line.order_id}/issue-context'),
            ('post', f'sources/{task.production_line.order_id}/issue'),
            ('get', 'orders'), ('get', 'export'),
            ('get', f'tasks/{task.pk}/schedule-context'),
            ('post', f'tasks/{task.pk}/plan'),
            ('post', f'configurations/{task.workshop_id}/reorder'),
            ('get', 'aps/context'),
            *[('post', 'aps/' + name + '/query') for name in ('tasks', 'gantt', 'capacity', 'exceptions')],
            ('post', f'aps/resources/{uuid4()}'),
            ('get', 'aps/calendars'), ('post', 'aps/calendars'),
            ('get', 'aps/transfers'), ('post', 'aps/transfers'),
            ('post', 'aps/transfers/preview'), ('post', f'aps/transfers/{uuid4()}'),
            ('get', 'aps/plans'), ('post', 'aps/plans'),
            ('get', f'aps/plans/{uuid4()}'), ('post', f'aps/plans/{uuid4()}'),
            *[('post', f'aps/plans/{uuid4()}/' + action) for action in ('auto', 'validate', 'publish', 'restore')],
            ('post', 'aps/exceptions'), ('post', f'aps/exceptions/{uuid4()}'),
        ]
        client = Client()
        for user, actor in [('manager', 'manager'), ('supervisor', 'supervisor'),
                            ('buyer', 'buyer'), ('buyer', 'manager')]:
            with self.subTest(user=user, actor=actor), patch(
                    'platform_auth.middleware.introspect_auth_token', return_value={
                        'userId': user, 'actorUserId': actor, 'claims': {}}):
                for method, route in routes:
                    response = getattr(client, method)(
                        '/api/procurement-management/workshops/' + route,
                        **({'data': {'operationId': str(uuid4())}, 'content_type': 'application/json'} if method == 'post' else {}),
                        HTTP_AUTHORIZATION='Bearer isolated-retirement-test')
                    self.assertEqual(response.status_code, 404, route)
        self.assertEqual(list(WorkshopTask.objects.values()), before)
        self.assertEqual(list(APSPlan.objects.values()), plans)
        self.assertEqual(list(APSResource.objects.values()), resources)
        self.assertEqual(list(APSTaskPolicy.objects.values()), policies)
        self.assertEqual(BusinessAction.objects.count(), audits)

    def test_execution_detail_keeps_history_and_exposes_route_conversion(self):
        task, _ = self.issue(['wood'])
        self.plan(task)
        data = self.api('get', f'workshops/tasks/{task.pk}')['item']
        self.assertEqual(data['planDetails'], task.plan_details)
        self.assertEqual(data['scheduleState'], 'full')
        self.assertTrue(data['canConvert'])
        self.assertTrue(data['conversion']['routeSignature'])
        self.task_command(task, 'reports', operationIndex=0, quantity='1', workerUserId='production')
        data = self.api('get', f'workshops/tasks/{task.pk}')['item']
        self.assertFalse(data['canConvert'])
        self.assertNotIn('conversion', data)
        self.assertEqual(data['planDetails'], task.plan_details)

    def test_new_ledger_setup_groups_proxy_versions_and_revocation_remain_available(self):
        from ..access.models import BusinessRoleRule
        from ..workshops.models import Workshop, WorkshopResource
        operation = {'ledgerId': str(self.other.pk), 'operationId': str(uuid4())}
        first = self.api('post', 'workshops/configurations', operation, user='buyer', actor='manager')
        self.assertEqual(self.api('post', 'workshops/configurations', operation, user='buyer', actor='manager'), first)
        self.assertEqual(Workshop.objects.filter(ledger=self.other).count(), 3)
        rows = self.api('get', f'workshops/configurations?ledgerId={self.other.pk}', user='supervisor')['items']
        assembly = next(row for row in rows if row['code'] == 'assembly')
        body = {key: assembly[key] for key in ('staff', 'dailyHours', 'continuationDays', 'shortProcessName', 'minPercent', 'maxPercent')}
        body.update(expectedVersion=assembly['version'], operationId=str(uuid4()), resources=[
            {**{key: row[key] for key in ('id', 'name', 'staff', 'enabled')}} for row in assembly['resources']
        ] + [{'name': '手工维护小组', 'staff': 2, 'enabled': True}])
        self.api('post', f"workshops/configurations/{assembly['id']}", body, user='buyer', actor='manager')
        self.assertTrue(WorkshopResource.objects.filter(ledger=self.other, name='手工维护小组').exists())
        self.api('post', f"workshops/configurations/{assembly['id']}", {**body, 'operationId': str(uuid4())},
                 user='supervisor', status=409)
        before = list(WorkshopResource.objects.filter(ledger=self.other).values())
        BusinessRoleRule.objects.filter(target_id='buyer', scope_type='employee').delete()
        self.api('post', f"workshops/configurations/{assembly['id']}", body, user='buyer', actor='manager', status=403)
        self.assertEqual(list(WorkshopResource.objects.filter(ledger=self.other).values()), before)
