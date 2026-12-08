import csv
import io
from datetime import date
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import resolve

from .base import ProcurementMixin, PREFIX
from ..tasks.models import ProcurementTask, TaskProduct


class WorkbenchPaginationTests(ProcurementMixin, TestCase):
    def seed(self, count=65, offset=0):
        tasks = [ProcurementTask(ledger=self.ledger, number=f"PAGE-{i:03}", title="分页任务", owner_user_id="buyer", created_by_user_id="manager") for i in range(offset,offset+count)]
        ProcurementTask.objects.bulk_create(tasks)
        TaskProduct.objects.bulk_create([TaskProduct(ledger=self.ledger, task=task, line_no=line, item=self.item,
            item_code=f"CODE-{i:03}-{line}", item_name="=危险名称" if i == 0 else f"产品 {i}", unit="件", quantity="10.000100",
            required_date=date(2026, 12, 1), created_by_user_id="manager") for i, task in enumerate(tasks,start=offset) for line in [1, 2]])
        return tasks

    def query(self, **params):
        return self.api("post", "workbench/query", {"ledgerId": str(self.ledger.pk), **params})

    def test_legacy_device_flag_does_not_change_business_results(self):
        self.seed(2)
        expected = self.query(mode="workflow", workflowTab="all")
        legacy = self.query(mode="workflow", workflowTab="all", desktop=False)
        for key in ("items", "total", "productTotal", "tabs", "summary"):
            self.assertEqual(legacy[key], expected[key])

    def test_workflow_pages_orders_without_splitting_products_and_global_counts(self):
        self.seed()
        first, second = self.query(mode="workflow"), self.query(mode="workflow", page=2)
        self.assertEqual((first["total"], first["productTotal"], first["totalPages"]), (65, 130, 4))
        self.assertEqual(len(first["items"]), 40)
        self.assertEqual(len({r["taskId"] for r in first["items"]}), 20)
        self.assertFalse({r["taskId"] for r in first["items"]} & {r["taskId"] for r in second["items"]})
        self.assertEqual(next(t["count"] for t in first["tabs"] if t["id"] == "review"), 65)
        self.assertEqual(self.query(mode="workflow", page=99)["page"], 4)

    def test_progress_filter_sort_group_counts_and_exact_quantities(self):
        self.seed()
        view = {"id": "v", "rules": [{"field": "quantity", "op": "gte", "value": "10.000100"}], "groups": ["unit"], "sorts": [{"field": "code", "direction": "desc"}]}
        result = self.query(table={"views": [view]}, viewId="v", page=2)
        self.assertEqual((result["total"], len(result["items"]), result["viewCounts"]["v"]), (130, 20, 130))
        self.assertEqual(result["items"][0]["quantity"], "10.000100")
        self.assertEqual(next(iter(result["groupMeta"].values()))["count"], 130)
        filtered = self.query(table={"views": [{**view, "columnFilters": {"code": "CODE-064"}}]}, viewId="v")
        self.assertEqual(filtered["total"], 2)
        self.assertEqual(filtered["summary"]["total"], 130)

    def test_purchase_approval_count_is_global_scoped_and_counts_orders_once(self):
        from ..purchases.models import PurchaseOrder, PurchaseOrderLine, PurchaseAllocation

        task_id = self.demand()["taskIds"][0]
        product = TaskProduct.objects.get(task_id=task_id)
        order = PurchaseOrder.objects.create(ledger=self.ledger, number="COUNT-PENDING", status="pending",
            approver_user_id="manager", created_by_user_id="buyer")
        for line_no in [1, 2]:
            line = PurchaseOrderLine.objects.create(ledger=self.ledger, order=order, line_no=line_no,
                item=self.item, item_code=self.item.code, item_name=self.item.name, unit="件", quantity=1,
                created_by_user_id="buyer")
            PurchaseAllocation.objects.create(ledger=self.ledger, order=order, order_line=line,
                task_id=task_id, task_product=product, quantity=1, created_by_user_id="buyer")
        PurchaseOrder.objects.create(ledger=self.other, number="COUNT-OTHER", status="pending", created_by_user_id="buyer")
        for status in ["draft", "approved", "returned", "cancelled", "merged"]:
            PurchaseOrder.objects.create(ledger=self.ledger, number=f"COUNT-{status}", status=status, created_by_user_id="buyer")

        filtered = self.query(mode="workflow", q="no matching task", page=5)
        self.assertEqual(filtered["total"], 0)
        self.assertEqual(filtered["summary"]["purchasePending"], 1)
        self.assertEqual(self.api("post", "workbench/query", {})["summary"]["purchasePending"], 2)
        self.assertEqual(self.api("post", "workbench/query", {"ledgerId": str(self.other.pk)})["summary"]["purchasePending"], 1)
        self.assertEqual(self.api("post", "workbench/query", {}, user="sales")["summary"]["purchasePending"], 2)
        self.assertEqual(self.api("post", "workbench/query", {}, user="finance")["summary"]["purchasePending"], 2)
        order.status = "approved"
        order.save(update_fields=["status"])
        self.assertEqual(self.query()["summary"]["purchasePending"], 0)

    def test_candidates_are_global_and_list_reads_are_bounded_and_read_only(self):
        self.seed(2)
        with CaptureQueriesContext(connection) as small:
            self.query()
        self.seed(63,offset=2)
        with CaptureQueriesContext(connection) as large:
            self.query()
        self.assertLessEqual(len(large),len(small)+1)
        # Grow the authorized set without reusing document numbers.
        other = ProcurementTask.objects.create(ledger=self.other, number="PRIVATE", title="隔离", created_by_user_id="manager")
        TaskProduct.objects.create(ledger=self.other, task=other, line_no=1, item_name="另一账套产品", unit="套", quantity=1, created_by_user_id="manager")
        result = self.api("post", "workbench/filter-options", {"ledgerId": str(self.ledger.pk), "field": "code", "optionQuery": "064"})
        self.assertEqual(result["total"], 2)
        self.assertEqual(self.query()["total"], 130)
        self.api("post", "workbench/query", {}, user="outsider", status=403)
        self.assertFalse(any(q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE")) for q in small))
        self.assertLess(len(small), 25)

    def test_query_does_not_serialize_full_documents_or_bom_snapshots(self):
        self.demand()
        with patch("procurement_management_api.tasks.queries.task_detail", side_effect=AssertionError("full task detail")):
            result = self.query()
        self.assertEqual(len(result["items"]), 1)
        self.assertNotIn("sourceSnapshot", str(result))
        self.assertNotIn("bomSourceSnapshot", str(result))

    def test_export_includes_every_filtered_row_and_escapes_formulas(self):
        self.seed()
        request = self.factory.post(PREFIX + "workbench/export", {"ledgerId": str(self.ledger.pk), "columns": ["product", "quantity"]}, format="json")
        request.auth_user_id = request.auth_actor_user_id = "manager"
        match = resolve(request.path)
        response = match.func(request, **match.kwargs)
        self.assertEqual(response.status_code, 200)
        content = b"".join(response.streaming_content).decode("utf-8-sig")
        rows = list(csv.reader(io.StringIO(content)))
        self.assertEqual(len(rows), 131)
        self.assertTrue(rows[1][0].startswith("'="))

    def test_catalog_remote_search_and_selected_id_refill(self):
        result = self.api("get", "catalogs/items", {"q": self.item.code, "enabled": "true", "pageSize": 20})
        self.assertEqual(result["total"], 1)
        self.assertEqual(self.api("get", "catalogs/items", {"ids": str(self.item.pk)})["items"][0]["id"], str(self.item.pk))
        self.api("get", "catalogs/items", {"ids": "invalid"}, status=400)

    def test_empty_invalid_page_and_unrecognized_rules(self):
        result = self.query()
        self.assertEqual((result["items"], result["total"], result["page"]), ([], 0, 1))
        self.api("post", "workbench/query", {"page": 0}, status=400)
        self.api("post", "workbench/query", {"table": {"views": [{"rules": [{"field": "secret", "op": "eq"}]}]}}, status=400)

    def test_partial_receipts_roles_and_scoped_detail_lists(self):
        from ..tasks.models import TaskAssignment
        from django.utils import timezone
        tasks=self.seed(2)
        task=tasks[0]
        task.status="partially_received"
        task.received_at=timezone.now()
        task.save()
        for index,product in enumerate(task.products.all()):
            TaskAssignment.objects.create(ledger=self.ledger,task=task,task_product=product,
                purchaser_user_id="buyer",purchaser_name="buyer",received_at=timezone.now() if index==0 else None,
                created_by_user_id="manager")
        rows=self.query()["items"]
        values=[row["production"] for row in rows if row["taskId"]==str(task.pk)]
        self.assertEqual(values,["无需生产","待接收"])
        pending=self.query(mode="workflow",workflowTab="pending")
        self.assertEqual(pending["total"],1)
        self.assertTrue(all(row["task"]["canReceive"] for row in pending["items"]))
        own=self.api("post","workbench/query",{"mode":"workflow","workflowTab":"pending"},user="buyer")
        self.assertTrue(own["items"][0]["task"]["canReceive"])
        for user in ["sales","handler","finance"]:
            self.assertEqual(self.api("post","workbench/query",{},user=user)["total"], self.api("post","workbench/query",{})["total"])
        for path in ["purchases","production-tasks","bom-runs"]:
            self.api("get",path,{"taskId":"invalid"},status=400)
            self.assertEqual(self.api("get",path,{"taskId":str(task.pk)})["items"],[])

    def test_real_receipts_match_execution_completion_with_bounded_queries(self):
        from django.utils import timezone
        from uuid import uuid4
        from ..bom.models import BomRun,BomRunLine,MaterialDisposition
        from ..purchases.models import PurchaseAllocation,PurchaseOrderLine
        from ..warehouse.models import WarehouseFeedback
        from ..tasks.read_model import prepare_task_page
        from ..tasks.flow_progress import product_completion
        tasks=self.seed(4)
        for index,task in enumerate(tasks):
            task.received_at=timezone.now()
            task.status="running"
            task.save()
            product=task.products.first()
            run=BomRun.objects.create(ledger=self.ledger,task_product=product,run_no=1,product_quantity=product.quantity,
                source_signature=str(uuid4()),confirmed_at=timezone.now(),created_by_user_id="manager")
            line=BomRunLine.objects.create(ledger=self.ledger,run=run,line_no=1,item_name="材料",unit="件",quantity=10,
                source_type="buy",suggested_action="purchase",created_by_user_id="manager")
            d=MaterialDisposition.objects.create(ledger=self.ledger,bom_run_line=line,source_key=str(uuid4()),
                action="purchase",quantity=10,created_by_user_id="manager")
            order=self.purchase()
            PurchaseOrderLine.objects.filter(pk=order["lines"][0]["id"]).update(disposition=d)
            PurchaseAllocation.objects.create(ledger=self.ledger,order_id=order["id"],order_line_id=order["lines"][0]["id"],
                task=task,task_product=product,disposition=d,quantity=10,created_by_user_id="manager")
            WarehouseFeedback.objects.create(ledger=self.ledger,order_line_id=order["lines"][0]["id"],
                source_app="warehouse-management",external_id=str(uuid4()),source_revision=1,is_current=True,
                received_quantity=7,inspected_quantity=6,qualified_quantity=5,as_of=timezone.now(),created_by_user_id="manager")
        with CaptureQueriesContext(connection) as captured:
            result=self.query(mode="workflow")
        self.assertLessEqual(len(captured),25)
        self.assertEqual(result["items"][0]["arrival"],"部分到货")
        self.assertEqual(result["items"][0]["materialQuality"],"待检验")
        self.assertEqual(self.api("get","purchases",{"taskId":str(tasks[0].pk)})["total"],1)
        self.assertEqual(self.api("get","purchases",{"taskId":str(tasks[0].pk)},user="sales")["total"],1)
        self.assertEqual(self.api("get","bom-runs",{"taskProductId":str(tasks[0].products.first().pk)})["total"],1)
        tasks=list(ProcurementTask.objects.filter(pk__in=[task.pk for task in tasks]))
        prepare_task_page(tasks)
        facts={str(p.pk):sum(product_completion(p)["ratios"].values()) for task in tasks for p in task.products.all()}
        # Nine applicable nodes: external products bypass assembly rather than
        # counting it as actual completed work. Pending has already completed.
        for row in result["items"]:
            self.assertEqual(row["executionPercent"],int(float(facts[row["productId"]])*100/9+.5))

    def test_compact_settings_excludes_material_directory_without_changing_values(self):
        full=self.api("get",f"settings/business?ledgerId={self.ledger.pk}")
        compact=self.api("get",f"settings/business?ledgerId={self.ledger.pk}&projection=context")
        self.assertEqual(compact["item"],full["item"])
        self.assertNotIn("catalog",compact)
        self.assertNotIn("directories",compact)

    def test_unknown_fields_malformed_rules_and_formula_headers_are_safe(self):
        for table in [{"views":[{"id":{},"rules":[]}]},{"labels":[]},
                      {"views":[{"rules":[{"field":[],"op":"eq"}]}]},
                      {"views":[{"sorts":[{"field":[],"direction":"asc"}]}]}]:
            self.api("post","workbench/query",{"table":table},status=400)
        self.api("post","workbench/filter-options",{},status=400)
