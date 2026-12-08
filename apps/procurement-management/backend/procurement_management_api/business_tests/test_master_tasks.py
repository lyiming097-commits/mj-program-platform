from copy import deepcopy
from uuid import uuid4
from decimal import Decimal
from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from ..master_tasks.services import mark, refresh, snapshot, accept_progress
from ..master_tasks.models import ProductionMasterSource
from ..production_bridge.models import ProductionBridgeDelivery
from ..shared.services import signature
from ..shared.errors import DomainError
from ..tasks.models import TaskPreparationRegistration


class MasterSourceTests(WorkshopFixtures, ProcurementTests):
    def setup_source(self):
        order, product = self.source()
        return order, product

    def test_confirmed_demand_uses_outbox_and_stable_version(self):
        order, product = self.setup_source()
        source = mark(product, 'manager');refresh(source.pk);refresh(source.pk)
        source.refresh_from_db()
        self.assertEqual(source.revision,1)
        self.assertEqual(ProductionBridgeDelivery.objects.filter(action='master-tasks').count(),1)
        self.assertEqual(Decimal(source.snapshot['requiredQuantity']),product.quantity)
        self.assertTrue(source.snapshot['demands'])
        self.assertTrue(any(row['finalOutput'] for row in source.snapshot['demands']))

    def test_finished_stock_excluded_but_not_material_purchases(self):
        order, product = self.setup_source()
        TaskPreparationRegistration.objects.create(ledger=self.ledger,task=product.task,task_product=product,
            action='stock',quantity=4,registered_date=self.due,handler_user_id='buyer',
            details={'stockPurpose':'finished-inbound'},created_by_user_id='test')
        self.assertEqual(Decimal(snapshot(product)['requiredQuantity']),6)

    def test_progress_unknown_separate_from_production_and_versioned(self):
        order, product = self.setup_source();source=mark(product);refresh(source.pk)
        progress={'producedQuantity':'3.000001','storedQuantity':None,'completionBasis':'ready'}
        data={'operationId':str(uuid4()),'sourceLedgerId':str(product.ledger_id),'sourceOrderId':str(product.task_id),
            'sourceProductId':str(product.pk),'revision':1,'progress':progress,'signature':signature(progress)}
        first=accept_progress(data);self.assertEqual(accept_progress(data),first)
        source.refresh_from_db();self.assertIsNone(source.progress['storedQuantity'])
        self.assertEqual(source.progress['producedQuantity'],'3.000001')
        changed=deepcopy(data);changed['operationId']=str(uuid4());changed['progress']['producedQuantity']='4.000001';changed['signature']=signature(changed['progress'])
        with self.assertRaises(DomainError):accept_progress(changed)
        changed['revision']=2;accept_progress(changed)
        data['operationId']=str(uuid4());self.assertTrue(accept_progress(data)['ignoredOlder'])

    def test_whole_product_outsourcing_is_not_internal_demand(self):
        order, product = self.setup_source()
        order.disposition.bom_run_line.source_type = 'outsource'
        order.disposition.bom_run_line.save(update_fields=['source_type'])
        data = snapshot(product)
        self.assertEqual(Decimal(data['requiredQuantity']), 0)
        self.assertFalse(data['active'])
        self.assertEqual(data['demands'], [])

    def test_pending_dispatch_keeps_only_admitted_frozen_scope_on_path_change(self):
        from ..task_handoff.models import ProductionSheetFreeze, ProductionSheetDispatch, ProductionSheetClaim
        order, product = self.setup_source()
        before = snapshot(product)
        key = 'production:'+str(order.lines.get().pk)
        line_id = str(uuid4())
        frozen = ProductionSheetFreeze.objects.create(ledger=self.ledger, kind='production',sheet_id=uuid4(),signature='f'*64,
            snapshot={'header':{'taskId':str(product.task_id)},'lines':[{'sheetLineId':line_id,'productId':str(product.pk),
                'kind':'production','sourceId':str(order.lines.get().pk),'splitKey':'','item':before['demands'][0]['item']}]},created_by_user_id='manager')
        delivery = ProductionBridgeDelivery.objects.create(action='task-sheets',payload={},created_by_user_id='manager')
        outgoing = ProductionSheetDispatch.objects.create(ledger=self.ledger,freeze=frozen,delivery=delivery,status='withdrawing',created_by_user_id='manager')
        ProductionSheetClaim.objects.create(ledger=self.ledger,dispatch=outgoing,sheet_line_id=line_id,source_key=key,quantity='4.000001',created_by_user_id='manager')
        order.disposition.bom_run_line.source_type = 'outsource'
        order.disposition.bom_run_line.save(update_fields=['source_type'])
        changed = snapshot(product, before)
        self.assertEqual(changed['deliveryState'], 'withdrawing')
        self.assertEqual(Decimal(changed['requiredQuantity']), Decimal('4.000001'))
        self.assertEqual(Decimal(changed['demands'][0]['quantity']), Decimal('4.000001'))
        history = snapshot(product)
        self.assertTrue(history['active'])
        self.assertIsNone(history['requiredQuantity'])
        self.assertEqual(Decimal(history['demands'][0]['quantity']), Decimal('4.000001'))
        self.assertFalse(history['demands'][0]['finalOutput'])

    def test_history_manifest_is_readonly_and_does_not_issue_tasks(self):
        from io import StringIO
        from django.core.management import call_command
        from ..workshops.models import WorkshopTask
        self.setup_source()
        call_command('backfill_production_masters', stdout=StringIO())
        self.assertFalse(ProductionMasterSource.objects.exists())
        for _ in range(2): call_command('backfill_production_masters',apply=True,stdout=StringIO())
        self.assertEqual(ProductionMasterSource.objects.count(), 1)
        self.assertEqual(ProductionBridgeDelivery.objects.filter(action='master-tasks').count(), 1)
        self.assertFalse(ProductionBridgeDelivery.objects.filter(action='task-sheets').exists())
        self.assertFalse(WorkshopTask.objects.exists())
