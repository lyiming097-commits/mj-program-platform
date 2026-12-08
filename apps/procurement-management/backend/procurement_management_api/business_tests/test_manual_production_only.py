from copy import deepcopy
from unittest.mock import patch
from uuid import uuid4

from django.db import transaction
from django.test import TransactionTestCase

from .base import ProcurementMixin
from .test_parts_planning import PartsPlanningFixtures
from . import test_production_bridge as bridge_fixture
from ..bom.models import BomRun
from ..purchases.prepurchase_models import PrePurchase
from ..production_bridge import planner
from ..production_bridge.models import ProductionReleaseIntent
from ..production_bridge.preparation import consume_pending, queue_preparation, sync_pending_preparations
from ..shared.errors import DomainError
from ..tasks.models import TaskPreparationRegistration


class PreparationDraftTests(PartsPlanningFixtures, ProcurementMixin, TransactionTestCase):
    def test_four_rows_register_without_confirming_production_and_replay_offline(self):
        self.tree = [{**self.tree[0], 'id': 9001+i, 'quantity': str(q), 'extendedQuantity': str(q)}
                     for i, q in enumerate([64, 32, 8, 64])]
        task = self.received_task()
        run = self.preview(task)
        data = self.payload(task, run)
        data['productionRelease'] = {'confirmed': False, 'headers': {'wood': {'leaderUserId': 'departed'}}}
        with patch.object(planner, 'ensure_production_demands', side_effect=AssertionError('not in registration')):
            result = self.save(task, run, data=data)
        self.assertEqual(PrePurchase.objects.count(), 4)
        self.assertEqual(sorted(PrePurchase.objects.values_list('task_quantity', flat=True)), [80, 320, 640, 640])
        self.assertFalse(result['item']['productionRelease']['confirmed'])
        intent = ProductionReleaseIntent.objects.get()
        self.assertTrue(intent.route_context['pendingPreparation'])
        self.assertEqual(intent.route_context['pendingPreparation']['operationId'], data['operationId'])
        self.warehouse_mock.side_effect = DomainError('离线', status=503)
        self.assertEqual(self.save(task, run, data=data), result)
        self.assertEqual(TaskPreparationRegistration.objects.count(), 1)
        consume_pending(intent.pk)
        intent.refresh_from_db()
        self.assertEqual(intent.status, 'draft')
        self.assertNotIn('pendingPreparation', intent.route_context)
        self.assertFalse(intent.batches.exists())

    def test_pending_marker_rolls_back_with_business_registration(self):
        task = self.received_task();run = self.preview(task)
        original = queue_preparation
        def fail(*args):
            original(*args)
            raise DomainError('模拟事务提交前失败', status=409)
        with patch('procurement_management_api.production_bridge.preparation.queue_preparation', side_effect=fail):
            self.save(task, run, status=409)
        self.assertFalse(PrePurchase.objects.exists())
        self.assertFalse(ProductionReleaseIntent.objects.exists())
        self.assertFalse(TaskPreparationRegistration.objects.exists())


class ManualProductionOnlyTests(ProcurementMixin, TransactionTestCase):
    def setUp(self):
        super().setUp()
        bridge_fixture.ProductionBridgeTests.setup_bridge(self)
    setup_workshops = bridge_fixture.ProductionBridgeTests.setup_workshops
    source = bridge_fixture.ProductionBridgeTests.source
    cmd = bridge_fixture.ProductionBridgeTests.cmd

    def queue(self):
        return queue_preparation(self.ctx('buyer'), self.product.task,
            {'productId': self.product.pk, 'runId': self.run.pk, 'operationId': uuid4()})

    def test_old_automatic_states_never_create_batches_or_deliveries(self):
        from ..production_bridge.models import ProductionReleaseBatch, ProductionBridgeDelivery
        from ..workshops.models import WorkshopTask
        from django.core.management import call_command
        for status in ['pending','blocked','active','draft']:
            self.intent.status=status;self.intent.save();self.queue()
            with patch('procurement_management_api.production_bridge.transport.call',side_effect=AssertionError('no automatic network requests')):
                call_command('sync_production_bridge')
            self.assertFalse(ProductionReleaseBatch.objects.exists())
            self.assertFalse(ProductionBridgeDelivery.objects.exists())
            self.assertFalse(WorkshopTask.objects.exists())

    def test_worker_failure_retries_saved_draft_once(self):
        self.queue()
        with patch.object(planner, 'ensure_production_demands', side_effect=DomainError('资料暂不可用', status=503)):
            sync_pending_preparations()
        self.intent.refresh_from_db();self.assertIn('pendingPreparation', self.intent.route_context)
        consume_pending(self.intent.pk);consume_pending(self.intent.pk)
        self.intent.refresh_from_db()
        self.assertNotIn('pendingPreparation', self.intent.route_context)
        self.assertEqual(self.intent.status,'draft')
        self.assertFalse(self.intent.batches.exists())

    def test_saved_preparation_creates_only_manual_draft_and_is_idempotent(self):
        from ..catalogs.models import Item
        from ..production.models import ProductionOrder, ProductionLine
        component=Item.objects.create(code='MANUAL-COMP',name='自制部件',unit='件',created_by_user_id='buyer')
        self.order.lines.all().delete();disposition=self.order.disposition;self.order.delete();disposition.delete()
        self.output.item=component;self.output.item_code=component.code;self.output.save()
        self.queue();sync_pending_preparations();self.queue();sync_pending_preparations()
        line=ProductionLine.objects.get(order__disposition__bom_run_line=self.output)
        self.assertEqual(line.quantity,10)
        self.assertEqual((line.order.status,line.order.progress_authority),('draft','external'))
        self.assertFalse(self.intent.batches.exists())
        self.assertEqual(ProductionOrder.objects.count(),1)

    def test_only_unissued_scheduling_drafts_are_returned_to_manual_authority(self):
        self.order.progress_authority='scheduling';self.order.save()
        sync_pending_preparations();self.order.refresh_from_db()
        self.assertEqual(self.order.progress_authority,'external')
        bridge_fixture.ProductionBridgeTests.historical_batch(self)
        sync_pending_preparations();self.order.refresh_from_db()
        self.assertEqual((self.order.progress_authority,self.order.status),('scheduling','issued'))

    def test_old_configuration_endpoints_are_retired_without_writes(self):
        from django.urls import resolve,Resolver404
        for name in ['production-release-options','production-release-confirm']:
            with self.assertRaises(Resolver404):
                resolve(f'/api/procurement-management/tasks/{self.product.task_id}/{name}')
        self.assertFalse(self.intent.batches.exists())

    def test_feature_and_readonly_historical_access(self):
        result=self.api('get','access/me',user='buyer')
        self.assertEqual(result['permissionsVersion'],3)
        self.assertTrue(result['features']['manualProductionIssueOnly'])
        self.assertNotIn('productionSchedulingRelease',result['features'])
        path=f'tasks/{self.product.task_id}/production-release-batches'
        self.assertEqual(self.api('get',path,user='buyer')['item']['batches'],[])
        batch=bridge_fixture.ProductionBridgeTests.historical_batch(self)
        result=self.api('get',path,user='buyer')['item']['batches']
        self.assertEqual(result[0]['id'],str(batch.pk))
        self.api('get',path,user='outsider',status=404)

    def test_pending_bom_change_keeps_registration_and_does_not_issue(self):
        self.queue();self.run.source_signature='changed';self.run.save()
        sync_pending_preparations()
        self.intent.refresh_from_db()
        self.assertIn('pendingPreparation',self.intent.route_context)
        self.assertFalse(self.intent.batches.exists())

    def test_frozen_historical_source_is_preserved_on_equivalent_recalculation(self):
        from ..bom.models import BomRunLine
        bridge_fixture.ProductionBridgeTests.historical_batch(self)
        newer=BomRun.objects.create(ledger=self.ledger,task_product=self.product,run_no=2,
            source_signature=self.run.source_signature,product_quantity=self.run.product_quantity,
            confirmed_at=self.run.confirmed_at,created_by_user_id='buyer')
        mapping={}
        for line in self.run.lines.order_by('line_no'):
            values={f.attname:getattr(line,f.attname) for f in line._meta.concrete_fields if not f.primary_key}
            values['run_id']=newer.pk;values['parent_line_id']=mapping.get(line.parent_line_id)
            mapping[line.pk]=BomRunLine.objects.create(**values).pk
        queue_preparation(self.ctx('buyer'),self.product.task,
            {'productId':self.product.pk,'runId':newer.pk,'operationId':uuid4()})
        consume_pending(self.intent.pk);self.intent.refresh_from_db()
        self.assertEqual(self.intent.run_id,self.run.pk)
        self.assertEqual(self.intent.batches.count(),1)
