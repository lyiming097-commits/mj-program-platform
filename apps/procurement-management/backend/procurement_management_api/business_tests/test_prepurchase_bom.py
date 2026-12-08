"""Fresh source reconciliation tests; all writes use disposable databases."""
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
from uuid import uuid4

from django.db import connection
from django.test import TransactionTestCase
from django.test.utils import CaptureQueriesContext

from .base import ProcurementMixin
from .test_parts_planning import PartsPlanningFixtures
from . import test_prepurchase as previous
from ..audit.models import BusinessAction
from ..bom.product_archive_client import ProductArchiveSnapshot, ProductArchiveClientError
from ..purchases.models import PurchaseOrder
from ..purchases.prepurchase_models import PrePurchase, PurchaseMakingCommand


class PrePurchaseBomTests(PartsPlanningFixtures, ProcurementMixin, TransactionTestCase):
    making = previous.PrePurchaseTests.making
    confirm = previous.PrePurchaseTests.confirm

    def setUp(self):
        super().setUp()
        self.revision = 'parts-v1'
        self.remote_reads = []
        self.archive = self.patch('procurement_management_api.bom.product_archive_client.ProductArchiveClient.get_boms',
            side_effect=self.read_archive)

    def read_archive(self, **kwargs):
        self.remote_reads.append((kwargs, connection.in_atomic_block))
        return ProductArchiveSnapshot({'items': [{'product': {'id': 1001,
            'kingdeeCode': self.own.code, 'name': self.own.name},
            'bom': {'revision': self.revision, 'treeRows': deepcopy(self.tree)}}]}, 'fresh')

    def register(self):
        task = self.received_task()
        run = self.preview(task)
        data = self.payload(task, run, supplier=False)
        data['items'] = [value for value in data['items'] if next(line for line in run['lines']
            if line['id'] == value['runLineId'])['sourceType'] == 'buy']
        self.save(task, run, data=data)
        return task, list(PrePurchase.objects.filter(task_id=task['id']))

    def input(self, rows, quantity='1'):
        return {'ledgerId': str(self.ledger.pk), 'operationId': str(uuid4()),
            'supplierProfileId': str(self.profile.pk), 'buyerUserId': 'buyer',
            'items': [{'prePurchaseId': str(row.pk), 'expectedVersion': row.row_version,
                'quantity': quantity, 'unitPrice': '3.5', 'requiredDate': self.due} for row in rows]}

    def test_startup_and_access_declare_reconciliation_without_permission_version_change(self):
        access = self.api('get', 'access/me', user='buyer')
        startup = self.api('get', 'bootstrap', user='buyer')['access']
        for data in [access, startup]:
            self.assertTrue(data['features']['prePurchaseBomReconciliation'])
            self.assertEqual(data['permissionsVersion'], 3)

    def preview_making(self, data, status=200):
        return self.api('post', 'purchases/making/preview', data, user='buyer', status=status)

    def test_four_unchanged_positions_survive_other_node_and_revision_changes(self):
        leaf = deepcopy(self.tree[0])
        self.tree = [{**leaf, 'id': 9001 + index} for index in range(4)]
        _, rows = self.register()
        original = [(row.source_signature, row.disposition_id, row.task_quantity, row.required_date,
            row.purchaser_user_id) for row in rows]
        data = self.input(rows)
        first = self.preview_making(data)['item']
        self.revision = 'parts-v2'
        self.tree.append({**leaf, 'id': 9999, 'supplyType': '外购'})
        second = self.preview_making(data)['item']
        self.assertEqual(first['signature'], second['signature'])
        self.assertEqual([check['status'] for check in second['sourceChecks']], ['verified'] * 4)
        result = self.confirm({**data, 'previewSignature': second['signature']})
        self.assertEqual(result['item']['kind'], 'purchase')
        for row, before in zip(rows, original):
            row.refresh_from_db()
            self.assertEqual((row.source_signature, row.disposition_id, row.task_quantity,
                row.required_date, row.purchaser_user_id), before)
            self.assertEqual(row.bom_verification['currentRevision'], 'parts-v2')
        self.assertEqual(PurchaseOrder.objects.count(), 1)
        self.assertTrue(all(kwargs['fresh_only'] and not locked for kwargs, locked in self.remote_reads))
        # Four source positions of one product use one archive request, not four.
        self.assertEqual(len(self.remote_reads), 5)  # calculation, registration validation, two previews, commit

    def test_real_changes_have_row_differences_and_write_nothing(self):
        _, rows = self.register()
        data, tree = self.input(rows), deepcopy(self.tree)
        for field, value in [('materialId', 102), ('materialCode', 'NEW'), ('materialSpec', 'NEW'),
                ('unit', '台'), ('supplyType', '委外'), ('quantity', '2'), ('extendedQuantity', '2'),
                ('nodeType', 'NEW'), ('id', 9999), ('deleted', True)]:
            with self.subTest(field=field):
                self.tree = deepcopy(tree)
                self.tree[0][field] = value
                before = BusinessAction.objects.count()
                response = self.preview_making(data, 409)
                self.assertEqual(response['code'], 'BOM_SOURCE_CHANGED')
                check = response['detail']['items'][0]
                self.assertEqual(check['prePurchaseId'], str(rows[0].pk))
                self.assertTrue(check['differences'])
                self.assertFalse(PurchaseOrder.objects.exists())
                self.assertEqual(BusinessAction.objects.count(), before)
                self.assertFalse(PurchaseMakingCommand.objects.exists())

    def test_parent_basis_changes_require_review(self):
        leaf = deepcopy(self.tree[0])
        self.tree = [{**leaf, 'id': 8000, 'supplyType': '自制', 'children': [leaf]}]
        _, rows = self.register()
        self.tree[0]['supplyType'] = '外购'
        check = self.preview_making(self.input(rows), 409)['detail']['items'][0]
        self.assertTrue(any(value['path'] == '1' and value['field'] == 'supplyType' for value in check['differences']))

    def test_repeated_node_identity_is_not_matched_by_code(self):
        _, rows = self.register()
        self.tree.append(deepcopy(self.tree[0]))
        self.assertEqual(self.preview_making(self.input(rows), 409)['code'], 'BOM_SOURCE_CHANGED')

    def test_partial_made_history_is_immutable_and_offline_replay_succeeds(self):
        _, rows = self.register()
        first = self.confirm(self.making(rows, ['3']))
        order = PurchaseOrder.objects.get()
        allocation = order.allocations.get()
        before = (order.row_version, allocation.disposition_id, allocation.quantity)
        rows[0].refresh_from_db()
        self.revision = 'parts-v2'
        second_data = self.making(rows, ['2'])
        second = self.confirm(second_data)
        self.archive.side_effect = ProductArchiveClientError('隔离离线')
        self.assertEqual(self.confirm(second_data), second)
        self.assertNotEqual(first['item']['purchaseOrderId'], second['item']['purchaseOrderId'])
        order.refresh_from_db()
        allocation.refresh_from_db()
        self.assertEqual((order.row_version, allocation.disposition_id, allocation.quantity), before)
        rows[0].refresh_from_db()
        self.assertEqual(rows[0].ordered_task_quantity, Decimal(5))

    def test_source_changes_after_preview_reject_the_whole_commit(self):
        _, rows = self.register()
        data = self.making(rows, ['2'])
        self.tree[0]['extendedQuantity'] = '2'
        self.assertEqual(self.confirm(data, status=409)['code'], 'BOM_SOURCE_CHANGED')
        rows[0].refresh_from_db()
        self.assertEqual(rows[0].ordered_task_quantity, 0)
        self.assertNotEqual(rows[0].bom_verification.get('status'), 'verified')
        self.assertFalse(PurchaseOrder.objects.exists())

    def test_source_unavailable_or_stale_is_never_accepted(self):
        _, rows = self.register()
        data = self.input(rows)
        self.archive.side_effect = ProductArchiveClientError('隔离离线')
        self.assertEqual(self.preview_making(data, 503)['code'], 'PRODUCT_ARCHIVE_UNAVAILABLE')
        self.archive.side_effect = None
        self.archive.return_value = ProductArchiveSnapshot({}, 'stale')
        self.assertEqual(self.preview_making(data, 409)['code'], 'STALE_PRODUCT_ARCHIVE_CACHE')
        self.assertFalse(PurchaseOrder.objects.exists())

    def test_calculation_persists_checks_but_list_detail_and_preview_are_read_only(self):
        task, rows = self.register()
        original = rows[0].source_signature
        self.revision = 'parts-v2'
        self.preview(self.task(task['id']))
        rows[0].refresh_from_db()
        self.assertEqual(rows[0].source_signature, original)
        self.assertEqual(rows[0].bom_verification['status'], 'verified')
        before, reads = BusinessAction.objects.count(), len(self.remote_reads)
        with CaptureQueriesContext(connection) as queries:
            listing = self.api('get', 'purchases/pre-purchases', user='buyer')
        self.assertLess(len(queries), 18)
        self.assertEqual(listing['items'][0]['sourceCheck']['status'], 'verified')
        self.api('get', f'purchases/pre-purchases/{rows[0].pk}', user='buyer')
        self.assertEqual(len(self.remote_reads), reads)
        self.preview_making(self.input(rows))
        self.assertEqual(BusinessAction.objects.count(), before)

    def test_real_change_calculation_marks_review_but_cancel_still_works(self):
        task, rows = self.register()
        self.tree[0]['extendedQuantity'] = '2'
        self.preview(self.task(task['id']))
        listing = self.api('get', 'purchases/pre-purchases', user='buyer')['items'][0]
        self.assertEqual(listing['sourceCheck']['status'], 'review')
        self.api('post', f'purchases/pre-purchases/{rows[0].pk}', {'operationId': str(uuid4()),
            'expectedVersion': rows[0].row_version, 'taskQuantity': '0', 'extraQuantity': '0',
            'cancel': True, 'note': '来源变化后取消'}, user='buyer')
        rows[0].refresh_from_db()
        self.assertEqual(rows[0].status, 'cancelled')

    def test_unauthorized_request_does_not_read_remote_source(self):
        _, rows = self.register()
        before = len(self.remote_reads)
        self.api('post', 'purchases/making/preview', self.input(rows), user='outsider', status=403)
        self.assertEqual(before, len(self.remote_reads))

    def test_original_four_screw_balances_with_legacy_metadata(self):
        """Real demand fields from the two audited snapshots, in an isolated API."""
        from django.utils import timezone
        from ..supplier_relations.supply_models import SupplierSupply
        from ..catalogs.models import Item
        self.remote.items = lambda: Item.objects.filter(enabled=True).order_by('pk')
        sources = json.loads((Path(__file__).parent / 'fixtures/prepurchase_bom_screws.json').read_text())
        self.tree, self.revision = deepcopy(sources[0]['treeRows']), sources[0]['revision']
        def materials(rows):
            for row in rows:
                yield {**row, 'id': row['materialId'], 'updatedAt': timezone.now().isoformat(),
                    'materialCategory': '原材料', 'deleted': False}
                yield from materials(row.get('children', []))
        self.patch('procurement_management_api.bom.product_archive_client.ProductArchiveClient.get_materials',
            side_effect=lambda params: ProductArchiveSnapshot({'ok': True, 'items': list(materials(self.tree)),
                'nextCursor': None, 'syncUntil': timezone.now().isoformat()}, 'fresh'))
        task = self.received_task()
        from ..tasks.models import TaskProduct
        TaskProduct.objects.filter(pk=task['products'][0]['id']).update(quantity=40)
        task = self.task(task['id'])
        run = self.preview(task)
        data = self.payload(task, run, supplier=False)
        data['quantity'] = '40'
        data['items'] = [value for value in data['items'] if next(line for line in run['lines']
            if line['id'] == value['runLineId'])['sourceNodeId'] in {'7561', '7562', '7563', '7564'}]
        self.save(task, run, data=data)
        rows = list(PrePurchase.objects.order_by('source_path'))
        self.assertEqual([row.task_quantity for row in rows], [1280, 160, 240, 720])
        for row in rows:
            SupplierSupply.objects.create(supplier=self.profile.supplier, item=row.item,
                kind='purchase', source='manual', created_by_user_id='test')
        # Existing balances have no verification metadata at upgrade time.
        PrePurchase.objects.update(bom_verification={})
        originals = [(row.source_signature, row.disposition_id, row.task_quantity) for row in rows]
        self.tree, self.revision = deepcopy(sources[1]['treeRows']), sources[1]['revision']
        request = self.input(rows)
        preview = self.preview_making(request)['item']
        self.assertEqual([check['status'] for check in preview['sourceChecks']], ['verified'] * 4)
        self.confirm({**request, 'previewSignature': preview['signature']})
        for row, before in zip(rows, originals):
            row.refresh_from_db()
            self.assertEqual((row.source_signature, row.disposition_id, row.task_quantity), before)

    def test_mixed_changed_rows_and_local_version_race_roll_back(self):
        leaf = deepcopy(self.tree[0])
        self.tree.append({**leaf, 'id': 9002})
        _, rows = self.register()
        data = self.making(rows, ['2', '2'])
        self.tree[1]['quantity'] = '2'
        self.assertEqual(self.confirm(data, status=409)['code'], 'BOM_SOURCE_CHANGED')
        self.assertFalse(PurchaseOrder.objects.exists())
        self.assertFalse(PrePurchase.objects.filter(ordered_task_quantity__gt=0).exists())
        self.tree[1]['quantity'] = '1'
        original = self.archive.side_effect
        def race(**kwargs):
            response = original(**kwargs)
            PrePurchase.objects.filter(pk=rows[0].pk).update(row_version=rows[0].row_version + 1)
            return response
        self.archive.side_effect = race
        self.assertEqual(self.confirm(data, status=409)['code'], 'VERSION_CONFLICT')
        self.assertFalse(PurchaseOrder.objects.exists())

    def test_permission_revoked_during_remote_read_cannot_commit(self):
        from ..access.models import BusinessRoleRule
        _, rows = self.register()
        data = self.making(rows, ['2'])
        original = self.archive.side_effect
        def revoke(**kwargs):
            response = original(**kwargs)
            BusinessRoleRule.objects.filter(target_id='buyer').delete()
            return response
        self.archive.side_effect = revoke
        self.assertEqual(self.confirm(data, status=403)['code'], 'ROLE_REQUIRED')
        self.assertFalse(PurchaseOrder.objects.exists())
