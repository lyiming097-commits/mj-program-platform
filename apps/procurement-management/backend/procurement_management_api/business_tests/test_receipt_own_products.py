"""Receipt eligibility follows the current effective user's live assignment."""
from unittest.mock import patch

from django.db import transaction

from .base import ProcurementTests
from .receipt_fixtures import approved_multi
from ..access.models import BusinessRoleRule
from ..audit.models import BusinessAction
from ..tasks.models import TaskAssignment
from ..tasks.queries import task_signature
from ..tasks.models import ProcurementTask


class OwnProductReceiptTests(ProcurementTests):
    def receive(self, task, user='buyer', *, actor=None, status=200, **extra):
        return self.api('post', f"tasks/{task['id']}/receive", {
            'expectedVersion': task['version'], 'sourceSignature': task['sourceSignature'], **extra,
        }, user=user, actor=actor, status=status)

    def unchanged_after(self, task, callback):
        before = list(TaskAssignment.objects.filter(task_id=task['id']).order_by('pk').values())
        audits = list(BusinessAction.objects.values_list('pk', flat=True))
        result = callback()
        self.assertEqual(list(TaskAssignment.objects.filter(task_id=task['id']).order_by('pk').values()), before)
        self.assertEqual(list(BusinessAction.objects.values_list('pk', flat=True)), audits)
        self.assertEqual(self.task(task['id'])['version'], task['version'])
        return result

    def test_every_role_receives_own_and_cannot_receive_other_or_mixed_products(self):
        for user in ('manager', 'supervisor', 'buyer'):
            with self.subTest(user=user), transaction.atomic():
                task = approved_multi(self, (user, user, 'buyer2'))
                first, second, other = [p['id'] for p in task['products']]
                for ids in ([other], [first, other]):
                    denied = self.unchanged_after(task, lambda: self.receive(task, user,
                        productIds=ids, assignments=[{'productId': p, 'purchaserUserId': user} for p in ids], status=403))
                    self.assertEqual(denied['code'], 'RECEIPT_NOT_ASSIGNED')
                # Compatibility: omitted productIds/assignments receives exactly this user's pending products.
                current = self.receive(task, user)['item']
                self.assertEqual(current['receiptSummary']['received'], 2)
                self.assertEqual(current['receiptSummary']['pending'], 1)
                self.assertEqual({a['taskProductId'] for a in current['assignments'] if a['receivedAt']}, {first, second})
                self.unchanged_after(current, lambda: self.receive(current, user, status=400))
                transaction.set_rollback(True)

    def test_own_reassignment_remains_pending_until_new_purchaser_receives(self):
        task = approved_multi(self)
        first, second, _ = [p['id'] for p in task['products']]
        legacy = self.unchanged_after(task, lambda: self.receive(task, productIds=[first], assignments=[
            {'productId': first, 'purchaserUserId': 'supervisor'}], status=409))
        self.assertEqual(legacy['code'], 'RECEIPT_REASSIGNMENT_REQUIRED')
        current = self.receive(task, productIds=[], reassignments=[
            {'productId': first, 'purchaserUserId': 'supervisor'}])['item']
        row = TaskAssignment.objects.get(task_product_id=first)
        self.assertEqual((row.purchaser_user_id, row.signature_purchaser_user_id, row.received_by_user_id),
                         ('supervisor', 'buyer', ''))
        self.assertIsNone(row.received_at)
        self.assertIsNone(current['receivedAt'])
        self.assertEqual(current['status'], 'pending_receive')
        self.assertFalse(BusinessAction.objects.filter(object_id=task['id'], action='receive').exists())
        self.assertEqual(current['sourceSignature'], task['sourceSignature'])
        self.unchanged_after(current, lambda: self.receive(current, productIds=[first], status=403))
        self.unchanged_after(current, lambda: self.receive(current, 'manager', productIds=[], reassignments=[
            {'productId': first, 'purchaserUserId': 'manager'}], status=403))
        current = self.receive(current, 'supervisor', productIds=[first])['item']
        row.refresh_from_db()
        self.assertEqual(row.received_by_user_id, 'supervisor')
        current = self.receive(current, productIds=[second])['item']
        current = self.receive(current, 'buyer2')['item']
        self.assertEqual(current['status'], 'running')

    def test_live_owner_controls_eligibility_instead_of_signature_baseline(self):
        task = approved_multi(self)
        product = task['products'][0]['id']
        # Emulate a compatible historical baseline; it cannot grant receipt rights.
        TaskAssignment.objects.filter(task_product_id=product).update(signature_purchaser_user_id='buyer', purchaser_user_id='supervisor')
        self.assertEqual(task_signature(ProcurementTask.objects.get(pk=task['id'])), task['sourceSignature'])
        self.unchanged_after(task, lambda: self.receive(task, productIds=[product], assignments=[
            {'productId': product, 'purchaserUserId': 'buyer'}], status=403))
        current = self.receive(task, 'supervisor', productIds=[product])['item']
        self.assertEqual(current['receiptSummary']['received'], 1)

    def test_proxy_checks_represented_owner_and_never_inherits_actor_receipt_rights(self):
        task = approved_multi(self)
        product = task['products'][0]['id']
        self.unchanged_after(task, lambda: self.receive(task, 'manager', actor='buyer', productIds=[product], status=403))
        current = self.receive(task, 'buyer', actor='manager', productIds=[product])['item']
        self.assertEqual(current['receivedByUserId'], 'buyer')
        audit = BusinessAction.objects.get(object_id=task['id'], action='receive')
        self.assertEqual((audit.effective_user_id, audit.actor_user_id, audit.is_proxy), ('buyer', 'manager', True))

    def test_revoked_owner_cannot_receive_and_has_no_substitute_bypass(self):
        task = approved_multi(self)
        product = task['products'][0]['id']
        BusinessRoleRule.objects.filter(target_id='buyer').delete()
        self.unchanged_after(task, lambda: self.receive(task, productIds=[product], status=404))
        self.unchanged_after(task, lambda: self.receive(task, 'manager', productIds=[product], status=403))

    def test_service_rejects_mixed_selection_before_employee_or_assignment_changes(self):
        from ..shared.errors import DomainError
        from ..tasks.services import receive_task
        task = approved_multi(self)
        ctx = self.ctx('buyer')
        with patch.object(type(ctx), 'employee', side_effect=AssertionError('must not reach employee validation')):
            with self.assertRaises(DomainError) as denied:
                receive_task(ctx, task['id'], {'expectedVersion': task['version'], 'sourceSignature': task['sourceSignature'],
                    'productIds': [p['id'] for p in task['products']],
                    'assignments': [{'productId': p['id'], 'purchaserUserId': 'buyer'} for p in task['products']]})
        self.assertEqual(denied.exception.code, 'RECEIPT_NOT_ASSIGNED')
