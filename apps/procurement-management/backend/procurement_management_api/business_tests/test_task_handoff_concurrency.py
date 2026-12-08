from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier, Event
from uuid import uuid4
from django.db import close_old_connections, connection
from django.test import TransactionTestCase
from django.utils import timezone
from .base import ProcurementMixin
from .test_workshops import WorkshopFixtures
from .test_task_handoff import TaskSheetDispatchTests
from ..task_handoff.models import ProductionSheetClaim, ProductionSheetDispatch
from ..task_handoff.services import sheet_for, dispatch
from ..workshops.commands import execute
from ..production_bridge.delivery import deliver
from ..shared.errors import DomainError


class TaskHandoffConcurrencyTests(WorkshopFixtures, ProcurementMixin, TransactionTestCase):
    sheet=TaskSheetDispatchTests.sheet
    send=TaskSheetDispatchTests.send

    def setUp(self):
        super().setUp();self.setup_workshops()
        self.production,self.product=self.source();self.order=self.product.task;self.line=self.production.lines.get()

    def test_concurrent_command_and_claims_are_serialized(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL concurrency')
        sheet=self.sheet();ctx=self.ctx();barrier=Barrier(2)
        def submit(operation):
            close_old_connections()
            data={'operationId':operation,'expectedVersion':int(sheet['version']),'lineIds':[]}
            try:
                barrier.wait(timeout=10)
                return execute(ctx,self.ledger.pk,'concurrent-sheet',data,lambda:dispatch(ctx,'production',sheet_for(ctx,'production',sheet['id']),data))
            except DomainError as e:return e.code
            finally:close_old_connections()
        with ThreadPoolExecutor(2) as pool:results=list(pool.map(submit,[uuid4(),uuid4()]))
        self.assertEqual(sum(isinstance(r,dict) for r in results),1,results)
        self.assertEqual(ProductionSheetClaim.objects.filter(active=True).count(),1)
        self.assertEqual(ProductionSheetDispatch.objects.count(),1)

    def test_same_operation_concurrent_replay_and_expired_lease_recovery(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL concurrency')
        sheet=self.sheet();ctx=self.ctx();barrier=Barrier(2);operation=uuid4()
        data={'operationId':operation,'expectedVersion':int(sheet['version']),'lineIds':[]}
        def submit(_):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return execute(ctx,self.ledger.pk,'same-command',data,lambda:dispatch(ctx,'production',sheet_for(ctx,'production',sheet['id']),data))
            finally:close_old_connections()
        with ThreadPoolExecutor(2) as pool:results=list(pool.map(submit,range(2)))
        self.assertEqual(results[0],results[1]);outgoing=ProductionSheetDispatch.objects.get()
        delivery=outgoing.delivery
        delivery.lease_token=uuid4();delivery.lease_until=timezone.now()+timedelta(seconds=90);delivery.save()
        self.assertIsNone(deliver(delivery.pk,sender=lambda *_:self.fail('unexpired lease was reused')))
        delivery.lease_until=timezone.now()-timedelta(seconds=1);delivery.save()
        ack={'dispatchId':str(outgoing.pk),'sheetId':str(uuid4()),'status':'received'}
        self.assertEqual(deliver(delivery.pk,sender=lambda *_:ack),ack)
        self.assertEqual(deliver(delivery.pk,sender=lambda *_:self.fail('sent delivery duplicated')),ack)
        self.assertEqual(ProductionSheetClaim.objects.filter(active=True).count(),1)
