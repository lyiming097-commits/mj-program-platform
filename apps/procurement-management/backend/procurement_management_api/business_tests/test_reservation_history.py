from io import StringIO
import json
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.test import TransactionTestCase
from .base import ProcurementMixin
from ..shared.errors import DomainError


class ReservationHistoryTests(ProcurementMixin, TransactionTestCase):
    def test_unknown_or_duplicate_ledger_scope_cannot_report_cutover_ready(self):
        from ..warehouse_sync.reservations.history.audit import audit
        for ids in ([str(self.ledger.pk), str(uuid4())], [str(self.ledger.pk)] * 2, [], ['all']):
            with self.subTest(ids=ids), self.assertRaises(DomainError):
                audit(ids)

    def test_definitive_prepare_rejection_unfreezes_without_changing_history(self):
        from ..warehouse_sync.reservations.history.audit import audit
        from ..warehouse_sync.reservations.history.cutover import start
        from ..warehouse_sync.reservations.models import WarehouseReservationHistory, WarehouseReservationOwner
        from ..warehouse_sync.reservations.guards import require_idle
        task = self.received_task()
        self.default_warehouse.set_stock(self.item, '10')
        self.legacy_stock_registration(task)
        report = audit([self.ledger.pk])
        class Warehouse:
            def command(self, action, payload, operator):
                raise DomainError('库存不足，准备整批回滚', code='INSUFFICIENT_STOCK', status=409)
        key = str(uuid4())
        result = start(self.ctx('buyer'), key, [str(self.ledger.pk)], report['auditSignature'], client=Warehouse())
        self.assertEqual(result['reservationStatus'], 'failed')
        history = WarehouseReservationHistory.objects.get(ledger=self.ledger)
        self.assertIsNone(history.activated_at)
        self.assertIsNone(history.cutover_key)
        require_idle(task['id'])
        self.assertFalse(WarehouseReservationOwner.objects.exists())
        self.assertEqual(audit([self.ledger.pk])['plans'], report['plans'])

    def test_missing_binding_reports_exact_plan_without_mutating(self):
        from ..warehouse_sync.reservations.models import WarehouseReservationCommand, WarehouseReservationHistory
        task = self.received_task()
        self.legacy_stock_registration(task)
        output = StringIO()
        with patch('procurement_management_api.warehouse_sync.client.WarehouseClient.page',
                side_effect=DomainError('未配置采购绑定', code='BINDING_REQUIRED', status=409)):
            call_command('audit_stock_reservations', ledger_id=[str(self.ledger.pk)], stdout=output)
        report = json.loads(output.getvalue())
        self.assertFalse(report['canCutover'])
        self.assertEqual(report['plans'][0]['taskId'], task['id'])
        self.assertEqual(report['plans'][0]['quantity'], '8.000000')
        self.assertIn('BINDING_REQUIRED', [row['code'] for row in report['conflicts']])
        self.assertFalse(WarehouseReservationCommand.objects.exists())
        self.assertFalse(WarehouseReservationHistory.objects.exists())

    def test_collective_shortage_blocks_all_tasks_without_changing_their_plans(self):
        from ..warehouse_sync.reservations.history.audit import audit
        self.default_warehouse.set_stock(self.item, '10')
        for _ in range(2):
            task = self.received_task()
            self.legacy_stock_registration(task)
        report = audit([self.ledger.pk])
        self.assertEqual(report['planCount'], 2)
        self.assertFalse(report['canCutover'])
        shortage = [row for row in report['conflicts'] if row['code'] == 'INSUFFICIENT_STOCK']
        self.assertEqual(len(shortage), 2)

    def test_manual_completion_does_not_fabricate_historical_issue_facts(self):
        from ..warehouse_sync.reservations.history.audit import audit
        task = self.received_task()
        self.default_warehouse.set_stock(self.item, '10')
        self.legacy_stock_registration(task, completed=True)
        report = audit([self.ledger.pk])
        self.assertFalse(report['canCutover'])
        self.assertIn('FULFILLMENT_AMBIGUOUS', [row['code'] for row in report['conflicts']])

    def test_cutover_stays_frozen_after_lost_confirm_response_and_recovers(self):
        from ..warehouse_sync.reservations.history.audit import audit
        from ..warehouse_sync.reservations.history.cutover import start, resume
        from ..warehouse_sync.reservations.models import WarehouseReservationHistory
        from ..warehouse_sync.reservations.guards import require_idle
        task = self.received_task()
        self.default_warehouse.set_stock(self.item, '10')
        self.legacy_stock_registration(task)
        report = audit([self.ledger.pk])
        self.assertTrue(report['canCutover'])
        class Warehouse:
            fail = True
            def command(self, action, payload, operator):
                if action == 'confirm-cutover' and self.fail:
                    raise DomainError('确认响应丢失', code='WAREHOUSE_UNAVAILABLE', status=503)
                return {'key': payload['key'], 'status': 'prepared' if action=='prepare-cutover' else 'confirmed', 'owners': [], 'groups': [
                    {'ledgerId': group['ledgerId'], 'owners': [{**owner, 'id':'601', 'ledgerId':group['ledgerId'], 'version':'1',
                        'status':'prepared' if action=='prepare-cutover' else 'active', 'allocations':[], 'documents':[]}
                        for owner in group['owners']]} for group in payload['groups']]}
        client, key = Warehouse(), str(uuid4())
        result = start(self.ctx('buyer'), key, [str(self.ledger.pk)], report['auditSignature'], client=client)
        self.assertEqual(result['reservationStatus'], 'staged')
        history = WarehouseReservationHistory.objects.get(ledger=self.ledger)
        self.assertIsNone(history.activated_at)
        self.assertEqual(str(history.cutover_key), key)
        with self.assertRaises(DomainError):
            require_idle(task['id'])
        client.fail = False
        result = resume(key, client=client)
        self.assertEqual(result['reservationStatus'], 'confirmed')
        history.refresh_from_db()
        self.assertIsNotNone(history.activated_at)
        self.assertIsNone(history.cutover_key)
