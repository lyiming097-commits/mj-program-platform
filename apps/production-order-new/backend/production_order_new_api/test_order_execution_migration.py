from importlib import import_module
from decimal import Decimal

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone


class OrderExecutionMigrationTests(TransactionTestCase):
    previous = [("production_order_new_api", "0053_rename_order_confirmation")]
    target = [("production_order_new_api", "0054_order_centric_execution")]

    def setUp(self):
        executor = MigrationExecutor(connection)
        executor.migrate(self.previous)
        self.old_apps = executor.loader.project_state(self.previous).apps

    def tearDown(self):
        # Always restore the current schema before the test runner flushes it.
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
        super().tearDown()

    def test_migration_backfills_unique_identity_preserving_finance_and_old_history(self):
        Order = self.old_apps.get_model("production_order_new_api", "SalesOrderRecord")
        Flow = self.old_apps.get_model("production_order_new_api", "OpportunityWorkflow")
        Contract = self.old_apps.get_model("production_order_new_api", "ContractRegister")
        Payment = self.old_apps.get_model("production_order_new_api", "SalesPaymentRecord")
        Allocation = self.old_apps.get_model("production_order_new_api", "SalesPaymentAllocation")
        first = Order.objects.create(order_no="OLD-1", crm_opportunity_id="OPP-1", locked_at=timezone.now(), contract_amount=100)
        second = Order.objects.create(order_no="OLD-2", crm_opportunity_id="OPP-2", contract_amount=200)
        Flow.objects.create(crm_opportunity_id="OPP-1", stage="shipment")
        Flow.objects.create(crm_opportunity_id="NO-ORDER", stage="formal_order")
        Contract.objects.create(contract_no="OLD-HT", order=first, amount=100)
        payment = Payment.objects.create(total_amount=30)
        Allocation.objects.create(payment=payment, order=first, amount=30)
        executor = MigrationExecutor(connection); executor.migrate(self.target)
        apps = executor.loader.project_state(self.target).apps
        Order = apps.get_model("production_order_new_api", "SalesOrderRecord")
        migrated = Order.objects.get(pk=first.pk)
        self.assertEqual(Order.objects.count(), 2)
        self.assertEqual(migrated.business_no, "DD-" + first.pk.hex[:20].upper())
        self.assertNotEqual(migrated.business_no, Order.objects.get(pk=second.pk).business_no)
        self.assertEqual(migrated.lifecycle, "confirmed")
        self.assertEqual(migrated.production_status, "pending")
        self.assertFalse(migrated.contract_register_mode)
        self.assertEqual(migrated.contract_amount, Decimal("100"))
        self.assertEqual(apps.get_model("production_order_new_api", "SalesPaymentAllocation").objects.get().amount, Decimal("30"))
        Flow = apps.get_model("production_order_new_api", "OpportunityWorkflow")
        self.assertEqual(Flow.objects.get(crm_opportunity_id="OPP-1").order_id, first.pk)
        self.assertIsNone(Flow.objects.get(crm_opportunity_id="NO-ORDER").order_id)
        self.assertEqual(Flow.objects.get(crm_opportunity_id="OPP-1").stage, "shipment")
        self.assertEqual(apps.get_model("production_order_new_api", "ContractRegister").objects.get().order_id, first.pk)

    def test_duplicate_preflight_reports_conflict_without_merging_or_deleting(self):
        Order = self.old_apps.get_model("production_order_new_api", "SalesOrderRecord")
        first = Order.objects.create(crm_opportunity_id="DUPLICATE")
        second = Order.objects.create(crm_opportunity_id="DUPLICATE")
        migration = import_module("production_order_new_api.migrations.0054_order_centric_execution")
        with connection.schema_editor() as editor:
            with self.assertRaisesRegex(RuntimeError, "DUPLICATE"):
                migration.preflight(self.old_apps, editor)
        self.assertEqual(Order.objects.filter(pk__in=[first.pk, second.pk]).count(), 2)
        # Test fixture cleanup only, never performed by the migration.
        second.crm_opportunity_id = "OTHER"; second.save()
