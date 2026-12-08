"""Voucher-specific fields, material ownership, replay and atomic application tests."""
from tempfile import TemporaryDirectory
from uuid import uuid4
from django.test import TestCase, override_settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import resolve
from .base import ProcurementMixin, PREFIX
from . import test_settlement_v3 as v3
from ..access.models import BusinessRoleRule
from ..catalogs.models import Ledger
from ..settlement.models import SettlementAccount, PaymentRequest, PaymentDraft
from ..attachments.models import Attachment, AttachmentLink


class PaymentFormTests(ProcurementMixin, TestCase):
    cmd = v3.SettlementV3Tests.cmd
    payload = v3.SettlementV3Tests.payload
    expense = v3.SettlementV3Tests.expense
    expense_payload = v3.SettlementV3Tests.expense_payload

    def setUp(self):
        super().setUp()
        BusinessRoleRule.objects.filter(target_id='finance').update(role='finance')
        for code, name in [('1123', '预付账款'), ('2202', '应付账款'), ('2241', '其他应付款')]:
            SettlementAccount.objects.get_or_create(code=code, defaults={'name': name, 'kind': 'current', 'created_by_user_id': 'test'})
        self.cash = SettlementAccount.objects.create(ledger=self.ledger, code='CASH-FORM', name='正式现金科目', kind='cash', created_by_user_id='manager')
        self.media = TemporaryDirectory(prefix='payment-form-test-')
        self.addCleanup(self.media.cleanup)
        self.override = override_settings(MEDIA_ROOT=self.media.name)
        self.override.enable(); self.addCleanup(self.override.disable)

    def body(self, **changes):
        return self.payload(**{'paymentFormVersion': 1, 'suggestedCashAccountId': str(self.cash.pk), 'purpose': '采购付款', **changes})

    def test_summary_is_required_for_preview_and_submission_but_not_draft(self):
        for purpose in (None, '', ' \t\n '):
            with self.subTest(purpose=purpose):
                data = self.body(purpose=purpose)
                if purpose is None:
                    data.pop('purpose')
                draft = self.api('post', 'settlement/drafts', data, status=201)['item']
                self.assertEqual(draft['status'], 'draft')
                data['operationId'] = str(uuid4())
                self.api('post', 'settlement/requests', data, status=400)
                self.api('post', 'settlement/requests/group-preview', self.cmd(
                    ledgerId=str(self.ledger.pk), requests=[data]), status=400)
        self.assertFalse(PaymentRequest.objects.exists())

    def upload(self, draft, operation=None, user='manager', status=201, version=None):
        request = self.factory.post(PREFIX+'attachments/', data={
            'objectType': 'payment-draft', 'objectId': draft['id'], 'expectedVersion': version or draft['version'],
            'operationId': operation or str(uuid4()), 'file': SimpleUploadedFile('付款说明.pdf', b'%PDF-1.4\nproof', content_type='application/pdf')}, format='multipart')
        request.auth_user_id = user; request.auth_user_name = user; request.auth_actor_user_id = user
        request.auth_is_proxy = False; request.auth_can_use_system_admin = False
        match = resolve(request.path); response = match.func(request, **match.kwargs)
        self.assertEqual(response.status_code, status, getattr(response, 'data', None))
        return response.data

    def test_cash_suggestion_is_required_only_for_new_submissions_and_keeps_legacy(self):
        data = self.body(); data.pop('suggestedCashAccountId')
        self.api('post', 'settlement/requests', data, status=400)
        legacy = self.payload()
        row = self.api('post', 'settlement/requests', legacy, status=201)['item']
        self.assertEqual(row['paymentFormVersion'], 0)
        data = self.body(); self.cash.enabled = False; self.cash.save()
        self.api('post', 'settlement/requests', data, status=400)
        self.cash.enabled = True; self.cash.save()
        data['suggestedCashAccountId'] = str(SettlementAccount.objects.get(code='2202').pk)
        self.api('post', 'settlement/requests', data, status=400)
        other = Ledger.objects.create(code='CASH-OTHER', name='另一账套', subject_id='another', created_by_user_id='manager')
        self.cash.ledger = other; self.cash.save()
        self.api('post', 'settlement/requests', self.body(), status=400)

    def test_cash_suggestion_snapshot_does_not_create_actual_payment(self):
        row = self.api('post', 'settlement/requests', self.body(), status=201)['item']
        self.assertEqual(row['suggestedCashAccountId'], str(self.cash.pk))
        self.assertEqual(row['submissionMaterials']['suggestedCashAccount']['name'], '正式现金科目')
        self.assertEqual(row['status'], 'supervisor')
        self.assertFalse(PaymentRequest.objects.get(pk=row['id']).transactions.exists())

    def test_incomplete_approval_and_later_invoice_data_can_save_draft(self):
        data = self.body(); data.update(supervisorUserId='', suggestedCashAccountId=None, invoiceLaterReason='', invoiceOwnerUserId='', invoiceDueDate=None)
        row = self.api('post', 'settlement/drafts', data, status=201)['item']
        self.assertEqual(row['payload']['paymentFormVersion'], 1)
        self.assertFalse(PaymentRequest.objects.exists())
        data['operationId'] = str(uuid4())
        self.api('post', 'settlement/requests', data, status=400)

    def test_upload_replay_ownership_material_freeze_and_finance_read(self):
        draft = self.api('post', 'settlement/drafts', self.body(), status=201)['item']
        operation = str(uuid4())
        file = self.upload(draft, operation)['item']
        self.assertEqual(self.upload(draft, operation)['item']['id'], file['id'])
        self.assertEqual(Attachment.objects.count(), 1)
        self.upload(draft, user='buyer', status=404)
        self.api('get', f"attachments/?objectType=payment-draft&objectId={draft['id']}", user='finance', status=404)
        current = self.api('get', f"settlement/drafts/{draft['id']}")['item']
        data = self.body(attachmentDraftId=draft['id'], submissionMaterials={'evidenceTypes': ['contract'], 'warehouseNo': '手填索引', 'attachmentIds': [file['id']]})
        command = self.cmd(ledgerId=str(self.ledger.pk), requests=[data], draftId=draft['id'], draftVersion=int(current['version']))
        command['previewToken'] = self.api('post', 'settlement/requests/group-preview', command)['item']['previewToken']
        row = self.api('post', 'settlement/requests/batch', command, status=201)['item']['requests'][0]
        replay = self.api('post', 'settlement/requests/batch', command, status=201)['item']['requests'][0]
        self.assertEqual(row['id'], replay['id']); self.assertEqual(PaymentRequest.objects.count(), 1)
        self.assertEqual(row['submissionMaterials']['attachments'][0]['sha256'], file['sha256'])
        self.assertEqual(AttachmentLink.objects.filter(object_type='payment', object_id=row['id']).count(), 1)
        result = self.api('get', f"attachments/?objectType=payment-draft&objectId={draft['id']}", user='finance')
        self.assertEqual(result['items'][0]['id'], file['id'])
        request = self.factory.get(PREFIX + f"attachments/{file['id']}?inline=1")
        request.auth_user_id = 'finance'; request.auth_user_name = 'finance'
        request.auth_actor_user_id = 'finance'; request.auth_is_proxy = False
        request.auth_can_use_system_admin = False
        match = resolve(request.path)
        response = match.func(request, **match.kwargs)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertEqual(response['Cache-Control'], 'private, no-store')
        self.assertEqual(b''.join(response.streaming_content), b'%PDF-1.4\nproof')
        # Close the stream without emitting request_finished inside TestCase's transaction.
        response.file_to_stream.close()
        self.assertEqual(PaymentDraft.objects.get(pk=draft['id']).status, 'submitted')
        self.upload(current, status=403)

    def test_invalid_material_reference_does_not_reserve_or_submit_draft(self):
        expense = self.expense()
        draft = self.api('post', 'settlement/drafts', self.body(), status=201)['item']
        body = self.expense_payload(expense, purpose='辅费付款', paymentFormVersion=1, suggestedCashAccountId=str(self.cash.pk), attachmentDraftId=draft['id'], submissionMaterials={'attachmentIds': [str(uuid4())]})
        self.api('post', 'settlement/requests', body, status=409)
        self.assertFalse(PaymentRequest.objects.exists())
        self.assertEqual(PaymentDraft.objects.get(pk=draft['id']).status, 'draft')
        self.assertEqual(self.api('get', f'settlement/sources/expense/{expense.pk}')['item']['source']['available'], '100.000000')

    def test_parties_search_real_codes_and_readonly_scope(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        self.expense(issuer='真实服务商')
        with CaptureQueriesContext(connection) as queries:
            result = self.api('get', 'settlement/payment-parties?category=expense&search=真实&pageSize=20')
        self.assertEqual(result['total'], 1); self.assertEqual(result['items'][0]['name'], '真实服务商')
        self.assertFalse(any(query['sql'].split()[0] in ('INSERT', 'UPDATE', 'DELETE') for query in queries))
        result = self.api('get', f'settlement/payment-parties?category=non_order&search={self.profile.supplier.code}&pageSize=20')
        self.assertEqual(result['items'][0]['code'], self.profile.supplier.code)
        self.profile.settlement_snapshot = {'bankName': '共享供应商维护银行', 'bankAccount': 'SHARED-ACCOUNT'}
        self.profile.save(update_fields=['settlement_snapshot'])
        result = self.api('get', f'settlement/payment-parties?category=non_order&ledgerId={self.other.pk}&search={self.profile.supplier.code}')
        self.assertEqual(result['items'][0]['bank'], '共享供应商维护银行')
        self.assertEqual(result['items'][0]['account'], 'SHARED-ACCOUNT')
        self.api('get', 'settlement/payment-parties', user='finance', status=403)
        self.api('get', f'settlement/payment-parties?ledgerId={uuid4()}', status=403)
        self.api('get', 'settlement/payment-parties?ledgerId=all', status=400)

    def test_returned_application_reuses_its_material_without_editing_old_draft(self):
        draft = self.api('post', 'settlement/drafts', self.body(), status=201)['item']
        file = self.upload(draft)['item']
        data = self.body(attachmentDraftId=draft['id'], submissionMaterials={'attachmentIds': [file['id']]})
        original = self.api('post', 'settlement/requests', data, status=201)['item']
        original = self.api('post', f"settlement/requests/{original['id']}/transition",
            self.cmd(action='withdraw', expectedVersion=int(original['version'])))['item']
        copied = self.body(resubmissionOf=original['id'], submissionMaterials={'attachmentIds': [file['id']]})
        new = self.api('post', 'settlement/requests', copied, status=201)['item']
        self.assertEqual(str(PaymentRequest.objects.get(pk=new['id']).resubmission_of_id), original['id'])
        self.assertEqual(new['submissionMaterials']['attachments'][0]['id'], file['id'])
        self.assertTrue(AttachmentLink.objects.filter(object_type='payment', object_id=new['id'], attachment_id=file['id']).exists())
        copied['operationId'] = str(uuid4())
        self.api('post', 'settlement/requests', copied, status=409)
        self.assertEqual(PaymentRequest.objects.count(), 2)

    def test_group_token_invalidated_and_partial_creation_rolls_back(self):
        data = self.body()
        command = self.cmd(ledgerId=str(self.ledger.pk), requests=[data])
        command['previewToken'] = self.api('post', 'settlement/requests/group-preview', command)['item']['previewToken']
        command['requests'][0]['submissionMaterials'] = {'warehouseNo': 'CHANGED'}
        self.api('post', 'settlement/requests/batch', command, status=409)
        self.assertFalse(PaymentRequest.objects.exists())
        second = self.body(bankAccount='DIFFERENT', supervisorUserId='manager')
        command = self.cmd(ledgerId=str(self.ledger.pk), requests=[self.body(), second])
        command['previewToken'] = self.api('post', 'settlement/requests/group-preview', command)['item']['previewToken']
        self.api('post', 'settlement/requests/batch', command, status=400)
        self.assertFalse(PaymentRequest.objects.exists())
