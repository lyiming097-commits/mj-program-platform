"""Production registration rejects unchanged plans across BOM rounds."""
from decimal import Decimal
from django.test import TransactionTestCase

from .base import ProcurementMixin
from .test_parts_planning import PartsPlanningFixtures
from ..bom.models import MaterialDisposition
from ..production.models import ProductionOrder
from ..tasks.models import TaskNodeRecord, TaskPreparationRegistration


class ProductionRegistrationTests(PartsPlanningFixtures, ProcurementMixin, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.tree[0]['supplyType'] = '自制'

    def payload(self, task, run, **kwargs):
        data = super().payload(task, {**run, 'inventory': run.get('inventory', {'signature': ''})}, **kwargs)
        data['action'] = 'production'
        for row in data['items']:
            row['action'] = 'production'
        return data

    def test_preview_preserves_disposition_identity_across_bom_rounds(self):
        task = self.received_task()
        first = self.preview(task)
        self.assertTrue(first['lines'])
        self.assertEqual(first['inventory']['rows'], [], '只有自制件的有效 BOM 仍可预览，不能误报缺少 BOM')
        self.save(task, first)
        source = MaterialDisposition.objects.get().source_key
        self.remote.advance()
        current = self.preview(self.task(task['id']))
        self.assertNotEqual(current['lines'][0]['id'], first['lines'][0]['id'])
        self.assertEqual(current['lines'][0]['dispositionSourceKey'], source)
        self.assertEqual(current['dispositions'][0]['bomRunLineId'], first['lines'][0]['id'])
        saved = self.api('get', f"bom-runs/{current['id']}")['item']
        self.assertEqual(saved['lines'][0]['dispositionSourceKey'], source)
        listing = self.api('get', 'bom-runs')['items']
        self.assertEqual(next(row for row in listing if row['id'] == current['id'])['lines'][0]['dispositionSourceKey'], source)

    def test_unchanged_submission_is_rejected_but_same_command_replays(self):
        task = self.received_task()
        run = self.preview(task)
        data = self.payload(task, run)
        first = self.save(task, run, data=data)
        self.assertEqual(self.save(task, run, data=data), first)
        task = self.task(task['id'])
        run = self.api('get', f"bom-runs/{run['id']}")['item']
        node_count = TaskNodeRecord.objects.count()
        response = self.save(task, run, status=409)
        self.assertEqual(response['code'], 'PREPARATION_UNCHANGED')
        self.assertEqual(TaskPreparationRegistration.objects.count(), 1)
        self.assertEqual(TaskNodeRecord.objects.count(), node_count)
        self.assertEqual(self.task(task['id'])['version'], task['version'])
        self.assertEqual(ProductionOrder.objects.count(), 1)

    def test_new_round_unchanged_plan_does_not_move_or_rewrite_production_order(self):
        task = self.received_task()
        first = self.preview(task)
        self.save(task, first)
        order = ProductionOrder.objects.get()
        order_version = order.row_version
        self.remote.advance()
        task = self.task(task['id'])
        current = self.preview(task)
        response = self.save(task, current, status=409)
        self.assertEqual(response['code'], 'PREPARATION_UNCHANGED')
        order.refresh_from_db()
        self.assertEqual(order.row_version, order_version)
        self.assertEqual(str(order.disposition.bom_run_line_id), first['lines'][0]['id'])
        self.assertEqual(TaskPreparationRegistration.objects.count(), 1)

    def test_changed_reserve_quantity_updates_existing_draft(self):
        task = self.received_task()
        first = self.preview(task)
        self.save(task, first)
        original = ProductionOrder.objects.get().pk
        self.remote.advance()
        task = self.task(task['id'])
        current = self.preview(task)
        self.save(task, current, extra='1.000001')
        order = ProductionOrder.objects.get()
        self.assertEqual(order.pk, original)
        self.assertEqual(order.lines.get().quantity, Decimal('11.000001'))
        self.assertEqual(TaskPreparationRegistration.objects.count(), 2)

    def test_issued_order_is_not_registered_again(self):
        task = self.received_task()
        first = self.preview(task)
        self.save(task, first)
        ProductionOrder.objects.update(status='issued', progress_authority='local')
        self.remote.advance()
        task = self.task(task['id'])
        current = self.preview(task)
        response = self.save(task, current, status=409)
        self.assertEqual(response['code'], 'PREPARATION_UNCHANGED')
        self.assertEqual(TaskPreparationRegistration.objects.count(), 1)
        self.save(task, current, extra='1', status=409)
        self.assertEqual(ProductionOrder.objects.get().lines.get().quantity, Decimal('10'))

    def test_outsource_unchanged_plan_does_not_rewrite_existing_contract_price(self):
        from ..purchases.models import PurchaseOrderLine
        self.tree[0]['supplyType'] = '委外'
        task = self.received_task()
        run = self.api('post', 'bom-runs', {'taskProductId': task['products'][0]['id'],
            'expectedVersion': task['version'], 'liveInventory': True,
            'planningQuantity': '10', 'planningScope': 'production'}, status=201)['item']
        data = self.payload(task, run)
        data['items'][0]['action'] = 'outsource'
        data['preOutsource'] = True
        self.save(task, run, data=data)
        task = self.task(task['id'])
        run = self.api('post', 'bom-runs', {'taskProductId': task['products'][0]['id'],
            'expectedVersion': task['version'], 'liveInventory': True,
            'planningQuantity': '10', 'planningScope': 'production'}, status=201)['item']
        data = self.payload(task, run)
        data['items'][0]['action'] = 'outsource'
        data['preOutsource'] = True
        response = self.save(task, run, data=data, status=409)
        self.assertEqual(response['code'], 'PREPARATION_UNCHANGED')
        self.assertEqual(TaskPreparationRegistration.objects.count(), 1)
        data['items'][0]['unitPrice'] = '4.25'
        response = self.save(task, run, data=data, status=409)
        self.assertEqual(response['code'], 'PREPARATION_UNCHANGED')
        from ..purchases.prepurchase_models import PrePurchase
        self.assertEqual(PrePurchase.objects.get().task_quantity,10)
        self.assertFalse(PurchaseOrderLine.objects.exists())
        self.assertEqual(TaskPreparationRegistration.objects.count(), 1)
