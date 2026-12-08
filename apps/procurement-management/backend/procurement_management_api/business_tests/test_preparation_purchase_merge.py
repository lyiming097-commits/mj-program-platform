from decimal import Decimal
from django.test import TransactionTestCase, override_settings
from .base import ProcurementMixin
from .test_parts_planning import PartsPlanningFixtures
from ..purchases.models import PurchaseOrder, PurchaseOrderLine


@override_settings(PRE_PURCHASE_REQUIRE_REGISTRATION=False)
class PreparationMergeTests(PartsPlanningFixtures, ProcurementMixin, TransactionTestCase):
    def test_supplier_mode_creates_distinct_lines_and_idempotent_result(self):
        self.tree.append({**self.tree[0],'id':9002})
        task=self.received_task();run=self.preview(task);data=self.payload(task,run)
        data['prePurchase']=False;data['purchaseOrderMode']='by_supplier'
        data['items'][1]['unitPrice']='7'
        data['items'][1]['requiredDate']='2027-01-20'
        result=self.save(task,run,data=data)['item']
        order=PurchaseOrder.objects.get()
        self.assertEqual(order.lines.count(),2)
        self.assertEqual({row.order_id for row in PurchaseOrderLine.objects.all()},{order.pk})
        self.assertEqual({row.unit_price for row in order.lines.all()},{Decimal('3.5'),Decimal('7')})
        self.assertEqual(len({row['lineId'] for row in result['executionRefs']}),2)
        self.assertEqual(self.save(task,run,data=data)['item'],result)
        data['purchaseOrderMode']='separate'
        self.assertEqual(self.save(task,run,data=data,status=409)['code'],'IDEMPOTENCY_CONFLICT')

    def test_multiline_order_cannot_be_cancelled_by_one_source_reflow(self):
        self.tree.append({**self.tree[0],'id':9002})
        task=self.received_task();run=self.preview(task);data=self.payload(task,run)
        data['prePurchase']=False;data['purchaseOrderMode']='by_supplier';self.save(task,run,data=data)
        original=list(PurchaseOrderLine.objects.values_list('id','quantity'))
        self.remote.advance();self.remote.set_stock(self.item,'100')
        task=self.task(task['id']);run=self.preview(task)
        changed=self.payload(task,run);changed['prePurchase']=False
        self.assertEqual(self.save(task,run,data=changed,status=409)['code'],'MERGED_EXECUTION_LOCKED')
        self.assertEqual(list(PurchaseOrderLine.objects.values_list('id','quantity')),original)

    def test_outsource_supplier_mode_keeps_independent_rows(self):
        self.tree[0]['supplyType']='委外'
        self.tree.append({**self.tree[0],'id':9002})
        task=self.received_task()
        run=self.api('post', 'bom-runs', {'taskProductId': task['products'][0]['id'],
            'expectedVersion': task['version'], 'liveInventory': True, 'planningScope': 'production'},
            user='buyer', status=201)['item']
        data=self.payload(task,run)
        data['action']='production';data['purchaseOrderMode']='by_supplier'
        for row in data['items']:row['action']='outsource'
        result=self.save(task,run,data=data)['item']
        order=PurchaseOrder.objects.get()
        self.assertEqual(order.kind,'outsource');self.assertEqual(order.lines.count(),2)
        self.assertEqual(len(result['executionRefs']),2)
