import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from django.db import connection, close_old_connections, transaction, IntegrityError
from django.test import TransactionTestCase
from ..shared.errors import DomainError
from .base import ProcurementMixin
from ..audit.models import BusinessAction
from ..reminders import services
from ..reminders.models import ReminderTask, ReminderCommand
from ..reminders.serializers import CreateInput


@skipUnless(connection.vendor == 'postgresql', 'PostgreSQL constraints and row locks')
class ReminderConcurrencyTests(ProcurementMixin, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.source = self.received_task()
        serializer = CreateInput(data={
            'ledgerId':str(self.ledger.pk),'taskId':self.source['id'],'operationId':str(uuid.uuid4()),
            'nodeKey':'purchase','recipientUserId':'handler','content':'并发催办',
        })
        serializer.is_valid(raise_exception=True)
        self.data = serializer.validated_data
        self.context = self.ctx('buyer')

    def concurrent(self, action):
        gate = Barrier(2)
        def run(index):
            close_old_connections()
            try:
                gate.wait(timeout=10)
                try:
                    return str(action(index).pk)
                except DomainError as error:
                    return error.status
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(run, range(2)))

    def test_duplicate_creation_commits_once(self):
        ids = self.concurrent(lambda _: services.create(self.context, self.data))
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(ReminderTask.objects.count(), 1)
        self.assertEqual(ReminderCommand.objects.count(), 1)
        self.assertEqual(BusinessAction.objects.filter(action='create_reminder').count(), 2)

    def test_competing_completion_returns_one_conflict(self):
        row = services.create(self.context, self.data)
        ctx = self.ctx('handler')
        ids = self.concurrent(lambda _: services.complete(ctx, row.pk, {
            'ledgerId':self.ledger.pk,'operationId':uuid.uuid4(),'expectedVersion':1,'note':'办结',
        }))
        self.assertEqual(ids.count(409), 1)
        row.refresh_from_db()
        self.assertEqual(row.row_version, 2)
        self.assertEqual(BusinessAction.objects.filter(action='complete_reminder').count(), 2)

    def test_duplicate_completion_replays_without_audit_duplication(self):
        row = services.create(self.context, self.data)
        ctx = self.ctx('handler')
        data = {'ledgerId':self.ledger.pk,'operationId':uuid.uuid4(),'expectedVersion':1,'note':''}
        ids = self.concurrent(lambda _: services.complete(ctx, row.pk, data))
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(BusinessAction.objects.filter(action='complete_reminder').count(), 2)

    def test_composite_keys_block_all_cross_ledger_targets(self):
        row = services.create(self.context, self.data)
        order = self.purchase()
        for changes in [{'task_id':self.source['id']}, {'purchase_order_id':order['id']}]:
            with self.assertRaises(IntegrityError), transaction.atomic():
                ReminderTask.objects.create(ledger=self.other,number='invalid',node_key='purchase',sender_user_id='buyer',recipient_user_id='handler',created_by_user_id='buyer',**changes)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ReminderCommand.objects.create(ledger=self.other,reminder=row,operation_id=uuid.uuid4(),signature='bad',created_by_user_id='buyer')
