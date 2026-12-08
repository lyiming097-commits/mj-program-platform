"""Contract-only transitions must not recalculate every product's execution."""
from time import perf_counter
from unittest.mock import patch

from django.db import connection
from django.test.utils import CaptureQueriesContext

from .base import ProcurementTests
from ..settings.models import ProcurementNodePlan
from ..tasks import flow_timing
from ..tasks.flow_progress import task_completion
from ..tasks.models import ProcurementTask


class PurchaseSubmitPerformanceTests(ProcurementTests):
    def linked_order(self):
        task = self.received_task()
        order = self.api('post', 'purchases', self.purchase_payload(purpose='task'),
                         user='buyer', status=201)['item']
        order = self.api('post', f"purchases/{order['id']}/allocations", {
            'expectedVersion': order['version'],
            'items': [{'orderLineId': order['lines'][0]['id'], 'taskId': task['id'],
                       'taskProductId': task['products'][0]['id'], 'quantity': '10',
                       'allocationKind': 'task'}],
        }, user='buyer')['item']
        return task, order

    def test_generation_and_submission_do_not_recalculate_product_execution(self):
        task, order = self.linked_order()
        model = ProcurementTask.objects.get(pk=task['id'])
        before = task_completion(model)
        plans = list(ProcurementNodePlan.objects.filter(object_type='procurementtask',
                     object_id=task['id']).order_by('pk').values())
        start = perf_counter()
        with patch.object(flow_timing, 'evaluate', wraps=flow_timing.evaluate) as evaluate, \
                CaptureQueriesContext(connection) as queries:
            order = self.generated(order)
            order = self.api('post', f"purchases/{order['id']}/submit", {
                'expectedVersion': order['version'], 'contractId': order['generatedContractId'],
            }, user='buyer')['item']
        print(f'合同生成及提审：{perf_counter() - start:.3f}s，{len(queries)} SQL，'
              f'{evaluate.call_count} 次整单重算')
        self.assertEqual(order['status'], 'pending')
        self.assertEqual(len(order['reviews']), 1)
        self.assertEqual(task_completion(ProcurementTask.objects.get(pk=task['id'])), before)
        self.assertEqual(list(ProcurementNodePlan.objects.filter(object_type='procurementtask',
                         object_id=task['id']).order_by('pk').values()), plans)
        self.assertTrue(ProcurementNodePlan.objects.filter(object_type='purchaseorder',
                        object_id=order['id'], node_key='order', started_at__isnull=False).exists())
        self.assertEqual(evaluate.call_count, 0, '生成合同、提交待审批均不改变产品执行事实')

    def test_approval_still_recalculates_linked_task(self):
        _, order = self.linked_order()
        order = self.submitted(order)
        with patch.object(flow_timing, 'evaluate', wraps=flow_timing.evaluate) as evaluate:
            order = self.api('post', f"purchases/{order['id']}/review", {
                'expectedVersion': order['version'], 'contractId': order['generatedContractId'],
                'decision': 'approve',
            })['item']
        self.assertEqual(order['status'], 'approved')
        self.assertEqual(evaluate.call_count, 1, '审批通过影响结算条件，必须同步关联任务时效')
