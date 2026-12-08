"""Receipt may change live purchasers without rewriting the approved source basis."""
from unittest.mock import patch
from uuid import uuid4

from django.db import connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings

from .base import ProcurementTests, ProcurementMixin, organization
from .receipt_fixtures import approved_multi
from .test_parts_planning import PartsPlanningFixtures
from ..access.models import BusinessRoleRule
from ..audit.models import BusinessAction
from ..purchases.models import PurchaseOrder
from ..purchases.prepurchase_models import PrePurchase
from ..settings.models import GlobalProcurementSettings
from ..tasks.models import ProcurementTask, TaskAssignment
from ..tasks.queries import task_signature


class ReceiptPurchaserOverrideTests(ProcurementTests):
    def receive(self, task, ids=None, *, assignments=None, reassignments=None, user='buyer', status=200, **extra):
        data = {'expectedVersion': task['version'], 'sourceSignature': task['sourceSignature'],
                'productIds': [task['products'][0]['id']] if ids is None else ids, 'note': '自定义接收'}
        if assignments is not None:
            data['assignments'] = assignments
        if reassignments is not None:
            data['reassignments'] = reassignments
        data.update(extra)
        return self.api('post', f"tasks/{task['id']}/receive", data, user=user, status=status)

    def test_feature_and_live_assignments_do_not_expose_signature_storage(self):
        for path in ('bootstrap', 'access/me'):
            response = self.api('get', path)
            access = response['access'] if path == 'bootstrap' else response
            self.assertTrue(access['features']['receiptPendingReassignment'])
            self.assertTrue(access['features']['receiptOwnProductsOnly'])
            self.assertEqual(access['permissionsVersion'], 3)
        task = approved_multi(self)
        self.assertTrue(all('signaturePurchaserUserId' not in row for row in task['assignments']))
        self.assertFalse(TaskAssignment.objects.filter(signature_purchaser_user_id__isnull=False).exists())

    def test_partial_override_keeps_signature_review_defaults_and_other_products(self):
        task = approved_multi(self)
        first, second, last = [p['id'] for p in task['products']]
        original_signature, snapshot = task['sourceSignature'], task['reviews'][0]['assignmentSnapshot']
        settings = GlobalProcurementSettings.objects.get(key='global').data
        task = self.receive(task, [second], reassignments=[{'productId': first, 'purchaserUserId': 'buyer2'}])['item']
        by_id = {a['taskProductId']: a for a in task['assignments']}
        self.assertEqual(task['sourceSignature'], original_signature)
        self.assertEqual(task['reviews'][0]['assignmentSnapshot'], snapshot)
        self.assertEqual(by_id[first]['purchaserUserId'], 'buyer2')
        self.assertIsNone(by_id[first]['receivedAt'])
        self.assertEqual(by_id[second]['purchaserUserId'], 'buyer')
        self.assertEqual(by_id[second]['receivedByUserId'], 'buyer')
        self.assertIsNone(by_id[last]['receivedAt'])
        self.assertEqual(task['status'], 'partially_received')
        self.assertEqual(GlobalProcurementSettings.objects.get(key='global').data, settings)
        self.assertEqual(TaskAssignment.objects.get(task_product_id=first).signature_purchaser_user_id, 'buyer')
        self.assertEqual(BusinessAction.objects.get(action='receive', object_id=task['id']).detail['productIds'], [second])
        task = self.receive(task, [first, last], user='buyer2')['item']
        self.assertEqual(task['status'], 'running')
        self.assertEqual(task['receiptSummary']['received'], 3)

    def test_legacy_receipt_and_explicit_unchanged_assignee_do_not_freeze_new_baseline(self):
        task = approved_multi(self)
        first, second = [p['id'] for p in task['products'][:2]]
        task = self.receive(task, [first])['item']
        task = self.receive(task, [second], assignments=[{'productId': second, 'purchaserUserId': 'buyer'}])['item']
        self.assertFalse(TaskAssignment.objects.filter(signature_purchaser_user_id__isnull=False).exists())
        self.assertEqual({a['purchaserUserId'] for a in task['assignments']}, {'buyer', 'buyer2'})

    def test_all_three_roles_can_receive_and_assign_any_eligible_business_role(self):
        for receiver, target in [('manager', 'buyer2'), ('supervisor', 'manager'), ('buyer', 'supervisor')]:
            with self.subTest(receiver=receiver), transaction.atomic():
                task = approved_multi(self, purchasers=(receiver, receiver, receiver))
                product = task['products'][0]['id']
                result = self.receive(task, [], reassignments=[{'productId': product, 'purchaserUserId': target}], user=receiver)['item']
                assignment = next(row for row in result['assignments'] if row['taskProductId'] == product)
                self.assertEqual((assignment['purchaserUserId'], assignment['receivedAt']), (target, None))
                transaction.set_rollback(True)

    def test_mismatched_duplicate_empty_and_extra_fields_are_atomic(self):
        task = approved_multi(self)
        first, second = [p['id'] for p in task['products'][:2]]
        entry = lambda product: {'productId': product, 'purchaserUserId': 'buyer2'}
        for ids, assignments in [([first], []), ([first], [entry(second)]),
                ([first], [entry(str(uuid4()))]), ([first, second], [entry(first)]),
                ([first, second], [entry(first), entry(first)]),
                ([first], [entry(first), entry(second)]),
                ([first], [{**entry(first), 'supply': 'buy'}])]:
            with self.subTest(assignments=assignments):
                self.receive(task, ids, assignments=assignments, status=400)
                self.assertEqual(self.task(task['id'])['version'], task['version'])
                self.assertFalse(TaskAssignment.objects.filter(task_id=task['id'], received_at__isnull=False).exists())
        for ids, transfers in [([first], [entry(first)]), ([], [entry(first), entry(first)]), ([], [entry(str(uuid4()))])]:
            self.receive(task, ids, reassignments=transfers, status=400)
        self.receive(task, [], status=400)
        self.assertEqual(self.task(task['id'])['version'], task['version'])

    def test_unknown_disabled_and_revoked_purchasers_are_rejected_before_any_write(self):
        task = approved_multi(self)
        ids = [p['id'] for p in task['products']]
        for target in ('unknown', 'outsider', ''):
            self.receive(task, [ids[0]], reassignments=[{'productId': ids[1], 'purchaserUserId': target}], status=400)
        departments, employees, revision = organization()
        next(row for row in employees if row['userId'] == 'buyer2')['accountStatus'] = 'disabled'
        with patch('procurement_management_api.access.queries.get_auth_organization_snapshot', return_value=(departments, employees, revision)):
            self.receive(task, [], reassignments=[{'productId': ids[0], 'purchaserUserId': 'buyer2'}], status=400)
        BusinessRoleRule.objects.filter(target_id='buyer2').delete()
        self.receive(task, [], reassignments=[{'productId': ids[0], 'purchaserUserId': 'buyer2'}], status=400)
        self.assertFalse(TaskAssignment.objects.filter(task_id=task['id'], signature_purchaser_user_id__isnull=False).exists())
        self.assertEqual(self.task(task['id'])['version'], task['version'])

    def test_failed_audit_rolls_back_override_and_receipt_together(self):
        task = approved_multi(self)
        product, receiving = [p['id'] for p in task['products'][:2]]
        with patch('procurement_management_api.tasks.intake.log', side_effect=RuntimeError('audit unavailable')):
            with self.assertRaises(RuntimeError):
                self.receive(task, [receiving], reassignments=[{'productId': product, 'purchaserUserId': 'buyer2'}])
        row = TaskAssignment.objects.get(task_product_id=product)
        self.assertEqual(row.purchaser_user_id, 'buyer')
        self.assertIsNone(row.signature_purchaser_user_id)
        self.assertIsNone(row.received_at)
        self.assertIsNone(TaskAssignment.objects.get(task_product_id=receiving).received_at)
        self.assertEqual(self.task(task['id'])['version'], task['version'])

    def test_inactive_original_purchaser_does_not_allow_substitute_receipt(self):
        task = approved_multi(self)
        product = task['products'][0]['id']
        departments, employees, revision = organization()
        next(row for row in employees if row['userId'] == 'buyer')['accountStatus'] = 'disabled'
        with patch('procurement_management_api.access.queries.get_auth_organization_snapshot', return_value=(departments, employees, revision)):
            self.receive(task, [], reassignments=[{'productId': product, 'purchaserUserId': 'buyer2'}], user='supervisor', status=403)
        self.assertEqual(self.task(task['id'])['version'], task['version'])
        self.assertFalse(TaskAssignment.objects.filter(task_id=task['id'], received_at__isnull=False).exists())

    def test_stale_version_source_change_and_already_received_products_cannot_reassign(self):
        task = approved_multi(self)
        product = task['products'][0]['id']
        assignment = [{'productId': product, 'purchaserUserId': 'buyer2'}]
        self.receive(task, [], reassignments=assignment, sourceSignature='stale', status=409)
        self.receive(task, [], reassignments=assignment, expectedVersion=9999, status=409)
        self.receive(task, [], reassignments=assignment, user='outsider', status=404)
        updated = self.receive(task, [], reassignments=assignment)['item']
        self.receive(task, [], reassignments=assignment, status=409)
        updated = self.receive(updated, [product], user='buyer2')['item']
        self.receive(updated, [], reassignments=[{'productId': product, 'purchaserUserId': 'supervisor'}], user='buyer2', status=409)
        self.assertEqual(TaskAssignment.objects.get(task_product_id=product).purchaser_user_id, 'buyer2')
        from ..demands.models import DemandDocument
        DemandDocument.objects.filter(task_links__task_id=task['id']).update(title='来源实际变更')
        self.receive(updated, [updated['products'][1]['id']], status=409)

    def test_proxy_audit_keeps_original_and_new_purchasers_separate_from_receiver(self):
        task = self.approved_task()
        product = task['products'][0]['id']
        result = self.api('post', f"tasks/{task['id']}/receive", {
            'expectedVersion': task['version'], 'sourceSignature': task['sourceSignature'],
            'productIds': [], 'reassignments': [{'productId': product, 'purchaserUserId': 'buyer2'}],
        }, user='buyer', actor='manager')['item']
        self.assertIsNone(result['receivedAt'])
        audit = BusinessAction.objects.get(action='receipt_reassigned', object_id=task['id'])
        self.assertEqual((audit.effective_user_id, audit.actor_user_id, audit.is_proxy), ('buyer', 'manager', True))
        self.assertEqual(audit.detail['assignmentChanges'][0]['previousPurchaserUserId'], 'buyer')
        self.assertEqual(audit.detail['assignmentChanges'][0]['purchaserUserId'], 'buyer2')
        self.assertFalse(BusinessAction.objects.filter(action='receive', object_id=task['id']).exists())

    def test_new_finished_purchase_uses_override_existing_order_is_unchanged(self):
        existing = self.purchase()
        task = self.approved_task()
        product = task['products'][0]['id']
        task = self.receive(task, [], reassignments=[{'productId': product, 'purchaserUserId': 'buyer2'}])['item']
        task = self.receive(task, [product], user='buyer2')['item']
        self.api('post', f"tasks/{task['id']}/flow/preparation", {
            'operationId': str(uuid4()), 'expectedVersion': task['version'], 'productId': product,
            'action': 'finished', 'quantity': '10', 'registeredDate': self.due, 'handlerUserId': 'buyer',
            'supplierProfileId': str(self.profile.pk), 'unitPrice': '2', 'requiredDate': self.due,
        }, user='buyer2')
        self.assertEqual(PurchaseOrder.objects.exclude(pk=existing['id']).get().buyer_user_id, 'buyer2')
        self.assertEqual(PurchaseOrder.objects.get(pk=existing['id']).buyer_user_id, 'buyer')

    def test_auxiliary_order_uses_receipt_override(self):
        document = self.demand(executionMode='direct_purchase', submissionId=str(uuid4()), lines=[{
            'itemName': '辅料', 'unit': '卷', 'quantity': '10', 'unitPrice': '2', 'requestedDueDate': self.due,
        }])
        task = self.task(document['taskIds'][0])
        product = task['products'][0]['id']
        task = self.api('post', f"tasks/{task['id']}/review", {
            'expectedVersion': task['version'], 'sourceSignature': task['sourceSignature'], 'decision': 'approve',
            'assignments': [{'productId': product, 'purchaserUserId': 'buyer'}],
        })['item']
        task = self.receive(task, [], reassignments=[{'productId': product, 'purchaserUserId': 'buyer2'}])['item']
        task = self.receive(task, [product], user='buyer2')['item']
        self.api('post', f"tasks/{task['id']}/flow/direct-purchase", {
            'expectedVersion': task['version'], 'operationId': str(uuid4()), 'supplierProfileId': str(self.profile.pk),
            'approverUserId': 'manager', 'requiredDate': self.due,
            'items': [{'productId': product, 'quantity': '10', 'unitPrice': '2'}],
        }, user='buyer2')
        self.assertEqual(PurchaseOrder.objects.get().buyer_user_id, 'buyer2')

    def test_workbench_group_filter_and_export_use_live_purchaser(self):
        from django.urls import resolve
        from ..bom.models import BomRun, BomRunLine
        task = approved_multi(self)
        product = task['products'][0]['id']
        task = self.receive(task, [], reassignments=[{'productId': product, 'purchaserUserId': 'supervisor'}])['item']
        self.receive(task, [product], user='supervisor')
        run = BomRun.objects.create(ledger=self.ledger, task_product_id=product, run_no=1,
            product_quantity=1, source_signature='grouping', created_by_user_id='buyer')
        BomRunLine.objects.create(ledger=self.ledger, run=run, line_no=1, item_name='待采购材料',
            unit='件', quantity=1, source_type='buy', suggested_action='purchase', created_by_user_id='buyer')
        query = {'ledgerId': str(self.ledger.pk), 'mode': 'workflow', 'workflowTab': 'purchase', 'workflowGrouping': 'owner_product'}
        rows = self.api('post', 'workbench/query', query)['items']
        self.assertEqual([(row['productId'], row['buyerUserId']) for row in rows], [(product, 'supervisor')])
        self.assertEqual(self.api('post', 'workbench/query', {**query, 'filters': {'buyer': 'buyer'}})['items'], [])
        request = self.factory.post('/api/procurement-management/workbench/export', {**query, 'columns': ['name', 'buyer']}, format='json')
        request.auth_user_id = request.auth_actor_user_id = 'manager'
        match = resolve(request.path)
        response = match.func(request, **match.kwargs)
        self.assertEqual(response.status_code, 200)
        self.assertIn('supervisor', b''.join(response.streaming_content).decode('utf-8-sig'))


@override_settings(PRE_PURCHASE_REQUIRE_REGISTRATION=False)
class ReceiptOverrideBomTests(PartsPlanningFixtures, ProcurementTests):
    """Preparation uses the live purchaser for purchase and outsourcing."""
    def payload(self, *args, **kwargs):
        return {**super().payload(*args, **kwargs), 'prePurchase': False}

    def test_bom_purchases_and_outsource_registration_use_new_purchaser(self):
        for outsourced in (False, True):
            with self.subTest(outsourced=outsourced), transaction.atomic():
                self.tree[0]['supplyType'] = '委外' if outsourced else '外购'
                task = self.approved_task()
                product = task['products'][0]['id']
                task = self.api('post', f"tasks/{task['id']}/receive", {
                    'expectedVersion': task['version'], 'sourceSignature': task['sourceSignature'], 'productIds': [],
                    'reassignments': [{'productId': product, 'purchaserUserId': 'buyer2'}],
                }, user='buyer')['item']
                task = self.api('post', f"tasks/{task['id']}/receive", {
                    'expectedVersion': task['version'], 'sourceSignature': task['sourceSignature'], 'productIds': [product],
                }, user='buyer2')['item']
                run = (self.api('post', 'bom-runs', {'taskProductId': product, 'expectedVersion': task['version'],
                    'liveInventory': True, 'planningQuantity': '10', 'planningScope': 'production'}, user='buyer2', status=201)['item']
                    if outsourced else self.preview(task))
                data = self.payload(task, run)
                data['action'] = 'production' if outsourced else 'parts'
                if outsourced:
                    data['preOutsource'] = True
                for row in data['items']:
                    row['action'] = 'outsource' if outsourced else 'purchase'
                if outsourced:
                    self.api('post', f"tasks/{task['id']}/flow/preparation", data, user='buyer2')
                    registration = PrePurchase.objects.get(kind='outsource')
                    self.assertEqual(registration.handler_user_id, 'buyer2')
                    self.assertEqual(registration.purchaser_user_id, 'buyer2')
                    self.assertFalse(PurchaseOrder.objects.exists())
                else:
                    self.save(task, run, data=data)
                    self.assertEqual(PurchaseOrder.objects.get(kind='purchase').buyer_user_id, 'buyer2')
                transaction.set_rollback(True)

    def test_other_product_override_preserves_existing_bom_and_batch_read_signature(self):
        line = self.demand_payload()['lines'][0]
        task = self.task(self.demand(lines=[line, line, line])['taskIds'][0])
        task = self.api('post', f"tasks/{task['id']}/review", {
            'expectedVersion': task['version'], 'sourceSignature': task['sourceSignature'], 'decision': 'approve',
            'assignments': [{'productId': p['id'], 'purchaserUserId': 'buyer'} for p in task['products']],
        })['item']
        task = self.api('post', f"tasks/{task['id']}/receive", {
            'expectedVersion': task['version'], 'sourceSignature': task['sourceSignature'], 'productIds': [task['products'][0]['id']],
        }, user='buyer')['item']
        run = self.preview(task)
        before = task_signature(ProcurementTask.objects.get(pk=task['id']))
        second = task['products'][1]['id']
        task = self.api('post', f"tasks/{task['id']}/receive", {
            'expectedVersion': task['version'], 'sourceSignature': task['sourceSignature'], 'productIds': [],
            'reassignments': [{'productId': second, 'purchaserUserId': 'buyer2'}],
        }, user='buyer')['item']
        self.assertEqual(task['sourceSignature'], before)
        listed = self.api('get', 'tasks')['items']
        self.assertEqual(next(row for row in listed if row['id'] == task['id'])['sourceSignature'], before)
        self.save(task, run)
        self.assertEqual(PurchaseOrder.objects.get().buyer_user_id, 'buyer')


class ReceiptOverrideMigrationTests(ProcurementMixin, TransactionTestCase):
    def test_additive_migration_preserves_existing_assignments_and_approved_hash(self):
        task = self.approved_task()
        before = task['sourceSignature']
        old = [('procurement_management_api', '0079_workshop_aps')]
        new = [('procurement_management_api', '0080_receipt_purchaser_signature')]
        latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
        try:
            MigrationExecutor(connection).migrate(old)
            MigrationExecutor(connection).migrate(new)
            row = TaskAssignment.objects.get(task_id=task['id'])
            self.assertIsNone(row.signature_purchaser_user_id)
            self.assertEqual(row.purchaser_user_id, 'buyer')
            self.assertEqual(task_signature(ProcurementTask.objects.get(pk=task['id'])), before)
        finally:
            MigrationExecutor(connection).migrate(latest)
