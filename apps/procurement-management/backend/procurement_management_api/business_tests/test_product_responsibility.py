"""Task purchases use product assignments, while historical hashes remain stable."""
from uuid import uuid4
from decimal import Decimal

from .base import ProcurementTests
from .test_parts_planning import PartsPlanningFixtures
from ..tasks.models import ProcurementTask, TaskAssignment
from ..tasks.queries import task_signature
from ..purchases.models import PurchaseOrder
from ..audit.models import BusinessAction


class ProductResponsibilityTests(ProcurementTests):
    def test_feature_contract_and_assignment_update_ignore_legacy_owner(self):
        for path in ('bootstrap', 'access/me'):
            result = self.api('get', path)
            access = result['access'] if path == 'bootstrap' else result
            self.assertTrue(access['features']['productAssignmentsOnly'])
            self.assertEqual(access['permissionsVersion'], 3)
        task = self.approved_task()
        result = self.api('post', f"tasks/{task['id']}/assignments", {
            'expectedVersion': task['version'], 'ownerUserId': 'invalid-legacy-user',
            'assignments': [{'productId': p['id'], 'purchaserUserId': 'buyer2'} for p in task['products']],
        })['item']
        self.assertEqual(result['ownerUserId'], '')
        self.assertEqual(result['status'], 'pending_review')
        self.assertEqual({a['purchaserUserId'] for a in result['assignments']}, {'buyer2'})

    def test_finished_purchase_uses_product_assignee_and_preserves_effective_operator_when_proxied(self):
        task = self.task(self.demand()['taskIds'][0])
        task = self.api('post', f"tasks/{task['id']}/review", {
            'expectedVersion': task['version'], 'sourceSignature': task['sourceSignature'], 'decision': 'approve',
            'assignments': [{'productId': p['id'], 'purchaserUserId': 'buyer2'} for p in task['products']],
        })['item']
        task = self.api('post', f"tasks/{task['id']}/receive", {
            'expectedVersion': task['version'], 'sourceSignature': task['sourceSignature'],
        }, user='buyer2', actor='manager')['item']
        self.assertEqual(task['receivedByUserId'], 'buyer2')
        self.api('post', f"tasks/{task['id']}/flow/preparation", {
            'operationId': str(uuid4()), 'expectedVersion': task['version'], 'productId': task['products'][0]['id'],
            'action': 'finished', 'quantity': '10', 'registeredDate': self.due, 'handlerUserId': 'buyer',
            'supplierProfileId': str(self.profile.pk), 'unitPrice': '2', 'requiredDate': self.due,
        }, user='buyer', actor='manager')
        order = PurchaseOrder.objects.get()
        self.assertEqual(order.buyer_user_id, 'buyer2')
        self.assertEqual(order.created_by_user_id, 'buyer')

    def test_missing_product_assignment_rejects_without_falling_back_to_legacy_owner(self):
        task = self.received_task()
        ProcurementTask.objects.filter(pk=task['id']).update(owner_user_id='handler')
        TaskAssignment.objects.filter(task_id=task['id']).delete()
        before = BusinessAction.objects.count()
        response = self.api('post', f"tasks/{task['id']}/flow/preparation", {
            'operationId': str(uuid4()), 'expectedVersion': task['version'], 'productId': task['products'][0]['id'],
            'action': 'finished', 'quantity': '10', 'registeredDate': self.due, 'handlerUserId': 'buyer',
            'supplierProfileId': str(self.profile.pk), 'unitPrice': '2', 'requiredDate': self.due,
        }, user='buyer', status=409)
        self.assertEqual(response['code'], 'PRODUCT_ASSIGNMENT_REQUIRED')
        self.assertFalse(PurchaseOrder.objects.exists())
        self.assertEqual(BusinessAction.objects.count(), before)


class BomProductResponsibilityTests(PartsPlanningFixtures, ProcurementTests):
    def test_bom_purchase_uses_approved_product_purchaser_instead_of_operator(self):
        task = self.task(self.demand()['taskIds'][0])
        task = self.api('post', f"tasks/{task['id']}/review", {
            'expectedVersion': task['version'], 'sourceSignature': task['sourceSignature'], 'decision': 'approve',
            'assignments': [{'productId': p['id'], 'purchaserUserId': 'buyer2'} for p in task['products']],
        })['item']
        task = self.api('post', f"tasks/{task['id']}/receive", {
            'expectedVersion': task['version'], 'sourceSignature': task['sourceSignature'],
        }, user='buyer2')['item']
        self.save(task, self.preview(task))
        order = PurchaseOrder.objects.get()
        self.assertEqual(order.buyer_user_id, 'buyer2')
        self.assertEqual(order.created_by_user_id, 'buyer')

    def test_legacy_bom_hash_and_existing_order_owner_are_preserved(self):
        task = self.received_task()
        row = ProcurementTask.objects.get(pk=task['id'])
        row.owner_user_id = 'retired-legacy-user'
        row.save(update_fields=['owner_user_id'])
        task = self.task(task['id'])
        digest = task_signature(row)
        run = self.preview(task)
        self.save(task, run)
        self.assertEqual(PurchaseOrder.objects.get().buyer_user_id, 'buyer')
        self.assertEqual(task_signature(ProcurementTask.objects.get(pk=row.pk)), digest)
        order = PurchaseOrder.objects.get()
        order.buyer_user_id = 'buyer2'
        order.save(update_fields=['buyer_user_id'])
        from ..tasks.preparation_purchases import save_commercial
        from ..access.queries import context
        request = self.factory.get('/')
        request.auth_user_id = request.auth_actor_user_id = 'manager'
        request.auth_can_use_system_admin = False
        ctx = context(request)
        data = self.payload(task, run)['items']
        from datetime import date
        for item in data:
            item['requiredDate'] = date.fromisoformat(item['requiredDate'])
            item['unitPrice'] = Decimal(item['unitPrice'])
        save_commercial(ctx, row, data, '保留采购单负责人')
        order.refresh_from_db()
        self.assertEqual(order.buyer_user_id, 'buyer2')
