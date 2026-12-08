from copy import deepcopy
from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock

from django.utils import timezone
from django.db import connection
from django.test.utils import CaptureQueriesContext
from .base import ProcurementTests
from . import test_warehouse_collaboration as collaboration
from ..catalogs.models import Item
from ..inventory.models import InventorySnapshot
from ..inventory.queries import available
from ..shared.errors import DomainError
from ..warehouse.collaboration_models import WarehouseMessage
from ..warehouse.models import WarehouseFeedback
from ..warehouse.feedback import receive_feedback
from ..warehouse_sync.handlers import ACTOR
from ..warehouse_sync.models import WarehouseSyncRun, WarehouseSyncPage, WarehouseObjectBinding, WarehouseSyncBinding
from ..warehouse_sync.runner import request_sync, execute, claim, promote, RESOURCES
from ..warehouse_sync.mappings import import_bindings


class WarehouseSyncTests(ProcurementTests):
    dispatch = collaboration.WarehouseCollaborationTests.dispatch

    def setUp(self):
        super().setUp()
        self.as_of = timezone.now().isoformat()
        self.company = '17'
        self.common = {'ledgerId': str(self.ledger.pk), 'companyId': self.company, 'asOf': self.as_of}
        self.material = {**self.common, 'type': 'material', 'materialId': '30', 'itemId': str(self.item.pk), 'unit': self.item.unit, 'code': self.item.code}
        self.feeds = {'bindings': [self.message('binding', 'connection', {**self.common, 'type': 'connection', 'warehouseIds': ['1', '2'], 'version': 1}),
                                 self.message('binding', 'material:30', self.material)], 'inventory': [], 'receipts': [], 'issues': [], 'returns': []}
        self.client = Mock()
        self.client.page.side_effect = lambda resource, ledger, cursor=None: {'ok': True, 'scopeSignature': 'scope-1', 'items': deepcopy(self.feeds[resource]), 'nextCursor': None}

    def message(self, kind, key, payload, revision=1):
        return {'kind': kind, 'key': key, 'revision': revision, 'payload': payload}

    def inventory(self, value='1.123456', *, warehouse='1', revision=1):
        return self.message('inventory', 'inventory:17:30:'+warehouse, {**self.common, 'materialId': '30', 'unit': self.item.unit,
            'itemId': str(self.item.pk), 'warehouseId': warehouse, 'warehouseName': '验收仓库', 'qualifiedOnHand': value,
            'reservedQuantity': '0.000001' if Decimal(value) else '0.000000', 'pendingInspectionQuantity': '0.123456'}, revision)

    def run_sync(self):
        return execute(request_sync(self.ledger.pk).pk, self.client)

    def test_unrelated_unmapped_catalog_is_reported_without_per_row_database_work(self):
        for index in range(300):
            material_id = 'unmapped-' + str(index)
            self.feeds['bindings'].append(self.message('binding', material_id, {
                **self.material, 'materialId': material_id, 'itemId': None}))
            self.feeds['inventory'].append(self.message('inventory', material_id, {
                **self.inventory()['payload'], 'materialId': material_id, 'itemId': None}))
        with CaptureQueriesContext(connection) as queries:
            result = self.run_sync()
        self.assertEqual(result.status, 'partial')
        self.assertEqual(result.failure_count, 300)
        self.assertEqual(len(result.unbound_records), 300)
        self.assertTrue(all(row['code'] == 'UNBOUND_RECORD' for row in result.errors))
        self.assertLess(len(queries), 150, '无映射目录只能汇报，不应逐行访问数据库并长时间锁住账套')

    def zero_inventory(self, material_id='30'):
        return self.message('inventory', f'inventory:17:{material_id}:1', {
            **self.inventory('0')['payload'], 'materialId': material_id, 'itemId': None,
            'pendingInspectionQuantity': '0.000000', 'businessReservedQuantity': '0.000000',
            'availableQuantity': '0.000000'})

    def test_unassociated_zero_catalog_is_counted_as_skipped_and_can_later_be_bound(self):
        self.material['itemId'] = None
        self.feeds['inventory'] = [self.zero_inventory()]
        for _ in range(2):
            result = self.run_sync()
            self.assertEqual((result.status, result.success_count, result.unchanged_count,
                              result.failure_count, result.skipped_count), ('succeeded', 0, 0, 0, 1))
            self.assertEqual(result.errors, [])
            self.assertEqual(result.unbound_records, [])
        self.assertFalse(InventorySnapshot.objects.exists())
        self.assertFalse(WarehouseMessage.objects.exists())
        report = self.api('get', 'warehouse-sync/'+str(result.pk), user='buyer')['item']
        self.assertEqual(report['skippedCount'], 1)
        # A skipped source version was never acknowledged; mapping it later must
        # still apply that exact same version, without an invented Item.
        import_bindings([{'ledgerId':str(self.ledger.pk), 'companyId':self.company, 'kind':'material',
            'externalId':'30', 'targetId':str(self.item.pk), 'unit':self.item.unit}], apply=True, client=self.client)
        result = self.run_sync()
        self.assertEqual((result.status, result.success_count, result.skipped_count), ('succeeded', 1, 0))
        self.assertEqual(InventorySnapshot.objects.get().qualified_on_hand, 0)

    def test_unassociated_nonzero_invalid_and_document_facts_are_never_skipped(self):
        self.material['itemId'] = None
        base = self.zero_inventory()
        cases = [{field:'0.000001'} for field in ('qualifiedOnHand', 'reservedQuantity',
            'pendingInspectionQuantity', 'businessReservedQuantity', 'availableQuantity')]
        cases += [{'qualifiedOnHand':value} for value in (None, '', 'NaN', '-1', '0.0000001')]
        cases += [{'unit':''}, {'unit':'米'}, {'warehouseId':'outside'}, {'companyId':'other'},
                  {'asOf':'invalid'}, {'itemId':'invalid-uuid'}]
        for changes in cases:
            with self.subTest(changes=changes):
                self.feeds['inventory'] = [{**base, 'payload':{**base['payload'], **changes}}]
                result = self.run_sync()
                self.assertEqual((result.status, result.failure_count, result.skipped_count), ('partial', 1, 0))
        # A warehouse business source with an unresolved/invalid association is
        # actionable even when its inventory is zero; it is not spare catalog.
        self.feeds['bindings'].append(self.message('binding', 'historical-source', {
            **self.material, 'type':'source', 'sourceType':'purchase', 'sourceLineId':'legacy-line'}))
        self.feeds['inventory'] = [base]
        result = self.run_sync()
        self.assertEqual((result.status, result.failure_count, result.skipped_count), ('partial', 1, 0))
        self.feeds['inventory'] = []
        self.feeds['receipts'] = [{**base, 'kind':'receipt'}]
        result = self.run_sync()
        self.assertEqual((result.status, result.failure_count, result.skipped_count), ('partial', 1, 0))
        self.assertEqual(result.errors[0]['code'], 'UNBOUND_RECORD')
        self.assertFalse(InventorySnapshot.objects.exists())
        self.assertFalse(WarehouseMessage.objects.exists())

    def test_lost_mapping_does_not_skip_zero_or_overwrite_prior_inventory_fact(self):
        self.feeds['inventory'] = [self.inventory()]
        self.assertEqual(self.run_sync().success_count, 1)
        original = list(InventorySnapshot.objects.values())
        self.material['itemId'] = None
        self.feeds['inventory'] = [{**self.zero_inventory(), 'revision':2}]
        result = self.run_sync()
        self.assertEqual((result.status, result.failure_count, result.skipped_count), ('partial', 1, 0))
        self.assertEqual(list(InventorySnapshot.objects.values()), original)

    def test_mixed_sync_counts_applied_skipped_and_failed_facts_separately(self):
        for material_id in ('unrelated-zero', 'unbound-nonzero'):
            self.feeds['bindings'].append(self.message('binding', 'material:'+material_id, {
                **self.material, 'materialId':material_id, 'itemId':None}))
        nonzero = self.zero_inventory('unbound-nonzero')
        nonzero['payload']['qualifiedOnHand'] = '0.000001'
        self.feeds['inventory'] = [self.inventory(), self.zero_inventory('unrelated-zero'), nonzero]
        result = self.run_sync()
        self.assertEqual((result.status, result.success_count, result.skipped_count,
                          result.failure_count), ('partial', 1, 1, 1))
        self.assertEqual(result.errors[0]['key'], nonzero['key'])
        self.assertEqual(InventorySnapshot.objects.count(), 1)

    def test_32284_zero_catalog_rows_have_no_false_failures_or_per_material_queries(self):
        run = claim(request_sync(self.ledger.pk).pk)
        run.resource_index, run.scopes = len(RESOURCES), {'bindings':'scope-1'}
        run.save(update_fields=['resource_index','scopes'])
        bindings = [self.feeds['bindings'][0]]
        inventory = []
        for index in range(32284):
            material_id = str(index+1000)
            bindings.append(self.message('binding', 'material:'+material_id, {
                **self.material, 'materialId':material_id, 'itemId':None}))
            inventory.append(self.zero_inventory(material_id))
        pages = []
        for resource, messages in [('bindings',bindings), ('inventory',inventory)]:
            pages.extend(WarehouseSyncPage(run=run, resource=resource, page_key=str(start),
                items=messages[start:start+500]) for start in range(0,len(messages),500))
        WarehouseSyncPage.objects.bulk_create(pages)
        with CaptureQueriesContext(connection) as queries:
            result = promote(run)
        self.assertEqual((result.status, result.skipped_count, result.failure_count), ('succeeded', 32284, 0))
        self.assertLess(len(queries), 40, '未关联零库存不得逐物料查询或创建本地事实')
        self.assertFalse(InventorySnapshot.objects.exists())
        self.assertFalse(WarehouseMessage.objects.exists())

    def receipt(self, order, *, revision=1, received='5.123456', posted='0.000000', returned='0.000000'):
        line = order['lines'][0]
        message = self.message('receipt', line['id'], {**self.common, 'orderId': order['id'], 'orderLineId': line['id'],
            'registeredQuantity': received, 'receivedQuantity': received, 'inspectedQuantity': received,
            'acceptedQuantity': '4.123456', 'rejectedQuantity': '1.000000', 'postedQuantity': posted,
            'returnedPostedQuantity': returned, 'returnedUnpostedQuantity': '0.000000', 'documents': []}, revision)
        message['source'] = {**self.material, 'sourceType': 'purchase', 'sourceLineId': line['id'], 'rawLineId': '40', 'sourceDocumentId': order['id']}
        return message

    def test_inventory_six_decimals_multiple_warehouses_zero_and_replay(self):
        self.feeds['inventory'] = [self.inventory(), self.inventory('2.000001', warehouse='2')]
        run = self.run_sync()
        self.assertEqual(run.status, 'succeeded', run.errors)
        self.assertEqual(run.success_count, 2)
        first = InventorySnapshot.objects.get(is_current=True, warehouse_external_id='1')
        self.assertEqual(first.qualified_on_hand, Decimal('1.123456'))
        self.assertEqual(available(first), Decimal('1.123455'))
        result = self.api('get', 'inventory/snapshots')['items']
        self.assertEqual(next(x for x in result if x['warehouseExternalId']=='1')['qualifiedOnHand'], '1.123456')
        self.assertEqual(self.run_sync().unchanged_count, 2)
        self.feeds['inventory'][0] = self.inventory('0.000000', revision=2)
        self.assertEqual(self.run_sync().status, 'succeeded')
        self.assertEqual(InventorySnapshot.objects.get(is_current=True, warehouse_external_id='1').qualified_on_hand, 0)
        self.assertEqual(sum(x.qualified_on_hand for x in InventorySnapshot.objects.filter(is_current=True)), Decimal('2.000001'))

    def test_same_version_conflict_old_version_partial_and_outage_preserves_data(self):
        self.feeds['inventory'] = [self.inventory(revision=2)]
        self.run_sync()
        self.feeds['inventory'] = [self.inventory('8.123456', revision=2), {**self.inventory(warehouse='2'), 'payload': {**self.inventory(warehouse='2')['payload'], 'materialId': 'unbound', 'itemId': None}}]
        run = self.run_sync()
        self.assertEqual(run.status, 'partial')
        self.assertEqual(run.failure_count, 2)
        self.assertEqual(run.errors[0]['code'], 'SNAPSHOT_CONFLICT')
        self.assertEqual(len(run.unbound_records), 1)
        self.feeds['inventory'] = [self.inventory('0.000000', revision=1)]
        self.assertEqual(self.run_sync().unchanged_count, 1)
        before = list(InventorySnapshot.objects.values())
        self.client.page.side_effect = DomainError('offline', code='WAREHOUSE_UNAVAILABLE', status=503)
        self.assertEqual(self.run_sync().status, 'retry_wait')
        self.assertEqual(list(InventorySnapshot.objects.values()), before)

    def test_unchanged_inventory_is_reused_when_warehouse_returns_to_allowed_scope(self):
        self.feeds['inventory'] = [self.inventory(), self.inventory('2.000001', warehouse='2')]
        self.assertEqual(self.run_sync().status, 'succeeded')
        self.feeds['bindings'][0]['payload']['warehouseIds'] = ['1']
        self.feeds['inventory'] = [self.inventory()]
        self.assertEqual(self.run_sync().status, 'succeeded')
        self.assertFalse(InventorySnapshot.objects.get(warehouse_external_id='2').is_current)
        self.feeds['bindings'][0]['payload']['warehouseIds'] = ['1', '2']
        self.feeds['inventory'].append(self.inventory('2.000001', warehouse='2'))
        self.assertEqual(self.run_sync().unchanged_count, 2)
        self.assertEqual(InventorySnapshot.objects.filter(is_current=True).count(), 2)
        self.assertEqual(InventorySnapshot.objects.count(), 2)

    def test_staging_resume_does_not_publish_incomplete_pages(self):
        first = self.inventory()
        def pages(resource, ledger, cursor=None):
            if resource == 'inventory':
                if cursor is None:
                    return {'items': [first], 'nextCursor': 'next', 'scopeSignature': 'scope-1'}
                raise DomainError('temporary outage')
            return {'items': self.feeds[resource], 'nextCursor': None, 'scopeSignature': 'scope-1'}
        self.client.page.side_effect = pages
        run = self.run_sync()
        self.assertEqual(run.status, 'retry_wait')
        self.assertFalse(InventorySnapshot.objects.exists())
        self.assertEqual(run.cursor, 'next')
        WarehouseSyncRun.objects.filter(pk=run.pk).update(next_attempt_at=timezone.now()-timedelta(seconds=1))
        self.client.page.side_effect = lambda resource, ledger, cursor=None: {'items': [self.inventory('2.000001', warehouse='2')] if resource == 'inventory' else self.feeds[resource], 'nextCursor': None, 'scopeSignature': 'scope-1'}
        result = execute(run.pk, self.client)
        self.assertEqual(result.status, 'succeeded', result.errors)
        self.assertEqual(InventorySnapshot.objects.filter(is_current=True).count(), 2)
        self.assertEqual(self.client.page.call_args_list[-5].args[2], 'next')

    def test_scope_change_aborts_entire_promotion_and_existing_run_is_reused(self):
        run = request_sync(self.ledger.pk, ctx=self.ctx('buyer'))
        self.assertEqual(request_sync(self.ledger.pk).pk, run.pk)
        self.feeds['inventory'] = [self.inventory()]
        self.client.page.side_effect = lambda resource, ledger, cursor=None: {'items': self.feeds[resource], 'nextCursor': None, 'scopeSignature': 'different' if resource=='issues' else 'scope-1'}
        self.assertEqual(execute(run.pk, self.client).status, 'retry_wait')
        self.assertFalse(InventorySnapshot.objects.exists())
        self.assertFalse(WarehouseSyncBinding.objects.exists())
        from ..audit.models import BusinessAction
        action = BusinessAction.objects.get(object_type='warehouse_sync')
        self.assertEqual(action.effective_user_id, 'buyer')
        self.assertEqual(action.created_by_user_id, ACTOR)

    def test_receipt_pull_and_push_share_inbox_and_no_financial_completion(self):
        order = self.ordered(); self.dispatch(order)
        self.feeds['bindings'].append(self.message('ack', order['id'], {
            'ledgerId':str(self.ledger.pk),'companyId':self.company,'orderId':order['id'],'status':'ready'}))
        receipt = self.receipt(order)
        self.feeds['receipts'] = [receipt]
        self.assertEqual(self.run_sync().status, 'succeeded')
        self.assertEqual(WarehouseFeedback.objects.get().qualified_quantity, 0)
        self.assertEqual(receive_feedback(receipt)['result'], 'replayed')
        self.feeds['receipts'] = [self.receipt(order, revision=2, posted='4.123456')]
        ret = {**self.common, 'orderId': order['id'], 'orderLineId': order['lines'][0]['id'],
            'returnLineId': 'R1', 'returnType': '入库后退货', 'quantity': '0.123456', 'status': '已退回',
            'inboundId': '10', 'inboundLineId': '11', 'documents': []}
        self.feeds['returns'] = [{**self.message('return', 'R1', ret), 'source': receipt['source']}]
        run = self.run_sync()
        self.assertEqual(run.status, 'succeeded', run.errors)
        from ..purchases.models import ReturnRequest
        self.assertEqual(ReturnRequest.objects.get().status, 'requested')
        self.feeds['receipts'] = [self.receipt(order, revision=3, posted='4.123456', returned='0.123456')]
        self.run_sync()
        self.assertEqual(WarehouseFeedback.objects.get(is_current=True).qualified_quantity, Decimal('4.000000'))
        self.assertEqual(WarehouseMessage.objects.filter(kind='receipt').count(), 3)

    def test_delivery_is_per_product_per_unit_and_revocation_reopens(self):
        from ..tasks.models import TaskProduct, ProcurementTask
        task = self.received_task()
        product = TaskProduct.objects.get(pk=task['products'][0]['id'])
        other_item = Item.objects.create(code='OTHER-UNIT', name='第二产品', unit='米', kind='finished', default_supply='make', created_by_user_id='manager')
        second = TaskProduct.objects.create(ledger=self.ledger, task_id=task['id'], line_no=2, item=other_item,
            item_name=other_item.name, unit='米', quantity='2.0000', created_by_user_id='manager')
        self.feeds['bindings'].append(self.message('binding', 'material:31', {**self.material, 'materialId':'31', 'unit':'米', 'itemId':str(other_item.pk)}))
        def issue(target, material, quantity, rev=1):
            return self.message('issue', 'issue:17:'+str(target.pk), {**self.common, 'sourceType':'sales',
                'rawLineId':str(target.pk), 'sourceLineId':str(target.pk), 'sourceDocumentId':'external',
                'materialId':material, 'unit':target.unit, 'issuedQuantity':quantity, 'documents':[]}, rev)
        self.feeds['issues'] = [issue(product, '30', '100.123456')]
        self.assertEqual(self.run_sync().status, 'succeeded')
        self.assertIsNone(ProcurementTask.objects.get(pk=task['id']).delivered_at)
        self.feeds['issues'].append(issue(second, '31', '2.000001'))
        self.assertEqual(self.run_sync().status, 'succeeded')
        self.assertIsNotNone(ProcurementTask.objects.get(pk=task['id']).delivered_at)
        self.feeds['issues'][1] = issue(second, '31', '0.000000', 2)
        self.run_sync()
        self.assertIsNone(ProcurementTask.objects.get(pk=task['id']).delivered_at)

    def test_historical_mapping_preview_is_read_only_apply_idempotent_and_conflicts_fail(self):
        self.material['itemId'] = None
        rows = [{'ledgerId': str(self.ledger.pk), 'companyId': self.company, 'kind':'material',
            'externalId':'30', 'targetId':str(self.item.pk), 'unit':'件'}]
        self.assertFalse(import_bindings(rows, client=self.client)['applied'])
        self.assertFalse(WarehouseObjectBinding.objects.exists())
        self.assertTrue(import_bindings(rows, apply=True, client=self.client)['applied'])
        self.assertEqual(import_bindings(rows, apply=True, client=self.client)['items'][0]['result'], 'unchanged')
        self.assertEqual(WarehouseObjectBinding.objects.count(), 1)
        wrong = deepcopy(rows); wrong[0]['unit']='米'
        with self.assertRaises(DomainError):
            import_bindings(wrong, apply=True, client=self.client)
        self.assertEqual(WarehouseObjectBinding.objects.count(), 1)

    def test_sync_api_requires_specific_ledger_and_scoped_report(self):
        response = self.api('post', 'warehouse-sync', {'ledgerId':str(self.ledger.pk)}, user='buyer', status=202)
        again = self.api('post', 'warehouse-sync', {'ledgerId':str(self.ledger.pk)}, user='buyer', status=202)
        self.assertEqual(response['item']['id'], again['item']['id'])
        self.api('post', 'warehouse-sync', {'ledgerId':'all'}, status=400)
        self.api('get', 'warehouse-sync/'+response['item']['id'], user='outsider', status=403)
        self.api('post', 'warehouse-sync', {'ledgerId':str(self.other.pk)}, user='outsider', status=403)
        run = claim(response['item']['id'])
        self.assertIsNotNone(run)
        self.assertIsNone(claim(run.pk))
        listed=self.api('get','warehouse-sync',user='buyer')['items']
        self.assertEqual(listed[0]['id'],response['item']['id'])
        self.assertEqual(self.api('get','warehouse-sync',user='outsider')['items'],[])
        self.api('get','warehouse-sync?ledgerId=invalid',user='buyer',status=400)

    def test_production_and_assembly_receipts_do_not_create_workshop_completion(self):
        from .test_workshops import WorkshopFixtures
        from ..production.models import ProductionLine
        from ..tasks.models import TaskProduct
        order, product = WorkshopFixtures.source(self)
        order.status = 'issued'; order.save()
        line = order.lines.get()
        def receipt(key, source_id):
            return self.message('receipt', key, {**self.common, 'sourceType':'production', 'sourceLineId':str(source_id),
                'rawLineId':key, 'sourceDocumentId':str(order.pk), 'materialId':'30', 'unit':'件',
                'receivedQuantity':'1.123456', 'postedQuantity':'1.000001', 'documents':[]})
        self.feeds['receipts'] = [receipt('production:17:1', line.pk), receipt('production:17:2', product.pk)]
        result = self.run_sync()
        self.assertEqual(result.status, 'succeeded', result.errors)
        line.refresh_from_db()
        self.assertEqual(line.completed_quantity, 0)
        self.assertEqual(line.qualified_quantity, Decimal('1.000001'))
        self.assertEqual(WarehouseFeedback.objects.get(task_product=product).kind, 'finished_receipt')
        task = self.task(str(product.task_id))
        fact = next(x for x in task['products'] if x['id']==str(product.pk))['warehouseFacts'][0]
        self.assertEqual(fact['qualifiedQuantity'], '1.000001')

    def test_stable_source_uuid_resolves_material_without_name_or_code_matching(self):
        from ..tasks.models import TaskProduct
        product = TaskProduct.objects.get(pk=self.received_task()['products'][0]['id'])
        self.material['itemId'] = None
        source = {**self.common, 'type':'source', 'sourceType':'sales', 'rawLineId':'60',
            'sourceLineId':str(product.pk), 'sourceDocumentId':'remote-sale', 'materialId':'30', 'unit':'件'}
        self.feeds['bindings'].append(self.message('binding', 'issue:17:60', source))
        self.feeds['inventory'] = [self.inventory()]
        self.feeds['inventory'][0]['payload']['itemId'] = None
        run = self.run_sync()
        self.assertEqual(run.status, 'succeeded', run.errors)
        self.assertEqual(InventorySnapshot.objects.get(is_current=True).item_id, product.item_id)
        self.assertFalse(WarehouseObjectBinding.objects.exists())
        # A matching material label is insufficient when the source has no UUID.
        source['sourceLineId'] = 'legacy-label'
        self.feeds['inventory'][0] = self.inventory('9.123456', revision=2)
        self.feeds['inventory'][0]['payload']['itemId'] = None
        run = self.run_sync()
        self.assertEqual(run.status, 'partial')
        self.assertEqual(run.unbound_records[0]['code'], 'UNBOUND_RECORD')
        self.assertEqual(InventorySnapshot.objects.get(is_current=True).qualified_on_hand, Decimal('1.123456'))
        # An explicit material binding still takes precedence and is validated
        # against the source target; it is never silently replaced by inference.
        other = Item.objects.create(code='DIFFERENT', name='同名物料', unit='件', kind='finished',
            default_supply='buy', created_by_user_id='manager')
        self.material['itemId'] = str(other.pk)
        source['sourceLineId'] = str(product.pk)
        self.feeds['inventory'] = []
        self.feeds['issues'] = [self.message('issue', 'issue:17:60',
            {**source, 'issuedQuantity':'10.000000', 'documents':[]})]
        run = self.run_sync()
        self.assertEqual(run.status, 'partial')
        self.assertEqual(run.errors[0]['code'], 'BINDING_INVALID')
        self.assertFalse(WarehouseFeedback.objects.filter(task_product=product).exists())

    def test_legacy_task_total_never_confirms_multi_product_delivery_or_overwrites_live_facts(self):
        from ..tasks.models import TaskProduct, ProcurementTask
        from ..shared.imports import import_snapshots
        task = self.received_task()
        product = TaskProduct.objects.get(pk=task['products'][0]['id'])
        TaskProduct.objects.create(ledger=self.ledger, task_id=task['id'], line_no=2,
            item=self.item, item_name=self.item.name, unit='件', quantity=2, created_by_user_id='manager')
        payload = {**self.common, 'kind':'finished_issue', 'taskId':task['id'],
            'sourceApp':'warehouse-management', 'externalId':'legacy-total',
            'receivedQuantity':'999', 'inspectedQuantity':'999', 'qualifiedQuantity':'999',
            'abnormalQuantity':'0', 'status':'completed'}
        payload.pop('companyId')
        envelope = {'kind':'warehouse', 'key':'task:'+task['id'], 'revision':1, 'payload':payload}
        import_snapshots(self.ctx(), [envelope], apply=True)
        self.assertIsNone(ProcurementTask.objects.get(pk=task['id']).delivered_at)
        self.feeds['issues'] = [self.message('issue', 'issue:17:60', {**self.common,
            'sourceType':'sales', 'rawLineId':'60', 'sourceLineId':str(product.pk),
            'materialId':'30', 'unit':'件', 'issuedQuantity':'10.000000', 'documents':[]})]
        self.assertEqual(self.run_sync().status, 'succeeded')
        envelope['revision'] = 2
        with self.assertRaises(DomainError) as caught:
            import_snapshots(self.ctx(), [envelope], apply=True)
        self.assertEqual(caught.exception.code, 'WAREHOUSE_FEEDBACK_MANAGED')

    def test_historical_return_mapping_rejects_repeated_cursor_without_writes(self):
        rows = [{'ledgerId':str(self.ledger.pk), 'companyId':self.company, 'kind':'return_line',
            'externalId':'missing-return', 'targetId':str(self.ledger.pk), 'unit':'件'}]
        self.client.page.side_effect = lambda resource, ledger, cursor=None: {
            'items':self.feeds[resource], 'scopeSignature':'scope-1',
            'nextCursor':'repeated' if resource == 'returns' else None}
        with self.assertRaises(DomainError) as caught:
            import_bindings(rows, client=self.client)
        self.assertIn('游标重复', str(caught.exception))
        self.assertFalse(WarehouseObjectBinding.objects.exists())

    def test_historical_purchase_source_requires_mapping_and_can_then_sync_without_publication(self):
        order = self.ordered()
        message = self.receipt(order)
        message['key']='purchase:17:40'
        message['payload'] = {**message.pop('source'), **message['payload']}
        message['payload'].pop('orderId'); message['payload'].pop('orderLineId')
        message['payload']['sourceLineId']='legacy-line'
        self.feeds['receipts'] = [message]
        self.assertEqual(self.run_sync().status, 'partial')
        self.assertFalse(WarehouseFeedback.objects.exists())
        self.feeds['bindings'].append(self.message('binding', 'purchase:17:40', {**message['payload'], 'type':'source'}))
        mapping = [{'ledgerId':str(self.ledger.pk),'companyId':self.company,'kind':'purchase_line',
            'externalId':message['key'],'targetId':order['lines'][0]['id'],'unit':'件'}]
        import_bindings(mapping, apply=True, client=self.client)
        result = self.run_sync()
        self.assertEqual(result.status, 'succeeded', result.errors)
        self.assertEqual(WarehouseFeedback.objects.get().received_quantity, Decimal('5.123456'))

    def test_unposted_rejection_return_and_replenishment_keep_separate_totals(self):
        order = self.ordered(); self.dispatch(order)
        receipt=self.receipt(order)
        receipt['payload']['returnedUnpostedQuantity']='1.000000'
        self.feeds['receipts']=[receipt]
        ret={**self.common,'orderId':order['id'],'orderLineId':order['lines'][0]['id'], 'returnLineId':'reject-1',
             'returnType':'未入库不合格','quantity':'1.000000','status':'已退回','inboundId':'10','inboundLineId':'11'}
        self.feeds['returns']=[{**self.message('return','reject-1',ret),'source':receipt['source']}]
        result=self.run_sync()
        self.assertEqual(result.status,'succeeded',result.errors)
        fact=WarehouseFeedback.objects.get(is_current=True)
        self.assertEqual(fact.qualified_quantity,0)
        self.assertEqual(fact.source_snapshot['returnedUnpostedQuantity'],'1.000000')
        replacement=self.receipt(order,revision=2,received='6.123456',posted='5.123456')
        replacement['payload'].update(inspectedQuantity='6.123456',acceptedQuantity='5.123456',returnedUnpostedQuantity='1.000000')
        self.feeds['receipts']=[replacement]
        self.assertEqual(self.run_sync().status,'succeeded')
        self.assertEqual(WarehouseFeedback.objects.get(is_current=True).qualified_quantity,Decimal('5.123456'))

    def test_bom_keeps_external_precision_without_rounding_up_plannable_stock(self):
        from types import SimpleNamespace
        from ..bom.calculation_services import _stock_row
        from ..bom.models import BomRun, BomRunLine
        self.feeds['inventory']=[self.inventory('1.123456')]
        self.run_sync()
        from ..inventory.models import WarehouseInventoryFact
        fact = WarehouseInventoryFact.objects.create(company_external_id='17', company_name='测试公司', warehouse_external_id='1',
            warehouse_name='测试仓库', material_external_id='1', item=self.item, item_code=self.item.code,
            item_name=self.item.name, unit=self.item.unit, qualified_on_hand=Decimal('1.123456'), reserved_quantity=Decimal('0.000001'),
            pending_inspection_quantity=Decimal('0.123456'), allocatable=True, content_signature='precision', as_of=timezone.now(), created_by_user_id='test')
        row=_stock_row(SimpleNamespace(ledger_id=self.ledger.pk), {'calculatedRows':[],
            '_stocksByItem': {str(self.item.pk): [fact]}, '_plannedByFact': {}},
            {'extendedQuantity':'1','itemId':str(self.item.pk),'sourceType':'buy','sourceNodeId':'source',
             'parentSourceNodeId':None,'levelPath':'1','itemCode':self.item.code,'itemName':self.item.name,
             'model':'','brand':'','unit':'件'}, '2.0000')
        self.assertEqual(row['availableOwnQuantity'],'1.123455')
        self.assertEqual(row['shortageQuantity'],'0.876545')
        task=self.received_task()
        run=BomRun.objects.create(ledger=self.ledger, task_product_id=task['products'][0]['id'],run_no=1,
            source_signature='precision',product_quantity=2,created_by_user_id='test')
        line=BomRunLine.objects.create(ledger=self.ledger,run=run,line_no=1,item=self.item,item_name=self.item.name,
            unit='件',quantity=2,source_type='buy',suggested_action='purchase',available_own_quantity=row['availableOwnQuantity'],
            pending_inspection_quantity='0.123456',created_by_user_id=ACTOR)
        line.refresh_from_db()
        self.assertEqual(line.available_own_quantity,Decimal('1.123455'))
        self.assertEqual(line.pending_inspection_quantity,Decimal('0.123456'))
