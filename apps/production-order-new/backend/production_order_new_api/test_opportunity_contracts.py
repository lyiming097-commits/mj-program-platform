import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from .api.contract_register import contract_register, contract_register_detail
from .api.contract_register_attachments import contract_attachments, contract_attachment_detail
from .api.crm_parity import crm_parity
from .api.opportunity_contracts import contract_opportunity_binding, opportunity_contracts
from .crm_client import CrmProjectClientError
from .models import ContractRegister, ContractRegisterAttachment
from .services.opportunity_bindings import annotate_contract_bindings, display_stage


class OpportunityContractTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.enterContext(patch('production_order_new_api.api.contract_register.get_request_app_permission', return_value='user'))
        self.crm = self.enterContext(patch('production_order_new_api.api.opportunity_contracts.get_crm_opportunity', return_value={'item': {'id': 'OPP-1', 'name': '授权商机', 'customerName': '客户'}}))
        self.enterContext(patch('production_order_new_api.api.opportunity_contracts.extract_request_auth_token', return_value='effective-token'))
        self.storage = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(override_settings(FINANCE_ATTACHMENT_ROOT=self.storage))
        self.record = ContractRegister.objects.create(contract_no='LOCAL-1', name='本地合同', party_a='甲', party_b='乙', amount='100.00', owner_user_id='sales', owner_name='业务员')

    def call(self, view, method='GET', data=None, *, user='sales', roles=('sales',), multipart=False, actor=None, **kwargs):
        req = getattr(self.factory, method.lower())('/api/production-order-new/contract-register', data or {}) if multipart or method == 'GET' else getattr(self.factory, method.lower())('/api/production-order-new/contract-register', json.dumps(data or {}), content_type='application/json')
        req.auth_user_id = user; req.auth_user_name = user
        req.auth_actor_user_id = actor or user; req.auth_actor_name = actor or user
        req.auth_token_claims = {'businessRoles': list(roles)}
        req.auth_is_proxy = bool(actor and actor != user)
        return view(req, **kwargs)

    def bind(self, target='OPP-1', **kwargs):
        self.record.refresh_from_db()
        return self.call(contract_opportunity_binding, 'PUT', {'opportunityId': target, 'updatedAt': self.record.updated_at.isoformat()}, record_id=self.record.pk, **kwargs)

    def upload(self, name='盖章合同.pdf', content=b'%PDF-1.4 test', revision=None, **kwargs):
        self.record.refresh_from_db()
        return self.call(contract_attachments, 'POST', {'updatedAt': revision or self.record.updated_at.isoformat(), 'file': SimpleUploadedFile(name, content)}, multipart=True, record_id=self.record.pk, **kwargs)

    def test_binding_is_a_parallel_branch_and_preserves_crm_source_stage(self):
        self.assertEqual(self.bind().status_code, 200)
        self.crm.assert_called_once_with('OPP-1', 'effective-token', request_id='')
        for stage in ('在跟线索', '方案渗透', '已签合同', '失败/放弃'):
            item = {'id': 'OPP-1', 'stage': stage, 'status': '失败/放弃' if stage == '失败/放弃' else '进行中'}
            annotate_contract_bindings([item])
            self.assertEqual(display_stage(item), stage)
            self.assertEqual(item['stage'], stage)
        self.assertEqual(self.bind('').status_code, 200)
        current = {'id': 'OPP-1', 'stage': '中标待签'}
        annotate_contract_bindings([current])
        self.assertEqual(display_stage(current), '中标待签')
        self.assertEqual(ContractRegister.objects.count(), 1)

    def test_multiple_contracts_and_soft_deletion_have_one_authoritative_count(self):
        self.bind()
        extra = ContractRegister.objects.create(contract_no='LOCAL-2', name='第二份', amount=2, owner_user_id='other', crm_opportunity_id='OPP-1')
        item = {'id': 'OPP-1', 'stage': '方案渗透'}
        annotate_contract_bindings([item]); self.assertEqual(item['localContractCount'], 2)
        self.bind(''); annotate_contract_bindings([item]); self.assertEqual(item['localContractCount'], 1)
        extra.deleted_at = timezone.now(); extra.save()
        annotate_contract_bindings([item]); self.assertEqual(item['localContractCount'], 0)

    def test_binding_permissions_conflict_and_crm_failure_preserve_record(self):
        self.assertEqual(self.bind(user='other').status_code, 404)
        self.assertEqual(self.bind(user='finance', roles=('finance',)).status_code, 403)
        self.assertEqual(self.bind(user='target', roles=(), actor='admin').status_code, 403)
        self.assertEqual(self.call(contract_opportunity_binding, 'PUT', {'opportunityId': 'OPP-1', 'updatedAt': 'stale'}, record_id=self.record.pk).status_code, 409)
        self.crm.side_effect = CrmProjectClientError('denied', 403, 'DENIED')
        self.assertEqual(self.bind().status_code, 403)
        self.record.refresh_from_db(); self.assertEqual(self.record.crm_opportunity_id, '')
        self.crm.side_effect = None
        self.assertEqual(self.bind(actor='operator').status_code, 200)
        self.record.refresh_from_db(); self.assertEqual(self.record.updated_by_id, 'operator')
        self.assertEqual(self.bind('OPP-2').status_code, 409)

    def test_authorized_opportunity_view_exposes_count_but_not_other_users_contract_contents(self):
        self.bind()
        ContractRegister.objects.create(contract_no='PRIVATE', name='不可泄漏的合同', amount=10, owner_user_id='other', crm_opportunity_id='OPP-1')
        response = self.call(opportunity_contracts, opportunity_id='OPP-1')
        payload = json.loads(response.content)
        self.assertEqual(payload['bindingCount'], 2)
        self.assertEqual([row['name'] for row in payload['items']], ['本地合同'])
        self.assertNotIn('不可泄漏', response.content.decode())
        self.crm.side_effect = CrmProjectClientError('denied', 404, 'DENIED')
        self.assertEqual(self.call(opportunity_contracts, opportunity_id='OPP-1').status_code, 404)

    def test_overlay_only_queries_authorized_crm_results_and_never_forges_stage(self):
        self.bind()
        upstream = {'statusCode': 200, 'contentType': 'application/json', 'body': json.dumps({'items': [{'id': 'OPP-1', 'stage': '在跟线索', 'localContractCount': 99}, {'id': 'OPP-2', 'stage': '失败/放弃', 'localContractCount': 99}]}).encode()}
        with patch('production_order_new_api.api.crm_parity.proxy_crm_parity_request', return_value=upstream):
            response = self.call(crm_parity, resource='opportunities')
            self.assertEqual(response['Cache-Control'], 'private, no-store')
            result = json.loads(response.content)
        self.assertEqual([row['localContractCount'] for row in result['items']], [1, 0])
        self.assertEqual([row['localWorkflowStage'] for row in result['items']], ['', ''])
        self.assertEqual(result['items'][0]['stage'], '在跟线索')
        with patch('production_order_new_api.api.crm_parity.proxy_crm_parity_request', return_value={**upstream, 'statusCode': 403}), patch('production_order_new_api.api.crm_parity.annotate_contract_bindings') as annotation:
            self.assertEqual(self.call(crm_parity, resource='opportunities').status_code, 403)
            annotation.assert_not_called()

    def test_existing_contract_picker_limits_to_editable_unbound_records(self):
        ContractRegister.objects.create(contract_no='FOREIGN', name='别人的合同', amount=1, owner_user_id='other')
        response = self.call(contract_register, data={'unbound': '1', 'editable': '1'})
        self.assertEqual([row['id'] for row in json.loads(response.content)['items']], [str(self.record.pk)])
        self.bind()
        self.assertEqual(json.loads(self.call(contract_register, data={'unbound': '1', 'editable': '1'}).content)['items'], [])
        self.assertEqual(json.loads(self.call(contract_register, data={'unbound': '1', 'editable': '1'}, roles=('finance',)).content)['items'], [])

    def test_attachment_persists_downloads_and_unbind_does_not_remove_files(self):
        self.bind()
        before = self.record.updated_at.isoformat()
        response = self.upload(actor='operator'); self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content); self.assertNotEqual(payload['updatedAt'], before)
        file = ContractRegisterAttachment.objects.get(); self.assertEqual(file.created_by_id, 'operator')
        path = Path(self.storage) / 'contract-register' / file.storage_key
        self.assertEqual(path.read_bytes(), b'%PDF-1.4 test')
        self.assertEqual(json.loads(self.call(contract_register_detail, record_id=self.record.pk).content)['item']['attachments'][0]['name'], '盖章合同.pdf')
        self.bind('')
        download = self.call(contract_attachment_detail, record_id=self.record.pk, attachment_id=file.pk)
        # RequestFactory has no request lifecycle; closing the response would
        # emit request_finished and close TestCase's PostgreSQL transaction.
        with download.file_to_stream:
            self.assertEqual(b''.join(download.streaming_content), b'%PDF-1.4 test')
        self.assertEqual(download['Cache-Control'], 'private, no-store')
        self.assertIn('attachment', download['Content-Disposition'])

    def test_attachment_access_validation_and_concurrent_change(self):
        self.assertEqual(self.upload(user='other').status_code, 404)
        self.assertEqual(self.upload(roles=('finance',)).status_code, 403)
        self.assertEqual(self.upload(name='payload.html').status_code, 400)
        self.assertEqual(self.upload(content=b'').status_code, 400)
        self.assertEqual(self.upload(content=b'a' * (10 * 1024 * 1024 + 1)).status_code, 400)
        self.assertEqual(self.upload(revision='stale').status_code, 409)
        self.assertEqual(ContractRegisterAttachment.objects.count(), 0)
        result = json.loads(self.upload().content); file = ContractRegisterAttachment.objects.get()
        self.assertEqual(self.call(contract_attachment_detail, user='other', record_id=self.record.pk, attachment_id=file.pk).status_code, 404)
        self.assertEqual(self.call(contract_attachment_detail, 'DELETE', {'updatedAt': result['updatedAt']}, roles=('finance',), record_id=self.record.pk, attachment_id=file.pk).status_code, 403)
        self.assertEqual(self.call(contract_attachment_detail, 'DELETE', {'updatedAt': 'stale'}, record_id=self.record.pk, attachment_id=file.pk).status_code, 409)
        self.assertEqual(self.call(contract_attachment_detail, 'DELETE', {'updatedAt': result['updatedAt']}, record_id=self.record.pk, attachment_id=file.pk).status_code, 200)
        self.assertEqual(self.call(contract_attachment_detail, record_id=self.record.pk, attachment_id=file.pk).status_code, 404)

    def test_attachment_failure_cleans_file_and_deleted_contract_cannot_download(self):
        with patch('production_order_new_api.api.contract_register_attachments.touch', side_effect=RuntimeError('test rollback')):
            with self.assertRaises(RuntimeError): self.upload()
        self.assertFalse(any(path.is_file() for path in Path(self.storage).rglob('*')))
        self.assertEqual(ContractRegisterAttachment.objects.count(), 0)
        self.upload(); file = ContractRegisterAttachment.objects.get()
        self.record.deleted_at = timezone.now(); self.record.save()
        self.assertEqual(self.call(contract_attachment_detail, record_id=self.record.pk, attachment_id=file.pk).status_code, 404)
