"""Regression coverage for finance CRM scoping and in-place schema repair."""

from __future__ import annotations

import importlib
import json
from decimal import Decimal
from unittest.mock import patch

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import RequestFactory, TestCase, TransactionTestCase
from django.utils import timezone

from .api.finance import finance_tasks
from .models import (
    AppConfigurationRevision,
    AppPermissionRule,
    FinanceTask,
    FinanceTaskItem,
    OrderProduct,
    ProductionOrder,
    SalesOrderLine,
    SalesOrderRecord,
)
from .views import health_ready


class FinanceStatisticsRegressionTests(TestCase):
    """Legacy order-linked finance tasks remain visible after CRM handoff."""

    @staticmethod
    def _request(path: str):
        request = RequestFactory().get(path)
        request.auth_user_id = "finance-stats-regression"
        request.auth_user_name = "财务统计回归"
        request.auth_actor_user_id = "finance-stats-regression"
        request.auth_actor_name = "财务统计回归"
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = True
        return request

    def test_order_linked_legacy_task_uses_items_for_crm_statistics(self):
        order = ProductionOrder.objects.create(
            order_no="FIN-CRM-STATS-001",
            title="历史财务统计订单",
            customer="CRM统计客户",
            crm_customer_id="CRM-STATS-LEGACY",
            crm_customer_snapshot={"id": "CRM-STATS-LEGACY", "name": "CRM统计客户"},
            order_type=ProductionOrder.TYPE_EXTERNAL,
            stage=ProductionOrder.STAGE_RUNNING,
            current_step=ProductionOrder.STEP_INVOICE,
            sales="统计销售",
            owner="统计经办",
            total_amount=Decimal("100"),
        )
        product = OrderProduct.objects.create(
            product_no="FIN-CRM-STATS-P-001",
            order=order,
            name="历史统计产品",
            quantity=Decimal("1"),
            unit="件",
            unit_price=Decimal("100"),
        )
        # Simulate a row written before task-level CRM columns were added.
        task = FinanceTask.objects.create(
            task_no="INV-FIN-CRM-STATS-001",
            kind="invoice",
            customer=order.customer,
            crm_customer_id="",
            amount=Decimal("100"),
            invoice_attribute="材料费",
            requested_at=timezone.now(),
            requested_by="历史财务统计",
        )
        FinanceTaskItem.objects.create(
            task=task,
            order=order,
            product=product,
            amount=Decimal("100"),
            completed_amount=Decimal("0"),
        )

        response = finance_tasks(self._request(
            "/api/production-order-new/finance/invoice/tasks?crmCustomerId=CRM-STATS-LEGACY",
        ), "invoice")

        self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
        payload = json.loads(response.content)
        self.assertEqual([item["taskNo"] for item in payload["items"]], [task.task_no])
        self.assertEqual(payload["total"], 1)
        self.assertEqual(payload["statistics"]["taskCount"], 1)
        self.assertEqual(payload["statistics"]["requestedAmount"], 100.0)


class ControlTableRepairMigrationTests(TransactionTestCase):
    """The repair migration recreates tables while preserving existing ones."""

    def test_missing_control_tables_are_recreated_idempotently(self):
        migration = importlib.import_module(
            "production_order_new_api.migrations.0030_repair_control_tables",
        )
        models = (AppPermissionRule, AppConfigurationRevision)
        table_names = {model._meta.db_table for model in models}
        existing = set(connection.introspection.table_names())

        with connection.schema_editor() as schema_editor:
            for model in reversed(models):
                if model._meta.db_table in existing:
                    schema_editor.delete_model(model)

        try:
            historical_apps = MigrationExecutor(connection).loader.project_state(
                ("production_order_new_api", "0029_normalize_default_split_mode"),
            ).apps
            with connection.schema_editor() as schema_editor:
                migration.ensure_control_tables(historical_apps, schema_editor)

            self.assertTrue(table_names.issubset(set(connection.introspection.table_names())))

            # A second invocation must not attempt to recreate or alter either
            # table, which is required when a deployment is retried.
            with connection.schema_editor() as schema_editor:
                migration.ensure_control_tables(historical_apps, schema_editor)

            AppConfigurationRevision.objects.create(key="permissions", revision=1)
            AppPermissionRule.objects.create(
                permission=AppPermissionRule.PERMISSION_ADMIN,
                scope_type=AppPermissionRule.SCOPE_EMPLOYEE,
                target_id="repair-user",
                target_name="迁移回归用户",
            )
            self.assertEqual(AppConfigurationRevision.objects.count(), 1)
            self.assertEqual(AppPermissionRule.objects.count(), 1)
        finally:
            # Leave the test database in the migrated shape for TransactionTest
            # Case's flush/teardown and for any following test class.
            existing = set(connection.introspection.table_names())
            with connection.schema_editor() as schema_editor:
                for model in models:
                    if model._meta.db_table not in existing:
                        schema_editor.create_model(model)

    def test_readiness_reports_missing_control_tables_instead_of_healthy(self):
        missing_table = AppPermissionRule._meta.db_table
        original_tables = connection.introspection.table_names
        with patch.object(
            connection.introspection,
            "table_names",
            side_effect=lambda: [
                table for table in original_tables() if table != missing_table
            ],
        ):
            response = health_ready(RequestFactory().get("/api/production-order-new/health/ready"))
        self.assertEqual(response.status_code, 503)
        payload = json.loads(response.content)
        self.assertEqual(payload["code"], "DATABASE_SCHEMA_UNAVAILABLE")
        self.assertEqual(payload["missingTables"], [missing_table])

    def test_readiness_reports_missing_canonical_sales_tables(self):
        missing_tables = {
            SalesOrderRecord._meta.db_table,
            SalesOrderLine._meta.db_table,
        }
        original_tables = connection.introspection.table_names
        with patch.object(
            connection.introspection,
            "table_names",
            side_effect=lambda: [
                table for table in original_tables() if table not in missing_tables
            ],
        ):
            response = health_ready(RequestFactory().get("/api/production-order-new/health/ready"))
        self.assertEqual(response.status_code, 503)
        payload = json.loads(response.content)
        self.assertEqual(payload["code"], "DATABASE_SCHEMA_UNAVAILABLE")
        self.assertEqual(payload["missingTables"], sorted(missing_tables))
