from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from uuid import uuid4
from unittest import skipUnless
from django.test import TransactionTestCase
from django.db import connection, connections, close_old_connections
from django.utils import timezone
from .base import ProcurementMixin
from .test_workshops import WorkshopFixtures
from ..shared.errors import DomainError
from ..workshops.aps.models import APSResource, APSMutex, APSPlan
from ..workshops.aps import services, queries
from ..workshops.commands import execute as legacy_execute
from ..workshops import planning
from ..workshops.task_services import task_for


@skipUnless(connection.vendor == 'postgresql', 'Requires isolated PostgreSQL')
class APSPostgreSQLTests(WorkshopFixtures, ProcurementMixin, TransactionTestCase):
    def setUp(self):
        super().setUp()
        APSMutex.objects.get_or_create(key='shared')
        for code, name in queries.CODES.items():
            APSResource.objects.get_or_create(code=code, defaults={'name':name,'created_by_user_id':'test'})
        APSResource.objects.update(confirmed=True, staff=10, daily_hours='8', weekdays=list(range(7)))
        self.setup_workshops()
        self.ws_task, _ = self.issue()
        self.today = timezone.localdate()

    def draft(self):
        return services.save_plan(self.ctx(), None, {
            'name':'并发方案', 'start':self.today, 'end':self.today+timedelta(days=7), 'ledgerIds':[],
            'items':[{'taskId':self.ws_task.pk,'start':self.today,'end':self.today,'priority':0,'locked':False}]})

    def race(self, callbacks):
        barrier=Barrier(len(callbacks))
        def run(callback):
            close_old_connections()
            try:
                barrier.wait(timeout=15)
                callback()
                return 'ok'
            except DomainError as exc:
                return exc.code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=len(callbacks)) as pool:
            return list(pool.map(run, callbacks))

    def callback(self, plan, operation=None):
        data={'operationId':operation or uuid4(),'expectedVersion':plan['version'],'reason':'确认未计量任务'}
        ctx=self.ctx()
        return lambda: services.execute(ctx, 'publish:'+plan['id'], data,
            lambda: services.publish(ctx, APSPlan.objects.get(pk=plan['id']), data))

    def test_two_drafts_cannot_both_publish_against_same_baseline(self):
        first,second=self.draft(),self.draft()
        self.assertCountEqual(self.race([self.callback(first),self.callback(second)]), ['ok','APS_BASELINE_CONFLICT'])
        self.assertEqual(APSPlan.objects.filter(status='published').count(),1)

    def test_identical_command_replay_publishes_once(self):
        plan=self.draft()
        operation=uuid4()
        self.assertEqual(self.race([self.callback(plan,operation),self.callback(plan,operation)]),['ok','ok'])
        self.ws_task.refresh_from_db()
        self.assertEqual(self.ws_task.row_version,2)

    def test_legacy_edit_and_publish_serialize_without_deadlock(self):
        plan=self.draft()
        ctx=self.ctx()
        data={'operationId':uuid4(),'expectedVersion':str(self.ws_task.row_version),'plannedStart':self.today+timedelta(days=1)}
        legacy=lambda: legacy_execute(ctx,self.ledger.pk,'plan:'+str(self.ws_task.pk),data,
            lambda: planning.save_plan(ctx,task_for(ctx,self.ws_task.pk),data))
        result=self.race([self.callback(plan),legacy])
        self.assertEqual(result.count('ok'),1)
        self.assertTrue('APS_BASELINE_CONFLICT' in result or 'VERSION_CONFLICT' in result)

    def test_reporting_during_publish_serializes_against_source_task(self):
        from ..workshops import execution
        self.plan(self.ws_task)
        plan = self.draft()
        ctx = self.ctx()
        data = {'operationId': uuid4(), 'expectedVersion': str(self.ws_task.row_version),
                'operationIndex': 0, 'quantity': Decimal('1'), 'workerUserId': 'production', 'note': '并发报工',
                'wageMode': '', 'hours': Decimal(0), 'rate': Decimal(0)}
        report = lambda: legacy_execute(ctx, self.ledger.pk, 'report:'+str(self.ws_task.pk), data,
            lambda: execution.report(ctx, task_for(ctx, self.ws_task.pk), data))
        result = self.race([self.callback(plan), report])
        self.assertEqual(result.count('ok'), 1)
        self.assertTrue('APS_BASELINE_CONFLICT' in result or 'VERSION_CONFLICT' in result)
