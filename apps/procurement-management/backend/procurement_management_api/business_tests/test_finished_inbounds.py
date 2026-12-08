"""Durable dispatch and cumulative finished receipts; no registration-only progress."""
from copy import deepcopy
from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock, patch
from uuid import uuid4
from django.db import transaction
from django.utils import timezone
from ..access.queries import context
from ..shared.errors import DomainError
from ..shared.services import signature
from ..tasks.models import TaskPreparationRegistration, TaskProduct
from ..warehouse.models import WarehouseFeedback
from ..warehouse.feedback import receive_feedback
from ..warehouse.finished_inbounds.models import FinishedInboundDispatch
from ..warehouse.finished_inbounds.services import request_dispatch
from ..warehouse.finished_inbounds.worker import execute
from ..warehouse_sync.handlers import apply_message
from ..warehouse_sync.models import WarehouseExternalFact
from .base import ProcurementTests

CLIENT = 'procurement_management_api.warehouse.finished_inbounds.services.FinishedInboundClient'


class FinishedInboundTests(ProcurementTests):
    def setUp(self):
        super().setUp()
        self.task_data = self.received_task()
        self.product_id = self.task_data['products'][0]['id']
        self.registration = self.register('4')
        self.path = f"tasks/{self.task_data['id']}/preparations/{self.registration.pk}/warehouse-dispatch"
        self.targets = {'companyId': '11', 'companyName': '验收公司', 'warehouses': [{'id': '12', 'name': '验收成品库'}]}
        self.client = Mock()
        self.client.options.return_value = self.targets
        self.patch_client = patch(CLIENT, return_value=self.client)
        self.patch_client.start(); self.addCleanup(self.patch_client.stop)

    def register(self, quantity):
        task = self.task(self.task_data['id'])
        return self.legacy_stock_registration(task, quantity, note='成品登记说明')

    def body(self, **changes):
        data = {'operationId': str(uuid4()), 'expectedVersion': self.task(self.task_data['id'])['version'],
            'registrationVersion': str(self.registration.row_version), 'warehouseId': '12', 'unitCost': '2.3456',
            'zeroCostConfirmed': False, 'note': '下推补充说明'}
        return {**data, **changes}

    def dispatch(self, **changes):
        return self.api('post', self.path, self.body(**changes), user='buyer', status=202)['item']

    def result(self, row, *, posted='0', received=None, doc='31'):
        source = row.payload
        return {key: source[key] for key in ('ledgerId', 'companyId', 'warehouseId', 'registrationId', 'taskId', 'productId', 'splitKey')} | {
            'contentSignature': signature(source), 'itemId': source['item']['itemId'], 'code': source['item']['code'],
            'unit': source['item']['unit'], 'receivedQuantity': received or posted, 'postedQuantity': posted,
            'documentId': doc, 'documentNumber': f'RK-{doc}', 'status': '已入库' if Decimal(posted) else '草稿',
            'documents': [{'id': doc, 'warehouseId': source['warehouseId']}], 'asOf': timezone.now().isoformat()}

    def message(self, row, revision, **kwargs):
        return {'kind': 'finished_inbound', 'key': f'finished-inbound:{row.registration_id}',
            'revision': revision, 'payload': self.result(row, **kwargs)}

    def detail(self):
        return self.api('get', f"tasks/{self.task_data['id']}/execution-detail", user='buyer')['item']['taskFlow']

    def test_enqueue_replay_and_payload_snapshot_without_progress(self):
        before = self.detail()['products'][0]['preparationPercent']
        body = self.body()
        first = self.api('post', self.path, body, user='buyer', status=202)['item']
        self.assertEqual(first, self.api('post', self.path, body, user='buyer', status=202)['item'])
        self.api('post', self.path, {**body, 'note': 'changed'}, user='buyer', status=409)
        self.api('post', self.path, {**body, 'operationId': str(uuid4())}, user='buyer', status=409)
        row = FinishedInboundDispatch.objects.get()
        for text in (self.task_data['number'], self.item.name, self.item.code, self.due, 'buyer', '下推补充说明'):
            self.assertIn(text, row.payload['note'])
        self.registration.note = '采购修改后的登记'; self.registration.save()
        self.assertIn('下推补充说明', row.payload['note'])
        self.assertEqual(self.detail()['products'][0]['preparationPercent'], before)
        self.assertFalse(WarehouseExternalFact.objects.filter(kind='finished_inbound').exists())
        self.assertEqual(self.detail()['preparations'][0]['warehouseDispatch']['status'], 'queued')

    def test_permissions_versions_cost_zero_warehouse_and_unreceived(self):
        self.api('post', self.path, self.body(), user='outsider', status=404)
        for changes, status in (({'unitCost': ''}, 400), ({'unitCost': '0'}, 400),
                ({'unitCost': '1.1234567'}, 400), ({'unitCost': '-1'}, 400), ({'unitCost': 'NaN'}, 400),
                ({'warehouseId': '99'}, 409), ({'expectedVersion': '0'}, 409), ({'registrationVersion': '0'}, 409)):
            with self.subTest(changes=changes):
                self.api('post', self.path, self.body(**changes), user='buyer', status=status)
        self.assertFalse(FinishedInboundDispatch.objects.exists())
        self.dispatch(unitCost='0', zeroCostConfirmed=True)

    def test_local_transaction_rollback_and_historical_ambiguity(self):
        with patch('procurement_management_api.warehouse.finished_inbounds.services.log', side_effect=RuntimeError('abort')):
            with self.assertRaises(RuntimeError):
                self.api('post', self.path, self.body(), user='buyer', status=202)
        self.assertFalse(FinishedInboundDispatch.objects.exists())
        WarehouseFeedback.objects.create(ledger=self.ledger, task_product_id=self.product_id, kind='finished_receipt',
            source_app='warehouse-management', external_id='legacy', source_revision=1, received_quantity=2,
            qualified_quantity=2, inspection_required=False, as_of=timezone.now(), created_by_user_id='test')
        result = self.api('post', self.path, self.body(), user='buyer', status=409)
        self.assertEqual(result['code'], 'HISTORICAL_RECEIPT_UNBOUND')

    def test_timeout_after_remote_commit_recovers_original_and_early_receipt_wins(self):
        self.dispatch()
        row = FinishedInboundDispatch.objects.get()
        transport = Mock()
        transport.status.side_effect = DomainError('not found', status=404)
        transport.create.side_effect = DomainError('timeout', status=503)
        execute(row.pk, client=transport)
        row.refresh_from_db(); self.assertEqual(row.status, 'retry_wait')
        original = deepcopy(row.payload)
        FinishedInboundDispatch.objects.filter(pk=row.pk).update(next_attempt_at=None)
        transport.status.side_effect = None
        transport.status.return_value = self.result(row)
        execute(row.pk, client=transport)
        row.refresh_from_db(); self.assertEqual(row.status, 'succeeded')
        self.assertEqual(row.payload, original)
        self.assertEqual(transport.create.call_count, 1)
        self.assertEqual(self.detail()['products'][0]['preparationPercent'], 0)
        receipt = self.message(row, 1, posted='2')
        receive_feedback(receipt)
        row.refresh_from_db(); self.assertEqual(row.result['postedQuantity'], '2')

    def test_multi_registration_cap_replay_old_push_pull_and_timing(self):
        self.dispatch()
        first = FinishedInboundDispatch.objects.get()
        receive_feedback(self.message(first, 1))
        self.assertEqual(self.detail()['products'][0]['preparationPercent'], 0)
        message = self.message(first, 2, posted='2')
        self.assertEqual(receive_feedback(message)['result'], 'applied')
        self.assertEqual(receive_feedback(message)['result'], 'replayed')
        self.assertEqual(apply_message(self.ledger.pk, '11', message, {}, {'12'}), 'replayed')
        older = self.message(first, 1)
        # A known old version with changed contents is rejected, never counted.
        with self.assertRaises(DomainError): receive_feedback(older)
        second = self.register('6')
        self.registration = second
        self.path = f"tasks/{self.task_data['id']}/preparations/{second.pk}/warehouse-dispatch"
        self.dispatch()
        row = FinishedInboundDispatch.objects.get(registration=second)
        receive_feedback(self.message(row, 1, posted='100'))
        self.assertEqual(self.detail()['products'][0]['preparationPercent'], 80)
        receive_feedback(self.message(first, 3, posted='4'))
        self.assertEqual(self.detail()['products'][0]['preparationPercent'], 100)
        current = WarehouseFeedback.objects.get(task_product_id=self.product_id, kind='finished_receipt', is_current=True)
        self.assertEqual(current.qualified_quantity, 10)
        flow = self.detail()
        self.assertEqual(next(n for n in flow['nodes'] if n['id'] == 'warehouse')['percent'], 100)
        from ..settings.models import ProcurementNodePlan
        self.assertIsNotNone(ProcurementNodePlan.objects.get(object_type='procurementtask', object_id=self.task_data['id'], node_key='purchase').completed_at)

    def test_receipt_cannot_rebind_or_change_same_version(self):
        self.dispatch(); row = FinishedInboundDispatch.objects.get()
        message = self.message(row, 2, posted='1')
        receive_feedback(message)
        for field, value in (('companyId', '99'), ('warehouseId', '99'), ('unit', '台'), ('contentSignature', 'x')):
            bad = deepcopy(message); bad['payload'][field] = value
            with self.subTest(field=field), self.assertRaises(DomainError): receive_feedback(bad)
        changed = deepcopy(message); changed['payload']['postedQuantity'] = '0'
        with self.assertRaises(DomainError): receive_feedback(changed)
        old = self.message(row, 1)
        self.assertEqual(receive_feedback(old)['result'], 'ignoredOlder')
        self.assertEqual(WarehouseFeedback.objects.get(task_product_id=self.product_id, is_current=True).qualified_quantity, 1)

    def test_existing_assembly_fact_is_preserved_when_new_receipt_arrives(self):
        self.dispatch(); row = FinishedInboundDispatch.objects.get()
        WarehouseExternalFact.objects.create(ledger=self.ledger, kind='receipt', source_key='assembly-old', source_revision=1,
            target_kind='assembly_product', target_id=self.product_id, payload={'receivedQuantity': '3', 'postedQuantity': '3',
                'asOf': timezone.now().isoformat()}, created_by_user_id='test')
        receive_feedback(self.message(row, 1, posted='4'))
        self.assertEqual(WarehouseFeedback.objects.get(task_product_id=self.product_id, is_current=True).qualified_quantity, 7)

    def test_guards_product_archive_binding_and_material(self):
        from ..tasks.models import TaskAssignment, TaskArchive
        from ..warehouse_sync.reservations.models import WarehouseReservationOwner
        from ..warehouse_sync.reservations.stock_identity import registration_keys
        TaskAssignment.objects.filter(task_product_id=self.product_id).update(received_at=None)
        self.api('post', self.path, self.body(), user='buyer', status=409)
        TaskAssignment.objects.filter(task_product_id=self.product_id).update(received_at=timezone.now())
        archive = TaskArchive.objects.create(ledger=self.ledger, task_id=self.task_data['id'], status='completed', created_by_user_id='test')
        self.api('post', self.path, self.body(), user='buyer', status=409)
        archive.delete()
        self.ledger.enabled = False; self.ledger.save()
        self.api('post', self.path, self.body(), user='buyer', status=409)
        self.ledger.enabled = True; self.ledger.save()
        self.item.enabled = False; self.item.save()
        self.api('post', self.path, self.body(), user='buyer', status=400)
        self.item.enabled = True; self.item.save()
        owner = WarehouseReservationOwner.objects.create(ledger=self.ledger, task_id=self.task_data['id'],
            product_id=self.product_id, owner_key=registration_keys([self.registration])[self.registration.pk],
            source_signature='test', created_by_user_id='test')
        self.api('post', self.path, self.body(), user='buyer', status=400)
        owner.delete()
        self.client.options.side_effect = DomainError('binding missing', status=409)
        self.api('post', self.path, self.body(), user='buyer', status=409)
        self.assertFalse(FinishedInboundDispatch.objects.exists())

    def test_receipt_before_create_response_and_failed_request_recovery(self):
        self.dispatch(); row = FinishedInboundDispatch.objects.get()
        transport = Mock()
        transport.status.side_effect = DomainError('not found', status=404)
        def create(_):
            receive_feedback(self.message(row, 2, posted='3'))
            return self.result(row)
        transport.create.side_effect = create
        execute(row.pk, client=transport)
        row.refresh_from_db()
        self.assertEqual(row.status, 'succeeded')
        self.assertEqual(row.result['postedQuantity'], '3')
        self.assertEqual(self.detail()['products'][0]['preparationPercent'], 30)

    def test_definitive_rejection_can_be_corrected_but_unknown_content_cannot(self):
        original = self.body()
        self.api('post', self.path, original, user='buyer', status=202)
        row = FinishedInboundDispatch.objects.get()
        transport = Mock()
        transport.status.side_effect = DomainError('not found', status=404)
        transport.create.side_effect = DomainError('material conflict', status=409)
        execute(row.pk, client=transport)
        row.refresh_from_db(); self.assertEqual(row.status, 'failed')
        corrected = self.body(unitCost='3')
        self.api('post', self.path, corrected, user='buyer', status=202)
        row.refresh_from_db(); self.assertEqual(row.payload['unitCost'], '3')
        transport.status.side_effect = None
        transport.status.return_value = {**self.result(row), 'contentSignature': 'different'}
        execute(row.pk, client=transport)
        row.refresh_from_db(); self.assertEqual(row.status, 'failed')
        self.assertFalse(WarehouseExternalFact.objects.exists())
        self.item.enabled = False; self.item.save()
        status = self.api('get', self.path, user='buyer')['item']
        self.assertEqual(status['dispatch']['status'], 'failed')
        self.assertTrue(status['disabledReason'])
