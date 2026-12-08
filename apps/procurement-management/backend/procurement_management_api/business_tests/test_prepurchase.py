from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4
from django.db import connection, connections, close_old_connections, IntegrityError, transaction
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from .base import ProcurementMixin
from .test_parts_planning import PartsPlanningFixtures
from ..purchases.models import PurchaseOrder, PurchaseOrderLine, PurchaseAllocation
from ..purchases.prepurchase_models import PrePurchase, PurchaseMakingCommand
from ..purchases.prepurchase_services import make
from ..purchases.prepurchase_serializers import MakingInput
from ..purchases.source_quantities import assigned
from ..warehouse.models import WarehouseFeedback
from ..shared.errors import DomainError
from ..supplier_relations.supply_models import SupplierSupply


class PrePurchaseTests(PartsPlanningFixtures, ProcurementMixin, TransactionTestCase):
    def test_preparation_projection_matches_full_progress_and_limits_product(self):
        task, row, _ = self.register()
        path = f"tasks/{task['id']}/execution-detail"
        query = {"projection": "preparation", "productId": str(row.task_product_id), "splitKey": "",
                 "ledgerId": str(row.ledger_id)}
        scoped = self.api("get", path, query, user="buyer")["item"]
        full = self.api("get", path, user="buyer")["item"]
        self.assertEqual(scoped["projection"], "preparation")
        self.assertEqual(scoped["taskFlow"]["nodes"], full["taskFlow"]["nodes"])
        self.assertEqual(scoped["taskFlow"]["taskVersion"], full["taskFlow"]["taskVersion"])
        self.assertEqual(scoped["taskFlow"]["preparations"], full["taskFlow"]["preparations"])
        self.assertEqual([p["id"] for p in scoped["taskFlow"]["products"]], [str(row.task_product_id)])
        self.assertNotIn("settlementFacts", scoped)
        self.api("get", path, {**query, "productId": str(uuid4())}, user="buyer", status=404)
        self.api("get", path, {**query, "ledgerId": str(uuid4())}, user="buyer", status=404)
        self.api("get", path, {k: v for k, v in query.items() if k != "splitKey"}, user="buyer", status=400)
        run_path = f"bom-runs/{row.disposition.bom_run_line.run_id}"
        compact = self.api("get", run_path, {"projection": "workbench"}, user="buyer")["item"]
        original = self.api("get", run_path, user="buyer")["item"]
        self.assertEqual(compact["sourceSignature"], original["sourceSignature"])
        self.assertEqual(compact["prePurchases"], original["prePurchases"])
        self.assertIn("bomSourceSnapshot", original)
        self.assertNotIn("bomSourceSnapshot", compact)
        self.assertTrue(all("sourceSnapshot" not in line for line in compact["lines"]))

    def test_making_requires_enabled_supplier_material_relation(self):
        _, row, _ = self.register()
        SupplierSupply.objects.filter(supplier=self.profile.supplier, item=self.item, kind='purchase').update(enabled=False)
        data = {'ledgerId': str(self.ledger.pk), 'operationId': str(uuid4()), 'supplierProfileId': str(self.profile.pk),
            'buyerUserId': 'buyer', 'items': [{'prePurchaseId': str(row.pk), 'expectedVersion': row.row_version,
                'quantity': '1', 'unitPrice': '1', 'requiredDate': self.due}]}
        result = self.api('post', 'purchases/making/preview', data, user='buyer', status=409)
        self.assertEqual(result['code'], 'SUPPLIER_ITEM_UNAVAILABLE')
        self.assertEqual(result['detail']['items'][0]['itemCode'], self.item.code)
        self.assertFalse(PurchaseOrder.objects.exists())

    def test_making_rejects_relation_with_stale_source_unit(self):
        _, row, _ = self.register()
        SupplierSupply.objects.filter(supplier=self.profile.supplier, item=self.item, kind='purchase').update(source_unit='箱')
        data = {'ledgerId': str(self.ledger.pk), 'operationId': str(uuid4()), 'supplierProfileId': str(self.profile.pk),
            'buyerUserId': 'buyer', 'items': [{'prePurchaseId': str(row.pk), 'expectedVersion': row.row_version,
                'quantity': '1', 'unitPrice': '1', 'requiredDate': self.due}]}
        result = self.api('post', 'purchases/making/preview', data, user='buyer', status=409)
        self.assertEqual(result['code'], 'SUPPLIER_ITEM_UNAVAILABLE')
        self.assertEqual(result['detail']['items'][0]['unit'], self.item.unit)
        self.assertFalse(PurchaseOrder.objects.exists())

    def test_supplier_relation_change_between_preview_and_confirm_is_rejected(self):
        _, row, _ = self.register()
        payload = self.making([row])
        SupplierSupply.objects.filter(supplier=self.profile.supplier, item=self.item, kind='purchase').update(enabled=False)
        result = self.confirm(payload, status=409)
        self.assertEqual(result['code'], 'SUPPLIER_ITEM_UNAVAILABLE')
        self.assertFalse(PurchaseOrder.objects.exists())

    @override_settings(PRE_PURCHASE_REQUIRE_REGISTRATION=False)
    def test_backend_first_stage_preserves_old_client_and_accepts_new_registration(self):
        task = self.received_task()
        run = self.preview(task)
        data = self.payload(task, run)
        data['prePurchase'] = False
        self.save(task, run, data=data)
        self.assertEqual(PurchaseOrder.objects.count(), 1)
        self.assertFalse(PrePurchase.objects.exists())
        self.register()
        self.assertEqual(PurchaseOrder.objects.count(), 1)
        self.assertEqual(PrePurchase.objects.count(), 1)

    def test_unrelated_added_node_without_revision_change_allows_unchanged_source(self):
        task, row, _ = self.register()
        self.tree.append({**self.tree[0], 'id': 9002})
        self.preview(self.task(task['id']))
        data = {'ledgerId': str(self.ledger.pk), 'operationId': str(uuid4()), 'supplierProfileId': str(self.profile.pk),
            'buyerUserId': 'buyer', 'items': [{'prePurchaseId': str(row.pk), 'expectedVersion': row.row_version,
                'quantity': '1', 'unitPrice': '1', 'requiredDate': self.due}]}
        result = self.api('post', 'purchases/making/preview', data, user='buyer')
        self.assertEqual(result['item']['sourceChecks'][0]['status'], 'verified')
        self.assertFalse(PurchaseOrder.objects.exists())

    def register(self, *, extra='0'):
        task = self.received_task()
        run = self.preview(task)
        data = self.payload(task, run, extra=extra, supplier=False)
        data['prePurchase'] = True
        for row in data['items']:
            row['requiredDate'] = self.due
        result = self.save(task, run, data=data)
        return task, PrePurchase.objects.get(task_id=task['id']), result

    def making(self, rows, quantities=None):
        quantities = quantities or [str(row.task_quantity+row.extra_quantity) for row in rows]
        data = {'ledgerId': str(self.ledger.pk), 'operationId': str(uuid4()), 'supplierProfileId': str(self.profile.pk),
            'buyerUserId': 'buyer', 'approverUserId': 'manager', 'items': [
                {'prePurchaseId': str(row.pk), 'expectedVersion': row.row_version, 'quantity': qty,
                    'unitPrice': '3.5', 'requiredDate': self.due} for row, qty in zip(rows, quantities)]}
        preview = self.api('post', 'purchases/making/preview', data, user='buyer')['item']
        return {**data, 'previewSignature': preview['signature']}

    def confirm(self, data, *, status=200):
        return self.api('post', 'purchases/making/confirm', data, user='buyer', status=status)

    def test_register_has_no_commercial_documents_or_kit_and_replays(self):
        task, row, result = self.register(extra='2')
        self.assertEqual((row.task_quantity, row.extra_quantity), (Decimal(10), Decimal(2)))
        self.assertFalse(PurchaseOrder.objects.exists())
        self.assertIsNotNone(row.registration_id)
        self.assertEqual(result['item']['executionRefs'][0]['type'], 'pre-purchase')
        from ..tasks.flow_preparation import preparation_summary
        self.assertEqual(preparation_summary(row.task_product)['kitRatio'], 0)
        self.assertFalse(PurchaseMakingCommand.objects.exists())
        response = self.api('get', 'purchases/pre-purchases?page=1&pageSize=20', user='buyer')
        self.assertEqual(response['total'], 1)
        self.assertEqual(Decimal(response['items'][0]['remainingQuantity']), Decimal(12))

    def test_old_client_and_direct_bom_purchase_cannot_bypass(self):
        task = self.received_task()
        run = self.preview(task)
        data = self.payload(task, run)
        data['prePurchase'] = False
        result = self.save(task, run, data=data, status=409)
        self.assertEqual(result['code'], 'PRE_PURCHASE_REQUIRED')
        self.assertFalse(PurchaseOrder.objects.exists())
        self.assertFalse(PrePurchase.objects.exists())

    def test_partial_orders_contract_identity_and_cancel_releases_exact_source(self):
        _, row, _ = self.register(extra='2')
        payload = self.making([row], ['7'])
        first = self.confirm(payload)
        self.assertEqual(first, self.confirm(payload))
        order = PurchaseOrder.objects.get()
        self.assertTrue(order.number.startswith('CGDD-'))
        self.assertFalse(order.contract_versions.exists())
        row.refresh_from_db()
        self.assertEqual((row.ordered_task_quantity, row.ordered_extra_quantity), (Decimal(7), Decimal(0)))
        self.confirm(self.making([row], ['5']))
        row.refresh_from_db()
        self.assertEqual((row.ordered_task_quantity, row.ordered_extra_quantity), (Decimal(10), Decimal(2)))
        version = self.api('post', f'purchases/{order.pk}/generate-contract', {'expectedVersion': order.row_version}, user='buyer')['item']
        order.refresh_from_db()
        self.assertTrue(order.contract_number.startswith('CGHT-'))
        number = order.contract_number
        self.api('post', f'purchases/{order.pk}/generate-contract', {'expectedVersion': order.row_version}, user='buyer')
        order.refresh_from_db()
        self.assertEqual(order.contract_number, number)
        self.assertEqual(order.contract_versions.count(), 1)
        cancel = {'expectedVersion': order.row_version, 'operationId': str(uuid4()), 'note': '撤销未执行制单'}
        self.api('post', f'purchases/{order.pk}/cancel-made', cancel, user='buyer')
        self.api('post', f'purchases/{order.pk}/cancel-made', cancel, user='buyer')
        row.refresh_from_db()
        self.assertEqual((row.ordered_task_quantity, row.ordered_extra_quantity), (Decimal(3), Decimal(2)))

    def test_multiple_orders_merge_sources_and_receipts_A10_B2(self):
        _, a, _ = self.register()
        _, b, _ = self.register()
        # B represents twice the source demand; use a separate source BOM quantity.
        b.task_product.quantity = 20
        b.task_product.save()
        run = b.disposition.bom_run_line.run
        run.product_quantity = 20
        run.save()
        b.disposition.bom_run_line.quantity = 20
        b.disposition.bom_run_line.save()
        b.bom_verification = {'registeredEffectiveDemand': '20'}
        b.task_quantity = 20
        b.disposition.quantity = 20
        b.disposition.save()
        b.required_date = timezone.localdate()+timezone.timedelta(days=10)
        b.save()
        result = self.confirm(self.making([a, b]))
        order = PurchaseOrder.objects.get()
        self.assertEqual(order.lines.count(), 1)
        line = order.lines.get()
        self.assertIsNone(line.disposition_id)
        self.assertEqual(line.quantity, Decimal(30))
        WarehouseFeedback.objects.create(ledger=self.ledger, order_line=line, kind='purchase_receipt', source_revision=1,
            received_quantity=12, inspected_quantity=12, qualified_quantity=12, abnormal_quantity=0,
            as_of=timezone.now(), created_by_user_id='test')
        allocation = assigned(line)
        self.assertEqual({str(row.pre_purchase_id): allocation[row.pk] for row in line.allocations.all()}, {str(a.pk): Decimal(10), str(b.pk): Decimal(2)})
        from ..bom.supply_facts import purchase_supply
        self.assertEqual(purchase_supply(a.disposition, a.task_product_id)[0]['received'], Decimal(10))
        self.assertEqual(purchase_supply(b.disposition, b.task_product_id)[0]['received'], Decimal(2))
        from ..tasks.flow_preparation import preparation_summary
        self.assertLessEqual(preparation_summary(b.task_product)['kitRatio'], Decimal('.2'))

    def test_conflict_failure_and_cross_ledger_write_nothing(self):
        _, row, _ = self.register()
        data = self.making([row], ['6'])
        with patch('procurement_management_api.purchases.prepurchase_services.log', side_effect=RuntimeError('injected')):
            parser = MakingInput(data=data)
            parser.is_valid(raise_exception=True)
            with self.assertRaises(RuntimeError):
                make(self.ctx('buyer'), parser.validated_data)
        self.assertFalse(PurchaseOrder.objects.exists())
        row.refresh_from_db()
        self.assertEqual(row.ordered_task_quantity, 0)
        row.row_version += 1
        row.save()
        self.assertEqual(self.confirm(data, status=409)['code'], 'VERSION_CONFLICT')
        cross = {**data, 'ledgerId': str(self.other.pk)}
        self.api('post', 'purchases/making/preview', cross, user='buyer', status=400)
        self.api('post', 'purchases/making/preview', data, user='outsider', status=403)

    def test_concurrent_balance_consumption_only_one_succeeds(self):
        if connection.vendor != 'postgresql':
            self.skipTest('PostgreSQL required')
        _, row, _ = self.register()
        payloads = [self.making([row], ['7']), self.making([row], ['7'])]
        barrier = Barrier(2)
        def work(payload):
            close_old_connections()
            try:
                parser = MakingInput(data=payload)
                parser.is_valid(raise_exception=True)
                barrier.wait(timeout=10)
                make(self.ctx('buyer'), parser.validated_data)
                return 'ok'
            except DomainError as exc:
                return exc.code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(work, payloads))
        self.assertCountEqual(outcomes, ['ok', 'VERSION_CONFLICT'])
        self.assertEqual(PurchaseOrder.objects.count(), 1)

    def test_grouping_keeps_different_prices_dates_and_repeated_bom_paths(self):
        self.tree.append({**self.tree[0], 'id': 9002})
        task = self.received_task()
        run = self.preview(task)
        self.save(task, run)
        rows = list(PrePurchase.objects.order_by('source_path'))
        self.assertEqual(len(rows), 2)
        self.assertNotEqual(rows[0].source_key, rows[1].source_key)
        data = self.making(rows, ['4', '5'])
        self.confirm(data)
        order = PurchaseOrder.objects.get()
        self.assertEqual(order.lines.count(), 1)
        self.assertEqual(order.allocations.count(), 2)
        for row in rows:
            row.refresh_from_db()
        data = self.making(rows, ['3', '3'])
        data['items'][1]['unitPrice'] = '4.5'
        data['previewSignature'] = self.api('post', 'purchases/making/preview', data, user='buyer')['item']['signature']
        self.confirm(data)
        self.assertEqual(PurchaseOrder.objects.order_by('-created_at').first().lines.count(), 2)
        for row in rows:
            row.refresh_from_db()
        data = self.making(rows, ['1', '1'])
        data['items'][1]['requiredDate'] = (timezone.localdate()+timezone.timedelta(days=20)).isoformat()
        data['previewSignature'] = self.api('post', 'purchases/making/preview', data, user='buyer')['item']['signature']
        self.confirm(data)
        self.assertEqual(PurchaseOrder.objects.order_by('-created_at').first().lines.count(), 2)
        self.assertEqual(sum(order.lines.values_list('quantity', flat=True)), Decimal(9))

    def test_extra_stock_follows_all_task_demand_and_receipt_correction_reassigns(self):
        _, a, _ = self.register(extra='5')
        _, b, _ = self.register(extra='3')
        self.confirm(self.making([a, b]))
        line = PurchaseOrderLine.objects.get()
        def received(revision, qty):
            line.warehouse_feedbacks.filter(is_current=True).update(is_current=False)
            WarehouseFeedback.objects.create(ledger=self.ledger, order_line=line, source_revision=revision,
                received_quantity=qty, inspected_quantity=qty, qualified_quantity=qty, as_of=timezone.now(), created_by_user_id='test')
        received(1, 22)
        values = assigned(line)
        task = sum(values[row.pk] for row in line.allocations.all() if row.allocation_kind == 'task')
        extra = sum(values[row.pk] for row in line.allocations.all() if row.allocation_kind == 'extra_stock')
        self.assertEqual((task, extra), (Decimal(20), Decimal(2)))
        received(2, 7)
        values = assigned(line)
        self.assertEqual(sum(values.values()), Decimal(7))
        self.assertEqual(sum(values[row.pk] for row in line.allocations.all() if row.allocation_kind == 'extra_stock'), 0)
        from ..bom.supply_facts import purchase_supply
        self.assertEqual(purchase_supply(a.disposition, a.task_product_id)[0]['received'], Decimal(7))
        self.assertEqual(purchase_supply(b.disposition, b.task_product_id)[0]['received'], Decimal(0))

    def test_adjustment_keeps_made_quantity_and_cancel_does_not_erase_references(self):
        _, row, _ = self.register(extra='2')
        self.confirm(self.making([row], ['7']))
        row.refresh_from_db()
        data = {'operationId': str(uuid4()), 'expectedVersion': row.row_version, 'taskQuantity': '8', 'extraQuantity': '1', 'note': '需求调减'}
        first = self.api('post', f'purchases/pre-purchases/{row.pk}', data, user='buyer')
        self.assertEqual(first, self.api('post', f'purchases/pre-purchases/{row.pk}', data, user='buyer'))
        row.refresh_from_db()
        self.assertEqual(row.task_quantity, Decimal(8))
        bad = {**data, 'operationId': str(uuid4()), 'expectedVersion': row.row_version, 'taskQuantity': '6'}
        self.api('post', f'purchases/pre-purchases/{row.pk}', bad, user='buyer', status=400)
        cancel = {**data, 'operationId': str(uuid4()), 'expectedVersion': row.row_version, 'cancel': True}
        self.api('post', f'purchases/pre-purchases/{row.pk}', cancel, user='buyer')
        row.refresh_from_db()
        self.assertEqual((row.task_quantity, row.extra_quantity, row.ordered_task_quantity), (Decimal(7), Decimal(0), Decimal(7)))
        order = PurchaseOrder.objects.get()
        WarehouseFeedback.objects.create(ledger=self.ledger, order_line=order.lines.get(), source_revision=1,
            received_quantity=1, inspected_quantity=1, qualified_quantity=1, as_of=timezone.now(), created_by_user_id='test')
        self.assertEqual(self.api('post', f'purchases/{order.pk}/cancel-made', {'operationId': str(uuid4()), 'expectedVersion': order.row_version, 'note': '不可撤销'}, user='buyer', status=409)['code'], 'EXECUTION_LOCKED')
        self.assertEqual(order.allocations.count(), 1)

    def test_bom_or_item_changes_block_making_but_allow_cancel_unmade_balance(self):
        _, row, _ = self.register()
        self.item.enabled = False
        self.item.save()
        data = {'ledgerId': str(self.ledger.pk), 'operationId': str(uuid4()), 'supplierProfileId': str(self.profile.pk),
            'buyerUserId': 'buyer', 'items': [{'prePurchaseId': str(row.pk), 'expectedVersion': row.row_version, 'quantity': '1', 'unitPrice': '1', 'requiredDate': self.due}]}
        self.assertEqual(self.api('post', 'purchases/making/preview', data, user='buyer', status=409)['code'], 'MATERIAL_SOURCE_CHANGED')
        self.api('post', f'purchases/pre-purchases/{row.pk}', {'operationId': str(uuid4()), 'expectedVersion': row.row_version, 'taskQuantity': '0', 'extraQuantity': '0', 'cancel': True, 'note': '物料已停用'}, user='buyer')
        self.assertEqual(PrePurchase.objects.get().status, 'cancelled')

    def test_database_rejects_source_balance_line_cap_and_raw_cancel_bypass(self):
        if connection.vendor != 'postgresql':
            self.skipTest('PostgreSQL required')
        _, row, _ = self.register()
        self.confirm(self.making([row], ['7']))
        order = PurchaseOrder.objects.get()
        line = order.lines.get()
        changes = [lambda: PrePurchase.objects.filter(pk=row.pk).update(ordered_task_quantity=8),
            lambda: PurchaseOrderLine.objects.filter(pk=line.pk).update(quantity=6),
            lambda: PurchaseOrderLine.objects.filter(pk=line.pk).update(model='invalid identity'),
            lambda: PurchaseAllocation.objects.filter(order=order).update(source_required_date=timezone.localdate()),
            lambda: PurchaseOrder.objects.filter(pk=order.pk).update(status='cancelled'),
            lambda: PurchaseAllocation.objects.filter(order=order).update(quantity=8)]
        for change in changes:
            with self.subTest(change=change):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    change()
        row.refresh_from_db()
        self.assertEqual(row.ordered_task_quantity, Decimal(7))

    def test_database_rechecks_both_orders_when_a_complete_line_is_moved(self):
        if connection.vendor != 'postgresql':
            self.skipTest('PostgreSQL required')
        _, source, _ = self.register()
        self.confirm(self.making([source], ['4']))
        first = PurchaseOrder.objects.get()
        source.refresh_from_db()
        self.confirm(self.making([source], ['6']))
        second = PurchaseOrder.objects.exclude(pk=first.pk).get()
        with self.assertRaises(IntegrityError), transaction.atomic():
            PurchaseOrderLine.objects.filter(order=first).update(order=second)
            PurchaseAllocation.objects.filter(order=first).update(order=second)
        self.assertEqual(first.lines.count(), 1)
        self.assertEqual(second.lines.count(), 1)

    def test_contract_revision_keeps_one_number_and_approval_locks_cancellation(self):
        _, row, _ = self.register()
        self.confirm(self.making([row]))
        order = PurchaseOrder.objects.get()
        doc = self.api('post', f'purchases/{order.pk}/generate-contract', {'expectedVersion': order.row_version}, user='buyer')['item']
        number = doc['contractNumber']
        payload = {'expectedVersion': doc['version'], 'approverUserId': 'manager',
                   'header': {'settlementTerms': '合同修订：分期付款'}}
        doc = self.api('put', f'purchases/{order.pk}/contract-draft', payload, user='buyer')['item']
        doc = self.api('post', f'purchases/{order.pk}/generate-contract', {'expectedVersion': doc['version']}, user='buyer')['item']
        self.assertEqual(doc['contractNumber'], number)
        self.assertEqual(len(doc['contracts']), 2)
        for action in ('submit', 'review', 'order'):
            payload = {'expectedVersion': doc['version'], 'contractId': doc['generatedContractId']}
            if action == 'review':
                payload['decision'] = 'approve'
            doc = self.api('post', f'purchases/{order.pk}/{action}', payload, user='manager' if action == 'review' else 'buyer')['item']
        self.assertEqual(doc['status'], 'ordered')
        self.api('post', f'purchases/{order.pk}/cancel-made', {'operationId': str(uuid4()), 'expectedVersion': doc['version'], 'note': '已下单不可撤'}, user='buyer', status=409)

    def test_list_details_export_and_task_projection_use_local_sources(self):
        task, row, _ = self.register()
        from django.test.utils import CaptureQueriesContext
        self.warehouse_mock.reset_mock()
        with CaptureQueriesContext(connection) as queries:
            page = self.api('get', 'purchases/pre-purchases?page=1&pageSize=20&q=ITEM', user='buyer')
        self.assertEqual(page['total'], 1)
        self.assertLess(len(queries), 15)
        self.warehouse_mock.assert_not_called()
        self.confirm(self.making([row]))
        order = PurchaseOrder.objects.get()
        detail = self.api('get', f'purchases/{order.pk}', user='buyer')['item']
        self.assertEqual(detail['allocations'][0]['sourcePath'], row.source_path)
        run = self.api('get', f'bom-runs/{row.disposition.bom_run_line.run_id}', user='buyer')['item']
        self.assertEqual(run['purchaseDrafts'][0]['id'], str(order.pk))
        self.assertEqual(self.api('get', f'purchases/made?taskId={task["id"]}', user='buyer')['total'], 1)
        self.warehouse_mock.assert_not_called()
