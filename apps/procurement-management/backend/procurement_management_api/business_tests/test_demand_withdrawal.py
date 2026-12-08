from copy import deepcopy
from uuid import uuid4
from unittest.mock import patch

from django.test import TransactionTestCase

from .base import ProcurementMixin
from . import test_production_bridge as fixtures
from ..production_bridge.demand_withdrawal import build_manifest, apply_manifest
from ..production_bridge.models import ProductionBridgeDelivery
from ..shared.services import signature
from ..shared.errors import DomainError
from ..tasks.models import TaskFlowCommand


class DemandWithdrawalTests(ProcurementMixin, TransactionTestCase):
    setup_workshops = fixtures.ProductionBridgeTests.setup_workshops
    source = fixtures.ProductionBridgeTests.source
    cmd = fixtures.ProductionBridgeTests.cmd

    def setUp(self):
        super().setUp()
        fixtures.ProductionBridgeTests.setup_bridge(self)
        self.delivery = ProductionBridgeDelivery.objects.create(action='source-context', status='sent',
            payload={'sourceApp': 'procurement-management', 'externalId': 'demand:' + str(self.intent.pk),
                     'sourceRevision': 1, 'sourceSignature': 'a' * 64}, created_by_user_id='buyer')
        self.intent.config = {**self.intent.config, 'demandDispatch': {'deliveryId': str(self.delivery.pk)}}
        self.intent.status = 'draft'
        self.intent.save()
        self.order.status = 'issued'
        self.order.progress_authority = 'external'
        self.order.progress_snapshot = {'demandDeliveryId': str(self.delivery.pk), 'preserved': 'fact'}
        self.order.save()
        self.remote_calls = []

    def sender(self, action, data):
        self.remote_calls.append((action, deepcopy(data)))
        if action == 'source-status':
            return {**data, 'status': 'running', 'canWithdraw': True,
                    'fingerprint': 'b' * 64, 'snapshot': {}}
        return {**data, 'status': 'cancelled', 'beforeFingerprint': data['expectedFingerprint']}

    def manifest(self):
        return build_manifest(self.delivery.pk, 1, uuid4(), 'service:maintenance',
                              '隔离撤回', sender=self.sender)

    def test_dry_run_and_apply_preserve_facts_and_repeat_without_remote_write(self):
        manifest = self.manifest()
        self.assertEqual([x[0] for x in self.remote_calls], ['source-status'])
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, 'issued')
        line_before = list(self.order.lines.values())
        before_config = deepcopy(self.intent.config)
        result = apply_manifest(manifest, sender=self.sender)
        self.assertEqual(result['restored'], 1)
        self.order.refresh_from_db(); self.intent.refresh_from_db(); self.delivery.refresh_from_db()
        self.assertEqual(self.order.status, 'draft')
        self.assertEqual(self.order.progress_snapshot, {'preserved': 'fact'})
        self.assertEqual(self.intent.config, {k: v for k, v in before_config.items() if k != 'demandDispatch'})
        self.assertEqual(list(self.order.lines.values()), line_before)
        self.assertEqual(self.delivery.status, 'sent')
        with patch('procurement_management_api.production_bridge.demand_withdrawal.call', side_effect=AssertionError('replay cannot send')):
            self.assertEqual(apply_manifest(manifest), result)
        self.assertEqual(TaskFlowCommand.objects.filter(operation_id=manifest['operationId']).count(), 1)

    def test_mid_transaction_failure_rolls_back_and_same_operation_resumes(self):
        manifest = self.manifest()
        with patch('procurement_management_api.production_bridge.demand_withdrawal.log', side_effect=RuntimeError('isolated fault')):
            with self.assertRaises(RuntimeError):
                apply_manifest(manifest, sender=self.sender)
        self.order.refresh_from_db(); self.intent.refresh_from_db()
        self.assertEqual(self.order.status, 'issued')
        self.assertIn('demandDispatch', self.intent.config)
        result = apply_manifest(manifest, sender=self.sender)
        operations = [data['operationId'] for action, data in self.remote_calls if action == 'source-withdraw']
        self.assertEqual(len(set(operations)), 1)
        self.assertEqual(result['restored'], 1)

    def test_local_version_conflict_does_not_withdraw_remote_source(self):
        manifest = self.manifest()
        self.order.row_version += 1; self.order.save()
        with self.assertRaises(DomainError):
            apply_manifest(manifest, sender=self.sender)
        self.assertEqual([x[0] for x in self.remote_calls], ['source-status'])

    def test_change_after_remote_withdraw_keeps_local_protection(self):
        manifest = self.manifest()
        def changing_sender(action, data):
            result = self.sender(action, data)
            self.order.row_version += 1; self.order.save()
            return result
        with self.assertRaises(DomainError):
            apply_manifest(manifest, sender=changing_sender)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, 'issued')
        self.assertIn('demandDeliveryId', self.order.progress_snapshot)

    def test_progress_or_scope_change_and_invalid_receipt_do_not_restore(self):
        manifest = self.manifest()
        with self.assertRaises(DomainError):
            build_manifest(self.delivery.pk, 44, uuid4(), 'service:maintenance', '核对', sender=self.sender)
        line = self.order.lines.get(); line.completed_quantity = 1; line.save()
        with self.assertRaises(DomainError):
            apply_manifest(manifest, sender=self.sender)
        line.completed_quantity = 0; line.save()
        manifest = self.manifest()
        with self.assertRaises(DomainError):
            apply_manifest(manifest, sender=lambda *args: {'status': 'cancelled'})
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, 'issued')

    def test_manifest_tampering_is_rejected(self):
        manifest = self.manifest(); manifest['reason'] = '篡改'
        with self.assertRaises(DomainError):
            apply_manifest(manifest, sender=self.sender)

    def compilation(self):
        from datetime import date
        from ..workshops.production_sheets.models import ProductionTaskSheet, ProductionTaskSheetLine
        from ..workshops.models import Workshop
        sheet = ProductionTaskSheet.objects.create(ledger=self.ledger, task=self.product.task,
            workshop=Workshop.objects.filter(ledger=self.ledger).first(), number='WITHDRAW-COMPILED',
            document_date=date.today(), contract_name='原任务单', order_number=self.product.task.number,
            leader_user_id='buyer', leader_name='采购员', compiler_user_id='buyer',
            compiler_name='采购员', task_type='standard', purposes=['发货生产'], created_by_user_id='buyer')
        source = self.order.lines.get()
        ProductionTaskSheetLine.objects.create(ledger=self.ledger, sheet=sheet, production_line=source,
            line_no=1, item=self.item, item_code=self.item.code, item_name=self.item.name,
            unit=self.item.unit, quantity=source.quantity, production_number=self.order.number,
            due_date=date.today(), created_by_user_id='buyer')
        return sheet

    def test_printable_compilation_is_preserved_but_version_pinned(self):
        from ..shared.serializers import record
        sheet = self.compilation()
        manifest = self.manifest()
        self.assertEqual(manifest['local']['snapshot']['taskSheets'], [record(sheet)])
        before = [record(x) for x in sheet.lines.all()]
        result = apply_manifest(manifest, sender=self.sender)
        sheet.refresh_from_db()
        self.assertEqual(result['restored'], 1)
        self.assertEqual(record(sheet), manifest['local']['snapshot']['taskSheets'][0])
        self.assertEqual([record(x) for x in sheet.lines.all()], before)

    def test_changed_compilation_or_execution_reference_blocks_before_remote_write(self):
        sheet = self.compilation()
        manifest = self.manifest()
        sheet.notes = '并发修改编制'; sheet.save()
        with self.assertRaises(DomainError):
            apply_manifest(manifest, sender=self.sender)
        self.assertEqual([x[0] for x in self.remote_calls], ['source-status'])
        from ..workshops.models import WorkshopTask
        from django.utils import timezone
        WorkshopTask.objects.create(ledger=self.ledger, procurement_task=self.product.task,
            workshop=sheet.workshop, production_line=self.order.lines.get(),
            item_name=self.item.name, unit=self.item.unit, issued_at=timezone.now(),
            quantity=self.order.lines.get().quantity,
            created_by_user_id='buyer')
        with self.assertRaises(DomainError):
            self.manifest()

    def test_exact_44_orders_restore_atomically_without_changing_line_facts(self):
        from ..bom.models import MaterialDisposition, BomRunLine
        from ..production.models import ProductionOrder, ProductionLine
        from ..shared.serializers import record
        original_line = self.order.lines.get()
        for index in range(43):
            bom = BomRunLine.objects.create(ledger=self.ledger, run=self.run, line_no=index + 10,
                item=self.item, item_code=self.item.code, item_name=self.item.name, unit=self.item.unit,
                quantity='10', source_type='make', suggested_action='production', created_by_user_id='buyer')
            disposition = MaterialDisposition.objects.create(ledger=self.ledger, bom_run_line=bom,
                source_key='withdraw-test-' + str(index), action='production', quantity='10', created_by_user_id='buyer')
            order = ProductionOrder.objects.create(ledger=self.ledger, task=self.product.task,
                disposition=disposition, number='WITHDRAW-' + str(index), status='issued',
                progress_authority='external', progress_snapshot=deepcopy(self.order.progress_snapshot), created_by_user_id='buyer')
            ProductionLine.objects.create(ledger=self.ledger, order=order, item=self.item,
                item_code=self.item.code, item_name=self.item.name, unit=self.item.unit,
                quantity=original_line.quantity, created_by_user_id='buyer')
        lines_before = [record(x) for x in ProductionLine.objects.order_by('pk')]
        manifest = build_manifest(self.delivery.pk, 44, uuid4(), 'service:maintenance', '整批撤回', sender=self.sender)
        result = apply_manifest(manifest, sender=self.sender)
        self.assertEqual(result['restored'], 44)
        self.assertEqual(ProductionOrder.objects.filter(status='draft').count(), 44)
        self.assertEqual([record(x) for x in ProductionLine.objects.order_by('pk')], lines_before)

    def test_concurrent_same_operation_commits_one_local_restore(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connections, connection
        if connection.vendor != 'postgresql':
            self.skipTest('requires PostgreSQL row locks')
        manifest, barrier = self.manifest(), Barrier(2)
        def sender(action, data):
            barrier.wait(timeout=15)
            return {**data, 'status': 'cancelled', 'beforeFingerprint': data['expectedFingerprint']}
        def execute():
            try:
                return apply_manifest(deepcopy(manifest), sender=sender)
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(execute) for _ in range(2)]
            results = [x.result(timeout=30) for x in futures]
        self.assertEqual(results[0], results[1])
        self.assertEqual(TaskFlowCommand.objects.filter(operation_id=manifest['operationId']).count(), 1)
