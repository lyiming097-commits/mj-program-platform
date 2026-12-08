"""Exercise the real multi-material preparation command, including timing writes."""
from unittest.mock import patch

from django.db import connection
from django.test.utils import CaptureQueriesContext

from .base import ProcurementTests
from .test_parts_planning import PartsPlanningFixtures
from ..audit.models import BusinessAction
from ..purchases.models import PurchaseOrderLine
from ..purchases.prepurchase_models import PrePurchase
from ..settings.models import ProcurementNodePlan
from ..tasks import flow_timing
from ..tasks.models import TaskPreparationRegistration


class PreparationPerformanceTests(PartsPlanningFixtures, ProcurementTests):
    def test_multi_material_save_calculates_task_timing_once(self):
        self.tree = [{**self.tree[0], 'id': 9001 + index} for index in range(10)]
        task = self.received_task()
        run = self.preview(task)
        self.remote.calls.clear()
        data = self.payload(task, run)
        with patch.object(flow_timing, 'evaluate', wraps=flow_timing.evaluate) as evaluate, \
                CaptureQueriesContext(connection) as queries:
            result = self.save(task, run, data=data)
        self.assertEqual(evaluate.call_count, 1, '整次登记应只按最终业务事实计算一次任务进度')
        # Compare business SQL across databases, excluding transaction bookkeeping
        # whose savepoint count differs between PostgreSQL and SQLite.
        business_queries = [row for row in queries if row['sql'].lstrip().split()[0].upper()
                            not in {'SAVEPOINT', 'RELEASE', 'ROLLBACK', 'BEGIN', 'COMMIT'}]
        self.assertLess(len(business_queries), 1100, '不能随每张采购单重复读取整单进度')
        self.assertEqual(len(self.remote.calls), 1, '提交仍须读取一次仓储实时库存')
        self.assertEqual(PrePurchase.objects.count(), 10)
        self.assertFalse(PurchaseOrderLine.objects.exists())
        self.assertFalse(BusinessAction.objects.filter(action='edit_draft').exists())
        self.assertTrue(ProcurementNodePlan.objects.filter(
            object_type='procurementtask', object_id=task['id'], node_key='purchase',
            started_at__isnull=False, completed_at__isnull=True).exists())
        with patch.object(flow_timing, 'evaluate', wraps=flow_timing.evaluate) as evaluate:
            self.assertEqual(self.save(task, run, data=data), result)
        self.assertEqual(evaluate.call_count, 0, '重复提交不得重算或重复创建采购单')
        self.assertEqual(PrePurchase.objects.count(), 10)
        self.assertFalse(PurchaseOrderLine.objects.exists())

    def test_timing_failure_rolls_back_the_whole_save_and_retry_still_flushes(self):
        task = self.received_task()
        run = self.preview(task)
        data = self.payload(task, run)
        audits = BusinessAction.objects.count()
        with patch.object(flow_timing, 'evaluate', side_effect=RuntimeError('timing failed')):
            with self.assertRaisesMessage(RuntimeError, 'timing failed'):
                self.save(task, run, data=data)
        self.assertFalse(PurchaseOrderLine.objects.exists())
        self.assertFalse(TaskPreparationRegistration.objects.exists())
        self.assertEqual(BusinessAction.objects.count(), audits)
        self.assertEqual(self.task(task['id'])['version'], task['version'])
        with patch.object(flow_timing, 'evaluate', wraps=flow_timing.evaluate) as evaluate:
            self.save(task, run, data=data)
        self.assertEqual(evaluate.call_count, 1)
        self.assertEqual(TaskPreparationRegistration.objects.count(), 1)
