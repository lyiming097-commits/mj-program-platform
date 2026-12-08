from unittest.mock import patch
from django.test import override_settings
from django.utils import timezone
from ..bom.product_archive_client import ProductArchiveSnapshot
from ..demands.models import DemandDocument
from ..development_data.cases import prepare_cases
from ..purchases.models import PurchaseOrder, PurchaseReview
from ..tasks.models import ProcurementTask
from .base import ProcurementTests, organization


@override_settings(DEBUG=True)
class DevelopmentCaseTests(ProcurementTests):
    def setUp(self):
        super().setUp()
        self.data = {'employees': [{'id': user, 'roles': [role]} for user, role in [
            ('manager', 'manager'), ('buyer', 'purchaser'), ('handler', 'handler'), ('sales', 'sales')]],
            'cases': {'ledgerCode': self.ledger.code, 'bomProductCode': self.item.code,
                      'purchaseProductCode': self.item.code, 'quantity': '10', 'dueDate': self.due}}
        bom = ProductArchiveSnapshot({'ok': True, 'items': [{'product': {'id': 1001,
            'kingdeeCode': self.item.code, 'name': self.item.name, 'unit': self.item.unit},
            'bom': {'productId': 1001, 'revision': 'dev-case-test', 'nodeCount': 1, 'treeRows': [{
                'id': 9001, 'materialId': 101, 'materialCode': self.item.code, 'materialName': self.item.name,
                'unit': self.item.unit, 'materialCategory': '成品', 'supplyType': '外购',
                'quantity': '1', 'extendedQuantity': '1', 'children': []}]}}], 'total': 1}, 'fresh')
        material = ProductArchiveSnapshot({'ok': True, 'items': [{'id': 101,
            'updatedAt': timezone.now().isoformat(), 'materialCode': self.item.code, 'materialName': self.item.name,
            'materialSpec': '', 'unit': self.item.unit, 'materialCategory': '原材料', 'supplyType': '外购',
            'deleted': False}], 'nextCursor': None, 'syncUntil': timezone.now().isoformat()}, 'fresh')
        for target, value in [('development_data.cases.get_auth_organization_snapshot', organization()),
            ('bom.product_archive_client.ProductArchiveClient.get_boms', bom),
            ('bom.product_archive_client.ProductArchiveClient.get_materials', material)]:
            mocked = patch('procurement_management_api.' + target, return_value=value)
            mocked.start()
            self.addCleanup(mocked.stop)

    def test_fixed_cases_use_real_approvals_and_rerun_preserves_manual_task(self):
        first = prepare_cases(self.data, apply=True)
        ordered = PurchaseOrder.objects.get(pk=first['cases']['purchase-receipts']['orderId'])
        self.assertEqual(ordered.status, 'ordered')
        review = PurchaseReview.objects.get(order=ordered)
        self.assertEqual(review.status, 'approved')
        self.assertNotEqual(review.approver_user_id, ordered.buyer_user_id)
        manual = ProcurementTask.objects.get(pk=first['cases']['manual']['taskId'])
        self.assertEqual(manual.status, 'pending_review')
        manual.received_note = '人工保留'
        manual.save()
        counts = [DemandDocument.objects.count(), PurchaseOrder.objects.count(), ProcurementTask.objects.count()]
        second = prepare_cases(self.data, apply=True)
        manual.refresh_from_db()
        self.assertEqual(manual.received_note, '人工保留')
        self.assertEqual(second['cases'], first['cases'])
        self.assertEqual(counts, [DemandDocument.objects.count(), PurchaseOrder.objects.count(), ProcurementTask.objects.count()])

    def test_failed_stage_rolls_back_new_cases(self):
        with patch('procurement_management_api.development_data.cases.calculate', side_effect=ValueError('BOM unavailable')):
            with self.assertRaises(ValueError):
                prepare_cases(self.data, apply=True)
        self.assertEqual(DemandDocument.objects.count(), 0)
        self.assertEqual(ProcurementTask.objects.count(), 0)
