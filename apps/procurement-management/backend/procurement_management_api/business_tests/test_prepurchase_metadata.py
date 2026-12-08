from datetime import date
from io import BytesIO
from uuid import uuid4

from django.db import transaction
from django.test import TransactionTestCase
from django.utils import timezone

from .base import ProcurementMixin
from .test_parts_planning import PartsPlanningFixtures
from ..attachments.models import Attachment
from ..attachments.permissions import target
from ..attachments.services import upload
from ..purchases.prepurchase_models import PrePurchase
from ..shared.errors import DomainError
from ..tasks.flow_inputs import PreparationInput
from ..tasks.flow_services import prepare, update_preparation
from ..tasks.models import ProcurementTask, TaskFlowCommand, TaskNodeRecord, TaskPreparationRegistration


class PrePurchaseMetadataTests(PartsPlanningFixtures, ProcurementMixin, TransactionTestCase):
    def register(self, *, legacy=False, stock=False, actor=None):
        task = self.received_task()
        if stock:
            self.remote.set_stock(self.item, '20')
        run = self.preview(task)
        data = self.payload(task, run)
        data.pop('registeredDate')
        data.pop('handlerUserId')
        if legacy:
            data.update(handlerUserId='departed-user', registeredDate='2000-01-01', note='旧卡片备注')
            data['items'][0]['note'] = '旧卡片复制到物料的备注'
        result = self.api('post', f"tasks/{task['id']}/flow/preparation", data, user='buyer', actor=actor)['item']
        row = TaskPreparationRegistration.objects.get(pk=result['id'])
        return task, data, result, row

    def test_omitted_metadata_uses_session_date_task_and_replays_next_day(self):
        task, data, result, row = self.register()
        self.assertEqual(row.handler_user_id, 'buyer')
        self.assertEqual(row.registered_date, timezone.localdate())
        self.assertEqual(row.ledger_id, self.ledger.pk)
        self.assertEqual(row.note, '')
        source = PrePurchase.objects.get(registration=row)
        self.assertEqual((source.handler_user_id, source.note), ('buyer', ''))
        from unittest.mock import patch
        with patch('procurement_management_api.tasks.flow_services.timezone.localdate', return_value=date(2040, 1, 1)):
            replay = self.api('post', f"tasks/{task['id']}/flow/preparation", data, user='buyer')['item']
        self.assertEqual(replay, result)
        self.assertEqual(TaskPreparationRegistration.objects.count(), 1)

    def test_legacy_metadata_is_ignored_and_proxy_records_effective_identity(self):
        _, _, _, row = self.register(legacy=True, actor='manager')
        self.assertEqual((row.handler_user_id, row.created_by_user_id, row.note), ('buyer', 'buyer', ''))
        self.assertEqual(row.registered_date, timezone.localdate())
        self.assertEqual((PrePurchase.objects.get().handler_user_id, PrePurchase.objects.get().note), ('buyer', ''))
        self.assertEqual(PrePurchase.objects.get().disposition.note, '')
        self.assertEqual(row.details['items'][0]['note'], '')

    def test_task_ledger_cannot_be_overridden_and_revoked_identity_cannot_register(self):
        task = self.received_task()
        run = self.preview(task)
        data = self.payload(task, run)
        data['ledgerId'] = str(self.other.pk)
        self.api('post', f"tasks/{task['id']}/flow/preparation", data, user='buyer', status=400)
        data.pop('ledgerId')
        from ..access.models import BusinessRoleRule
        BusinessRoleRule.objects.filter(target_id='buyer').delete()
        self.api('post', f"tasks/{task['id']}/flow/preparation", data, user='buyer', status=404)
        self.assertFalse(TaskPreparationRegistration.objects.exists())
        self.assertFalse(PrePurchase.objects.exists())

    def test_preparation_service_does_not_depend_on_client_metadata(self):
        # Exercise the service boundary independently of request validation.
        from unittest.mock import patch
        task = self.received_task()
        data = {'productId': task['products'][0]['id'], 'splitKey': '', 'action': 'parts', 'prePurchase': True,
            'quantity': 10, 'reserveQuantity': 0, 'completed': False, 'requiredDate': None,
            'unitPrice': 0, 'supplierProfileId': None, 'items': [], 'purchaseOrderMode': 'separate'}
        ctx = self.ctx('buyer')
        with patch.object(type(ctx), 'employee', side_effect=AssertionError('不再选择登记负责人')), \
             patch('procurement_management_api.tasks.flow_services.material_execution', return_value=[]):
            result = prepare(ctx, ProcurementTask.objects.get(pk=task['id']), data)
        self.assertEqual(result['handlerUserId'], 'buyer')

    def test_pre_purchase_metadata_updates_and_uploads_are_rejected_including_stock_only(self):
        for stock in (False, True):
            with self.subTest(stock=stock):
                task, _, result, row = self.register(stock=stock)
                # Historical values remain readable, including previous update nodes.
                row.note = '历史登记备注'
                row.save(update_fields=['note'])
                current = ProcurementTask.objects.get(pk=task['id'])
                update = {'operationId': str(uuid4()), 'expectedVersion': current.row_version,
                    'registrationId': str(row.pk), 'registrationVersion': row.row_version,
                    'registeredDate': self.due, 'handlerUserId': 'buyer2', 'note': '不能改写'}
                response = self.api('post', f"tasks/{task['id']}/flow/preparation-update", update, user='buyer', status=409)
                self.assertEqual(response['code'], 'PRE_PURCHASE_METADATA_READ_ONLY')
                with self.assertRaises(DomainError) as raised, transaction.atomic():
                    update_preparation(self.ctx('buyer'), current, update)
                self.assertEqual(raised.exception.code, 'PRE_PURCHASE_METADATA_READ_ONLY')
                old_update = TaskNodeRecord.objects.create(ledger=self.ledger, task=current, node_id='purchase',
                    kind='preparation-update', result_object={'registrationId': str(row.pk)}, created_by_user_id='buyer')
                for node in (row.node_record, old_update):
                    with self.assertRaises(DomainError) as raised, transaction.atomic():
                        upload(self.ctx('buyer'), {'objectType': 'task-node-record', 'objectId': node.pk,
                            'expectedVersion': node.row_version, 'file': BytesIO(b'unused')})
                    self.assertEqual(raised.exception.code, 'PRE_PURCHASE_METADATA_READ_ONLY')
                    self.assertEqual(target(self.ctx('buyer'), 'task-node-record', node.pk).pk, node.pk)
                row.refresh_from_db()
                self.assertEqual((row.handler_user_id, row.note), ('buyer', '历史登记备注'))
                self.assertFalse(Attachment.objects.exists())
                self.assertEqual(TaskFlowCommand.objects.filter(task=current).count(), 1)

    def test_other_preparations_keep_required_metadata_updates_and_attachments(self):
        base = {'operationId': str(uuid4()), 'expectedVersion': 1, 'productId': str(uuid4()),
            'action': 'production', 'quantity': '1'}
        parser = PreparationInput(data=base)
        self.assertFalse(parser.is_valid())
        self.assertIn('registeredDate', parser.errors)
        self.assertIn('handlerUserId', parser.errors)
        task = self.received_task()
        # A different preparation action continues using the shared maintenance API.
        current = ProcurementTask.objects.get(pk=task['id'])
        row = TaskPreparationRegistration.objects.create(ledger=self.ledger, task=current,
            task_product_id=task['products'][0]['id'], action='production', quantity=1,
            registered_date=timezone.localdate(), handler_user_id='buyer', created_by_user_id='buyer')
        result = self.api('post', f"tasks/{task['id']}/flow/preparation-update", {
            'operationId': str(uuid4()), 'expectedVersion': current.row_version,
            'registrationId': str(row.pk), 'registrationVersion': row.row_version,
            'registeredDate': self.due, 'handlerUserId': 'buyer2', 'note': '车间登记'}, user='buyer')['item']
        row.refresh_from_db()
        self.assertEqual((row.handler_user_id, row.note), ('buyer2', '车间登记'))
        with transaction.atomic():
            self.assertEqual(target(self.ctx('buyer'), 'task-node-record', result['recordId'], write=True,
                expected=int(result['recordVersion'])).pk, TaskNodeRecord.objects.get(pk=result['recordId']).pk)

    def test_bootstrap_and_access_advertise_simplified_registration(self):
        for path in ('bootstrap', 'access/me'):
            data = self.api('get', path, user='buyer')
            access = data['access'] if path == 'bootstrap' else data
            self.assertTrue(access['features']['prePurchaseRegistrationSimplified'])
