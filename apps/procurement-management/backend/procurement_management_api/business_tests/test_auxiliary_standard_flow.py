"""Auxiliary purchases share inspection, storage and shipping with product tasks."""
from decimal import Decimal
from importlib import import_module
from types import SimpleNamespace
from uuid import uuid4

from django.apps import apps
from django.db import connection
from django.utils import timezone

from .base import ProcurementTests
from . import test_direct_purchase as direct_tests
from ..tasks.flow_progress import product_completion
from ..tasks.models import TaskProduct
from ..warehouse.models import WarehouseFeedback


class AuxiliaryStandardFlowTests(ProcurementTests):
    auxiliary_payload = direct_tests.DirectPurchaseTests.auxiliary_payload
    create_auxiliary = direct_tests.DirectPurchaseTests.create_auxiliary
    approve = direct_tests.DirectPurchaseTests.approve
    receive = direct_tests.DirectPurchaseTests.receive
    auxiliary_task = direct_tests.DirectPurchaseTests.auxiliary_task
    purchase_command = direct_tests.DirectPurchaseTests.purchase_command
    flow = direct_tests.DirectPurchaseTests.flow
    detail = direct_tests.DirectPurchaseTests.detail
    draft = direct_tests.DirectPurchaseTests.draft
    order = direct_tests.DirectPurchaseTests.order
    receipt = direct_tests.DirectPurchaseTests.receipt

    def listing(self, tab='all'):
        return self.api('post', 'workbench/query', {'mode': 'workflow', 'workflowTab': tab,
            'ledgerId': str(self.ledger.pk)})

    def test_standard_axis_skips_only_preparation_and_assembly(self):
        task = self.auxiliary_task()
        nodes = {row['id']: row for row in self.detail(task)['taskFlow']['nodes']}
        self.assertEqual(list(nodes), ['intake_approval', 'pending', 'purchase', 'assembly',
            'quality', 'warehouse', 'shipping', 'expense', 'invoice', 'payment', 'archive'])
        for key in ('purchase', 'assembly'):
            self.assertTrue(nodes[key]['skipped'])
            self.assertFalse(nodes[key]['capabilities']['canEdit'])
        self.assertEqual(self.listing('purchase')['total'], 0)
        self.assertEqual(self.listing('quality')['total'], 1)
        self.assertNotIn('direct_purchase', [row.get('id', row.get('key'))
            for row in self.listing().get('tabs', [])])

    def test_receipts_advance_quality_and_storage_but_shipping_is_still_required(self):
        task = self.auxiliary_task()
        order = self.order(task)
        self.receipt(order, '10', '10')
        product = TaskProduct.objects.get(task_id=task['id'])
        ratios = product_completion(product)['ratios']
        self.assertEqual((ratios['quality'], ratios['warehouse'], ratios['shipping']), (1, 1, 0))
        self.assertEqual(self.listing('shipping')['total'], 1)
        self.assertFalse(self.detail(task)['taskFlow']['closeout']['operationalComplete'])
        WarehouseFeedback.objects.create(ledger=self.ledger, task_product=product,
            kind='finished_issue', source_app='warehouse-management', external_id=str(uuid4()),
            source_revision=1, received_quantity='10', inspected_quantity='10', qualified_quantity='10',
            status='completed', as_of=timezone.now(), created_by_user_id='test')
        self.assertEqual(product_completion(product)['ratios']['shipping'], Decimal(1))
        self.assertTrue(self.detail(task)['taskFlow']['closeout']['operationalComplete'])

    def test_uninspected_or_returned_material_does_not_finish_all_following_nodes(self):
        task = self.auxiliary_task()
        order = self.order(task)
        fact = self.receipt(order, '10', '0', inspected='0')
        product = TaskProduct.objects.get(task_id=task['id'])
        self.assertEqual(product_completion(product)['ratios']['quality'], 0)
        WarehouseFeedback.objects.filter(pk=fact.pk).update(is_current=False)
        self.receipt(order, '10', '4', returned='6', revision=2)
        self.assertEqual(product_completion(product)['ratios']['warehouse'], Decimal('.4'))

    def test_retired_node_migration_preserves_discussion_reminders_and_operations(self):
        from ..tasks.models import TaskNodeRecord, TaskNodeOperation
        from ..reminders.models import ReminderTask
        from ..settings.models import ProcurementNodePlan
        task = self.auxiliary_task()
        common = dict(ledger=self.ledger, task_id=task['id'], created_by_user_id='buyer')
        record = TaskNodeRecord.objects.create(**common, node_id='direct_purchase', note='历史采购记录')
        reminder = ReminderTask.objects.create(**common, number='LEGACY-AUX', node_key='direct_purchase',
            sender_user_id='buyer', sender_name='采购', recipient_user_id='buyer', recipient_name='采购')
        operation = TaskNodeOperation.objects.create(**common, node_id='direct_purchase', operation_key='legacy', operation_label='历史操作')
        TaskNodeOperation.objects.create(**common, node_id='quality', operation_key='legacy', operation_label='既有检验')
        plan = ProcurementNodePlan.objects.get(object_id=task['id'], node_key='quality')
        plan.rules_snapshot['deliveryNodeDays']['direct_purchase'] = 4
        plan.save(update_fields=['rules_snapshot'])
        ProcurementNodePlan.objects.create(ledger=self.ledger, object_type='procurementtask',
            object_id=task['id'], node_key='direct_purchase', cycle_key='initial',
            due_date=plan.due_date, standard_days=4, completed_at=timezone.now(), created_by_user_id='buyer')
        migrate = import_module('procurement_management_api.migrations.0065_remove_auxiliary_flow_node').retire_node
        migrate(apps, SimpleNamespace(connection=connection))
        migrate(apps, SimpleNamespace(connection=connection))
        record.refresh_from_db(); reminder.refresh_from_db(); operation.refresh_from_db(); plan.refresh_from_db()
        self.assertEqual((record.node_id, record.note, reminder.node_key, operation.node_id),
            ('quality', '历史采购记录', 'quality', 'quality'))
        self.assertEqual(TaskNodeOperation.objects.filter(task_id=task['id'], node_id='quality').count(), 2)
        self.assertNotIn('direct_purchase', plan.rules_snapshot['deliveryNodeDays'])
        self.assertIsNone(plan.completed_at)
        self.assertFalse(ProcurementNodePlan.objects.filter(object_id=task['id'], node_key='direct_purchase').exists())
