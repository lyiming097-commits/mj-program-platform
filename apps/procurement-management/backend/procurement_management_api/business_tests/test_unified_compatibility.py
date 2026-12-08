"""Upgrade compatibility and financial apportionment for mixed demand lines."""
from decimal import Decimal
from importlib import import_module
from types import SimpleNamespace
from uuid import uuid4

from django.apps import apps
from django.db import connection
from django.utils import timezone

from .base import ProcurementTests
from . import test_direct_purchase as direct
from ..demands.models import DemandLine, DemandDocument
from ..tasks.models import ProcurementTask, TaskProduct
from ..tasks.queries import source_state
from ..settings.models import ProcurementNodePlan
from ..purchases.models import PurchaseOrder, PurchaseAllocation
from ..settlement.services import qualified_amount
from ..warehouse.models import WarehouseFeedback


class UnifiedCompatibilityTests(ProcurementTests):
    approve = direct.DirectPurchaseTests.approve
    receive = direct.DirectPurchaseTests.receive
    flow = direct.DirectPurchaseTests.flow
    draft = direct.DirectPurchaseTests.draft
    purchase_command = direct.DirectPurchaseTests.purchase_command

    def test_backfill_uses_old_header_preserves_versions_dates_and_approval_source(self):
        body = self.demand_payload(executionMode="direct_purchase", submissionId=str(uuid4()), lines=[{
            "itemName": "旧辅料", "unit": "盒", "quantity": "10", "requestedDueDate": self.due}])
        document = self.api("post", "demands", body, status=201)["item"]
        task = ProcurementTask.objects.get(pk=document["taskIds"][0])
        old_source = source_state(task)
        source_version = DemandDocument.objects.get(pk=document["id"]).row_version
        version = task.row_version
        # The pre-upgrade table only knew the document mode; added columns start
        # at product/catalog defaults irrespective of the current catalog kind.
        DemandLine.objects.filter(document_id=document["id"]).update(execution_mode="product_flow", entry_source="catalog")
        TaskProduct.objects.filter(task=task).update(execution_mode="product_flow")
        original_product = self.demand()
        product_task = ProcurementTask.objects.get(pk=original_product["taskIds"][0])
        self.item.kind = "material"; self.item.save(update_fields=["kind"])
        at = timezone.now()
        ProcurementNodePlan.objects.filter(object_id=task.pk, node_key="quality", cycle_key="initial").update(
            node_key="purchase", standard_days=9, started_at=at, completed_at=at, rules_snapshot={"frozen": True})
        plan = ProcurementNodePlan.objects.get(object_id=task.pk, node_key="purchase", cycle_key="initial")
        fields = [field.attname for field in plan._meta.concrete_fields if field.name != "node_key"]
        before = {key: getattr(plan, key) for key in fields}
        migration = import_module("procurement_management_api.migrations.0063_unified_demand_lines")
        migration.backfill(apps, SimpleNamespace(connection=connection))
        migration.backfill(apps, SimpleNamespace(connection=connection))
        task.refresh_from_db(); plan.refresh_from_db()
        self.assertEqual(source_state(task), old_source)
        self.assertEqual(task.row_version, version)
        self.assertEqual(DemandDocument.objects.get(pk=document["id"]).row_version, source_version)
        self.assertEqual(task.products.get().execution_mode, "direct_purchase")
        self.assertEqual(DemandLine.objects.get(document_id=document["id"]).entry_source, "manual")
        self.assertEqual(product_task.products.get().execution_mode, "product_flow")
        self.assertEqual(plan.node_key, "direct_purchase")
        self.assertEqual({key: getattr(plan, key) for key in fields}, before)
        from ..tasks.flow_schedule import _duration_baseline
        days, _version = _duration_baseline(task, {("direct_purchase", "initial"): plan}, "initial")
        self.assertNotIn('direct_purchase', days)
        retire = import_module('procurement_management_api.migrations.0065_remove_auxiliary_flow_node')
        retire.retire_node(apps, SimpleNamespace(connection=connection))
        self.assertFalse(ProcurementNodePlan.objects.filter(pk=plan.pk).exists())
        self.receive(self.approve(document))

    def test_shared_contract_line_qualifies_auxiliary_once_and_keeps_product_legacy_ratio(self):
        body = self.demand_payload(submissionId=str(uuid4()), lines=[{
            "itemId": str(self.item.pk), "itemName": self.item.name, "unit": "件", "quantity": "10",
            "requestedDueDate": self.due, "executionMode": mode, "entrySource": "catalog"
        } for mode in ("direct_purchase", "product_flow")])
        document = self.api("post", "demands", body, status=201)["item"]
        task = self.receive(self.approve(document))
        order = PurchaseOrder.objects.get(pk=self.draft(task)["id"])
        line = order.lines.get()
        direct_allocation = order.allocations.get()
        direct_allocation.quantity = Decimal(5)
        direct_allocation.save(update_fields=["quantity"])
        PurchaseAllocation.objects.create(ledger=self.ledger, order=order, order_line=line,
            task_id=task["id"], task_product_id=task["products"][1]["id"],
            quantity=5, created_by_user_id="buyer")
        fact = WarehouseFeedback.objects.create(ledger=self.ledger, order_line=line, kind="purchase_receipt",
            source_app="warehouse-management", external_id="mixed-line", source_revision=1,
            received_quantity=10, inspected_quantity=10, qualified_quantity=4,
            status="completed", as_of=timezone.now(), created_by_user_id="test")
        order.header = {"qualifiedAmount": "25.00"}
        self.assertEqual(qualified_amount(order), Decimal("17.50"))  # 12.5 product + 5 actual auxiliary
        order.header = {"qualifiedAmount": "10.00"}
        self.assertEqual(qualified_amount(order), Decimal("10.00"))
        fact.is_current = False; fact.save(update_fields=["is_current"])
        WarehouseFeedback.objects.create(ledger=self.ledger, order_line=line, kind="purchase_receipt",
            source_app="warehouse-management", external_id="mixed-line", source_revision=2,
            received_quantity=10, inspected_quantity=10, qualified_quantity=8,
            source_snapshot={"postedQuantity": "10", "returnedPostedQuantity": "2"},
            status="completed", as_of=timezone.now(), created_by_user_id="test")
        order.header = {"qualifiedAmount": "25.00"}
        self.assertEqual(qualified_amount(order), Decimal("22.50"))  # returned units never counted twice
