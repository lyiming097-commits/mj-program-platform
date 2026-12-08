import copy
import json
from unittest.mock import patch

from django.test import RequestFactory, TestCase
from django.utils import timezone

from .api.sales_records import handle_local_sales_resource
from .models import (AppBusinessRoleAssignment, SalesOrderRecord, SalesOrderLine,
    SalesShipmentRecord, SalesShipmentLine, SalesInvoiceRecord, SalesInvoiceAllocation,
    SalesPaymentRecord, SalesPaymentAllocation, SalesExpenseRecord, SalesExpenseAllocation)
from .services.order_stage_restart import is_restarted


class StageRestartTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        for user, role in [('sales', 'sales'), ('commercial', 'handler'), ('other', 'handler'), ('finance', 'finance'), ('manager', 'manager')]:
            AppBusinessRoleAssignment.objects.create(employee_id=user, role=role)
        self.enterContext(patch('production_order_new_api.services.order_stage_access.get_request_app_permission', return_value=''))
        self.enterContext(patch('production_order_new_api.api.sales_records.get_request_app_permission', return_value=''))
        self.order = SalesOrderRecord.objects.create(
            project_name='保留原业务数据', owner_user_id='sales', business_user_id='commercial',
            order_no='HT-RETAIN-1', contract_type='标准合同', contract_amount=100,
            locked_at=timezone.now(), split_locked_at=timezone.now(),
            production_status='completed',
            details={'delivery': {'date': '2026-12-20', 'leadTimeText': '约定保留'}, 'attachments': [{'id': 'old-file', 'name': '保留合同.pdf'}]},
        )
        self.order.stored_attachments.create(owner_type='order', name='保留合同.pdf', storage_key='stage-restart-test.pdf')
        self.order.lines.create(crm_product_line_id='original-product', product_name='保留设备', quantity=2, unit_price=50)
        shipment = self.order.shipments.create(shipment_date='2026-11-30', tracking_no='保留物流', created_by_id='commercial')
        shipment.lines.create(crm_product_line_id='original-product', product_name='保留设备', shipped_quantity=1)
        invoice = SalesInvoiceRecord.objects.create(status='已开票', total_amount=50, invoice_number='FP-KEEP', created_by_id='commercial')
        invoice.allocations.create(order=self.order, amount=50)
        payment = SalesPaymentRecord.objects.create(total_amount=60, payment_number='SK-KEEP', created_by_id='commercial')
        payment.allocations.create(order=self.order, amount=60)
        expense = SalesExpenseRecord.objects.create(name='保留运费', total_amount=10, expense_date='2026-11-30', created_by_id='commercial')
        expense.allocations.create(order=self.order, amount=10, target_level='order')
        self.record_models = [SalesOrderLine, SalesShipmentRecord, SalesShipmentLine, SalesInvoiceRecord,
            SalesInvoiceAllocation, SalesPaymentRecord, SalesPaymentAllocation, SalesExpenseRecord, SalesExpenseAllocation]

    def call(self, action=None, stage='contract', user='commercial', revision=True, actor=None, extra=None):
        self.order.refresh_from_db()
        data = {'action': action, 'stage': stage}
        if revision:
            data['updatedAt'] = self.order.updated_at.isoformat() if revision is True else revision
        data.update(extra or {})
        req = self.factory.get('/') if action is None else self.factory.put('/', json.dumps(data), content_type='application/json')
        req.auth_user_id = user; req.auth_user_name = user
        req.auth_actor_user_id = actor or user; req.auth_actor_name = actor or user; req.auth_is_proxy = bool(actor)
        res = handle_local_sales_resource(req, f'contracts/{self.order.pk}')
        return res.status_code, json.loads(res.content)

    def success(self, action, stage='contract', **kwargs):
        status, body = self.call(action, stage, **kwargs)
        self.assertEqual(status, 200, body)
        return body['item']

    def business_snapshot(self):
        self.order.refresh_from_db()
        fields = copy.deepcopy(SalesOrderRecord.objects.filter(pk=self.order.pk).values().get())
        for key in ['execution_history', 'updated_at', 'updated_by_id', 'updated_by_name']:
            fields.pop(key)
        return fields, [list(model.objects.order_by('pk').values()) for model in self.record_models]

    def test_restart_and_confirm_preserve_business_and_every_other_stage(self):
        self.success('confirm_stage', 'agreements')
        self.success('confirm_stage', 'expense')
        self.order.archived_at = timezone.now()
        self.order.save(update_fields=['archived_at'])
        before = self.business_snapshot()
        original = self.call()[1]['item']['stageWorkflow']['stages']
        stages = self.success('restart_stage')['stageWorkflow']['stages']
        self.assertEqual(stages['contract']['state'], 'current')
        self.assertTrue(stages['contract']['canConfirm'])
        for key in stages.keys() - {'contract'}:
            self.assertEqual(stages[key], original[key], key)
        self.assertEqual(self.business_snapshot(), before)
        self.assertEqual(self.success('confirm_stage')['stageWorkflow']['stages']['contract']['state'], 'completed')
        self.assertEqual(self.business_snapshot(), before)

    def test_stage_completion_requires_explicit_action_and_sufficient_business_totals(self):
        for stage in ['production', 'shipping', 'invoice', 'payment', 'expense', 'agreements']:
            stages = self.call()[1]['item']['stageWorkflow']['stages']
            self.assertEqual(stages[stage]['state'], 'current')
            self.assertFalse(stages[stage]['canRestart'])
            self.assertEqual(self.call('restart_stage', stage)[0], 409)
        for stage in ['shipping', 'invoice', 'payment']:
            self.assertEqual(self.call('confirm_stage', stage)[0], 409)
        for stage in ['production', 'expense', 'agreements']:
            stages = self.success('confirm_stage', stage)['stageWorkflow']['stages']
            self.assertTrue(stages[stage]['confirmed'])
            self.assertIn('confirmedAt', stages[stage])
            self.assertEqual(stages[stage]['confirmedByName'], 'commercial')

    def test_restarted_review_does_not_block_contract_confirmation(self):
        self.success('restart_stage', 'contract')
        self.order.refresh_from_db()
        item = self.success('confirm_stage', 'agreements')
        self.assertEqual(item['stageWorkflow']['stages']['contract']['state'], 'current')
        self.assertEqual(item['stageWorkflow']['stages']['agreements']['state'], 'completed')

    def test_optional_stage_uses_persisted_disposition_and_manual_confirmation(self):
        for stage in ['design', 'procurement']:
            with self.subTest(stage=stage):
                self.assertEqual(self.call('confirm_stage', stage)[0], 409)
                item = self.success('record_stage_disposition', stage, extra={'disposition': 'not_required'})
                state = item['stageWorkflow']['stages'][stage]
                self.assertEqual(state['state'], 'current')
                self.assertTrue(state['canConfirm'])
                self.assertEqual(state['disposition'], 'not_required')
                self.success('confirm_stage', stage)
                self.assertEqual(self.call('record_stage_disposition', stage, extra={'disposition': 'handled'})[0], 409)
                state = self.success('restart_stage', stage)['stageWorkflow']['stages'][stage]
                self.assertEqual(state['state'], 'current')
                self.assertEqual(state['disposition'], 'not_required')
                item = self.success('record_stage_disposition', stage, extra={'disposition': 'handled'})
                self.assertEqual(item['stageWorkflow']['stages'][stage]['disposition'], 'handled')
                self.success('confirm_stage', stage)
        self.assertEqual(self.call('record_stage_disposition', 'payment', extra={'disposition': 'not_required'})[0], 400)

    def test_old_cascading_restart_only_reopens_its_original_target(self):
        self.order.execution_history = [
            {'action': 'restart_stage', 'after': {'stage': 'contract', 'affectedStages': ['contract', 'split', 'invoice', 'archive']}},
            {'action': 'confirm_stage', 'after': {'stage': 'invoice', 'pending': False}},
        ]
        self.order.archived_at = timezone.now()
        self.order.save()
        stages = self.call()[1]['item']['stageWorkflow']['stages']
        self.assertEqual(stages['contract']['state'], 'current')
        self.assertTrue(stages['contract']['restarted'])
        self.assertEqual(stages['split']['state'], 'completed')
        self.assertEqual(stages['invoice']['state'], 'current')
        self.assertFalse(stages['invoice']['restarted'])
        self.assertEqual(stages['archive']['state'], 'completed')

    def test_role_object_proxy_permissions_and_required_revision(self):
        before = self.business_snapshot()
        for user in ['sales', 'other', 'finance']:
            status, body = self.call('restart_stage', user=user, actor='manager')
            self.assertEqual(status, 403, body)
        for revision in [False, 'stale']:
            status, body = self.call('restart_stage', revision=revision)
            self.assertIn(status, [400, 409], body)
        self.assertEqual(self.call('restart_stage', 'unknown')[0], 400)
        self.assertEqual(self.business_snapshot(), before)
        self.order.refresh_from_db(); self.assertEqual(self.order.execution_history, [])
        self.success('restart_stage', actor='manager')
        self.order.refresh_from_db(); event = self.order.execution_history[-1]
        self.assertEqual(event['actorId'], 'manager')
        self.assertEqual(event['effectiveUserId'], 'commercial')
        self.assertEqual(self.call('confirm_stage', user='sales', actor='manager')[0], 403)

    def test_old_revision_duplicate_and_repeated_restart(self):
        old = self.order.updated_at.isoformat()
        self.success('restart_stage')
        self.assertEqual(self.call('confirm_stage', revision=old)[0], 409)
        self.success('confirm_stage')
        self.assertEqual(self.call('confirm_stage')[0], 409)
        self.success('restart_stage')
        self.order.refresh_from_db(); self.assertTrue(is_restarted(self.order, 'contract'))

    def test_archived_completed_order_retains_lifecycle_and_archive_stamp(self):
        self.order.lifecycle = 'completed'; self.order.archived_at = timezone.now(); self.order.save()
        before = self.business_snapshot()
        self.success('restart_stage', 'archive')
        self.success('confirm_stage', 'archive')
        self.assertEqual(self.business_snapshot(), before)

    def test_application_restart_does_not_restore_obsolete_application_draft(self):
        self.order.execution_history = [{'action': 'submit_application', 'after': {
            'applicantUserId': 'sales', 'formData': {'projectName': '旧草稿', 'contractDetails': {'productLines': []}},
        }}]
        self.order.save()
        self.success('confirm_stage', 'application', user='sales')
        item = self.success('restart_stage', 'application', user='sales')
        self.assertEqual(item['name'], '保留原业务数据')
        self.assertEqual(len(item['contractDetails']['productLines']), 1)
        self.success('confirm_stage', 'application', user='sales')

    def test_failure_rolls_back_event_and_revision(self):
        revision = self.order.updated_at
        with patch('production_order_new_api.services.order_stage_restart.execution_history', side_effect=RuntimeError('rollback')):
            with self.assertRaises(RuntimeError):
                self.call('restart_stage')
        self.order.refresh_from_db()
        self.assertEqual(self.order.updated_at, revision)
        self.assertEqual(self.order.execution_history, [])

    def test_business_write_invalidates_stale_confirmation_revision(self):
        SalesInvoiceAllocation.objects.filter(order=self.order).update(amount=100)
        self.success('confirm_stage', 'invoice')
        item = self.success('restart_stage', 'invoice')
        invoice = SalesInvoiceRecord.objects.get()
        req = self.factory.put('/', json.dumps({'status': '已作废', 'updatedAt': invoice.updated_at.isoformat()}), content_type='application/json')
        req.auth_user_id = 'commercial'; req.auth_user_name = 'commercial'
        res = handle_local_sales_resource(req, f'invoice-applications/{invoice.pk}')
        self.assertEqual(res.status_code, 200, res.content)
        status, body = self.call('confirm_stage', 'invoice', revision=item['updatedAt'])
        self.assertEqual(status, 409, body)

    def test_incomplete_stages_cannot_restart_or_change_revision(self):
        self.order.split_locked_at = None
        self.order.production_status = 'preparing'
        self.order.save()
        before = list(SalesOrderRecord.objects.filter(pk=self.order.pk).values())
        status, body = self.call()
        self.assertEqual(status, 200)
        unfinished = ['application', 'split', 'design', 'procurement', 'production', 'shipping', 'invoice', 'payment', 'expense', 'archive']
        for stage in unfinished:
            with self.subTest(stage=stage):
                self.assertFalse(body['item']['stageWorkflow']['stages'][stage]['canRestart'])
                status, error = self.call('restart_stage', stage)
                self.assertEqual(status, 409, error)
                self.assertEqual(list(SalesOrderRecord.objects.filter(pk=self.order.pk).values()), before)
        self.assertTrue(body['item']['stageWorkflow']['stages']['contract']['canRestart'])
        self.assertTrue(body['item']['stageWorkflow']['stages']['agreements']['canConfirm'])

    def test_pending_stage_cannot_restart_twice(self):
        item = self.success('restart_stage', 'split')
        self.assertFalse(item['stageWorkflow']['stages']['split']['canRestart'])
        before = list(SalesOrderRecord.objects.filter(pk=self.order.pk).values())
        self.assertEqual(self.call('restart_stage', 'split')[0], 409)
        self.assertEqual(list(SalesOrderRecord.objects.filter(pk=self.order.pk).values()), before)
        self.success('confirm_stage', 'split')
        self.success('restart_stage', 'split')

    def test_fulfillment_siblings_and_archive_complete_and_restart_independently(self):
        SalesShipmentLine.objects.update(shipped_quantity=2)
        SalesInvoiceAllocation.objects.update(amount=100)
        SalesPaymentAllocation.objects.update(amount=100)
        for stage in ['shipping', 'invoice', 'payment', 'expense']:
            self.success('confirm_stage', stage)
        self.order.archived_at = timezone.now()
        self.order.save(update_fields=['archived_at'])
        stages = self.success('restart_stage', 'shipping')['stageWorkflow']['stages']
        self.assertEqual(stages['shipping']['state'], 'current')
        for stage in ['invoice', 'payment', 'expense', 'archive']:
            self.assertEqual(stages[stage]['state'], 'completed', stage)
        self.success('restart_stage', 'payment')
        self.success('confirm_stage', 'payment')
        self.success('confirm_stage', 'shipping')

    def test_restarted_split_confirmation_materializes_saved_products(self):
        self.success('restart_stage', 'split')
        self.success('save_split_products', 'split', extra={'splitProductLines': []})
        item = self.success('confirm_stage', 'split')
        self.assertEqual(item['stageWorkflow']['stages']['split']['state'], 'completed')
        self.order.refresh_from_db()
        self.assertEqual(len(self.order.split_product_lines), 1)
        self.assertTrue(self.order.split_product_lines[0]['isContractFallback'])
        self.assertEqual(SalesShipmentLine.objects.get().shipped_quantity, 1)

    def test_restarted_split_rejects_results_below_existing_shipments(self):
        self.success('restart_stage', 'split')
        # Simulate an inconsistent historical result. Reconfirmation must validate
        # business constraints even when it bypasses the normal editing handler.
        self.order.lines.update(quantity=0)
        before = self.business_snapshot()
        status, body = self.call('confirm_stage', 'split')
        self.assertEqual(status, 409, body)
        self.assertEqual(body['code'], 'SPLIT_PRODUCT_QUANTITY_BELOW_SHIPPED')
        self.assertEqual(self.business_snapshot(), before)

    def test_incomplete_contract_details_and_empty_totals_cannot_restart(self):
        self.order.details = {}
        self.order.stored_attachments.all().delete()
        self.order.contract_amount = 0
        self.order.save()
        SalesShipmentLine.objects.all().delete()
        self.order.lines.all().delete()
        for stage in ['agreements', 'shipping', 'invoice', 'payment']:
            self.assertFalse(self.call()[1]['item']['stageWorkflow']['stages'][stage]['canRestart'])
            self.assertEqual(self.call('restart_stage', stage)[0], 409)


    def test_split_confirmation_atomically_queues_actual_proxy_identity(self):
        from .procurement_bridge.models import ProcurementPublicationJob, ProcurementRelease
        self.success('restart_stage','split')
        self.success('confirm_stage','split',actor='real-operator')
        job=ProcurementPublicationJob.objects.get(order=self.order)
        self.assertEqual(job.status,'pending')
        self.assertEqual(job.operator,{'userId':'commercial','actorUserId':'real-operator','isProxy':True})
        self.assertFalse(ProcurementRelease.objects.exists())

    def test_split_confirmation_rejects_missing_dates_and_accepts_saved_preparation(self):
        from .procurement_bridge.models import ProcurementPublicationJob, ProcurementRelease
        from .procurement_bridge.preparation import save_preparation, source_rows

        self.order.split_locked_at = None
        self.order.details['delivery'].pop('date')
        self.order.save()
        before = self.order.updated_at, self.order.execution_history
        for action in ('lock_split_products', 'confirm_stage'):
            with self.subTest(action=action):
                status, body = self.call(action, 'split')
                self.assertEqual(status, 400, body)
                self.assertEqual(body['code'], 'SPLIT_PROCUREMENT_DUE_DATE_REQUIRED')
                self.assertIn('保留设备', body['error'])
                self.assertIn('要求交期', body['error'])
                self.order.refresh_from_db()
                self.assertEqual((self.order.updated_at, self.order.execution_history), before)
                self.assertIsNone(self.order.split_locked_at)
                self.assertFalse(ProcurementPublicationJob.objects.exists())

        request = self.factory.get('/', {'checkSplitProcurementDates': '1'})
        request.auth_user_id = 'commercial'
        check = handle_local_sales_resource(request, f'contracts/{self.order.pk}')
        self.assertEqual(check.status_code, 200)
        self.assertEqual(json.loads(check.content)['splitConfirmationIssues'][0]['itemName'], '保留设备')
        line_id = source_rows(self.order)[0]['sourceLineId']
        saved = save_preparation(request, self.order.pk, {
            'expectedUpdatedAt': self.order.updated_at.isoformat(), 'allowIncomplete': True,
            'preparation': {'documentDate': '', 'requesterUserId': '', 'companySubjectId': '',
                'packagingMethod': '', 'warrantyPeriod': '', 'note': '', 'attachments': [],
                'lines': [{'sourceLineId': line_id, 'requiresProcurement': True, 'requestedDueDate': '2026-12-20'}]},
        })
        self.assertFalse(ProcurementPublicationJob.objects.exists())
        self.success('lock_split_products', 'split')
        self.assertEqual(ProcurementPublicationJob.objects.get(order=self.order).status, 'pending')
        self.assertFalse(ProcurementRelease.objects.exists())

        self.success('restart_stage', 'split')
        saved.data['lines'][0]['requestedDueDate'] = '2026-02-30'
        saved.save(update_fields=['data'])
        status, body = self.call('confirm_stage', 'split')
        self.assertEqual(status, 400, body)
        self.assertEqual(body['code'], 'SPLIT_PROCUREMENT_DUE_DATE_REQUIRED')
        self.assertIn('有效的明确日期', body['error'])
        self.assertTrue(is_restarted(self.order, 'split'))
        self.assertFalse(ProcurementPublicationJob.objects.filter(order=self.order, status='pending').exists())

        saved.data['lines'][0]['requiresProcurement'] = False
        saved.save(update_fields=['data'])
        self.success('confirm_stage', 'split')
