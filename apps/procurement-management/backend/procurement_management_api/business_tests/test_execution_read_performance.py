"""Exercise the full detail endpoint, including draft assembly material checks."""
from unittest.mock import patch
from uuid import uuid4
from django.db import connection
from django.test.utils import CaptureQueriesContext

from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from ..bom.models import BomRunLine, MaterialDisposition
from ..workshops.models import Workshop
from ..production.models import ProductionLine, ProductionOrder
from ..tasks.models import ProcurementTask


class ExecutionReadPerformanceTests(WorkshopFixtures, ProcurementTests):
    def test_related_production_orders_share_the_products_feeding_candidates(self):
        order, product = self.source()
        run = product.bom_runs.get()
        for index in range(2, 4):
            material = BomRunLine.objects.create(
                ledger=self.ledger, run=run, line_no=index, source_level_path=str(index),
                item=self.item, item_code=self.item.code, item_name=self.item.name,
                unit="件", quantity=10, source_type="make", suggested_action="production",
                created_by_user_id="manager",
            )
            disposition = MaterialDisposition.objects.create(
                ledger=self.ledger, bom_run_line=material, source_key=str(uuid4()),
                action="production", quantity=10, created_by_user_id="manager",
            )
            extra = ProductionOrder.objects.create(
                ledger=self.ledger, disposition=disposition, task=product.task,
                number=str(uuid4()), required_date=self.due, created_by_user_id="manager",
            )
            ProductionLine.objects.create(
                ledger=self.ledger, order=extra, item=self.item, item_name=self.item.name,
                unit="件", quantity=10, created_by_user_id="manager",
            )
        from ..workshops import feeding_services
        with patch.object(feeding_services, "candidates", wraps=feeding_services.candidates) as candidates:
            page = self.api("get", f"production-tasks?taskId={product.task_id}&pageSize=100")["items"]
        self.assertEqual(candidates.call_count, 1, "同产品同拆分的领料候选每页只计算一次")
        self.assertEqual(len(page), 3)
        for row in page:
            self.assertEqual(row, self.api("get", f"production-tasks/{row['id']}")["item"])

    def test_detail_does_not_repeat_policy_and_node_access_queries(self):
        task = self.received_task()
        with CaptureQueriesContext(connection) as captured:
            detail = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]
        queries = [row["sql"] for row in captured]
        self.assertEqual(len(detail["taskFlow"]["nodes"]), 11)
        settings = [sql for sql in queries if 'FROM "procurement_global_settings"' in sql]
        self.assertEqual(len(settings), 1, "同一次详情读取只需读取一次公共设置")
        for table in ["task_assignments", "task_archives"]:
            repeated = [sql for sql in queries if sql.startswith("SELECT 1 AS") and f'FROM "{table}"' in sql]
            self.assertLessEqual(len(repeated), 1, f"不能为每个节点重复查询 {table}")
        plans = [sql for sql in queries if 'FROM "procurement_node_plans"' in sql]
        self.assertLessEqual(len(plans), 1, "节点时效应批量读取本任务的计划")

    def test_assembly_material_reads_do_not_join_the_full_bom_snapshot_per_line(self):
        self.setup_workshops()
        _order, product = self.source()
        run = product.bom_runs.get()
        snapshot = {"original": "bom-source-" * 2000}
        run.bom_source_snapshot = snapshot
        run.save(update_fields=["bom_source_snapshot"])
        root = run.lines.get()
        for index in range(2, 10):
            BomRunLine.objects.create(
                ledger=self.ledger, run=run, parent_line=root, line_no=index,
                source_level_path=f"1.{index}", item=self.item, item_code=self.item.code,
                item_name=f"装配材料 {index}", unit="件", quantity=10,
                source_type="buy", suggested_action="purchase", created_by_user_id="manager",
            )
        task = product.task
        task.refresh_from_db()
        group = Workshop.objects.get(ledger=self.ledger, code="assembly").resources.first()
        self.api("post", "assembly/sheets", {
            **self.cmd(task), "taskId": str(task.pk), "documentDate": self.due,
            "taskType": "standard", "purposes": ["订单生产"], "contractName": task.title,
            "orderNumber": task.number, "groupId": str(group.pk),
            "leaderUserId": "production", "compilerUserId": "manager",
            "lines": [{"taskProductId": str(product.pk), "quantity": "10", "dueDate": self.due}],
        }, status=200)
        with CaptureQueriesContext(connection) as captured:
            detail = self.api("get", f"tasks/{task.pk}/execution-detail")["item"]
        repeated = [row["sql"] for row in captured if 'JOIN "bom_runs"' in row["sql"]
                    and '"bom_source_snapshot"' in row["sql"].split(" FROM ")[0]]
        self.assertEqual(len(repeated), 0, "材料联表不应为每行重复读取整份 BOM 原始快照")
        self.assertEqual(detail["bomRuns"][0]["bomSourceSnapshot"], snapshot)
        sheet = detail["taskFlow"]["assemblySheets"][0]
        self.assertFalse(sheet["materialAvailability"]["canIssue"])
        self.assertTrue(sheet["feedingMaterials"], "仍须提供装配的完整缺料信息")
        from ..tasks.execution_detail import build_execution_detail
        self.assertEqual(detail, build_execution_detail(
            ProcurementTask.objects.get(pk=task.pk), self.ctx()),
            "批量准备后的执行详情必须与独立新读取的全部字段一致")

    def test_node_access_is_fresh_for_each_reader_and_after_archive(self):
        task = self.received_task()
        self.api("get", f"tasks/{task['id']}/execution-detail", user="finance")
        from django.utils import timezone
        ProcurementTask.objects.filter(pk=task["id"]).update(delivered_at=timezone.now())
        for user in ["manager", "buyer", "finance", "sales"]:
            with self.subTest(user=user):
                from ..tasks.execution_detail import build_execution_detail
                actual = self.api("get", f"tasks/{task['id']}/execution-detail", user=user)["item"]
                expected = build_execution_detail(ProcurementTask.objects.get(pk=task["id"]), self.ctx(user))
                self.assertEqual(actual, expected)
        from ..tasks.models import TaskArchive
        TaskArchive.objects.create(
            ledger=self.ledger, task_id=task["id"], status="completed",
            archived_at=timezone.now(), created_by_user_id="manager",
        )
        refreshed = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]
        for node in refreshed["nodes"] + refreshed["taskFlow"]["nodes"]:
            self.assertFalse(node["capabilities"]["canEdit"])
            self.assertFalse(node["capabilities"]["canComment"])
