"""Exercise legacy schema recovery on isolated PostgreSQL schemas, never public."""

from contextlib import contextmanager
from io import StringIO
from unittest import skipUnless
from uuid import uuid4

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.recorder import MigrationRecorder
from django.test import TransactionTestCase
from django.utils import timezone


APP = "procurement_management_api"
BASE = "0002_attachment_bomdefinition_catalogproduct_ledger_and_more"
INTEGRITY = "0003_postgresql_integrity"
REPAIR = "0004_repair_legacy_schema"
COMMAND = "repair_procurement_schema"


@skipUnless(connection.vendor == "postgresql", "Requires isolated PostgreSQL")
class MigrationRepairTests(TransactionTestCase):
    @contextmanager
    def legacy_schema(self, *, integrity_applied=False):
        schema = f"procurement_repair_{uuid4().hex}"
        quote = connection.ops.quote_name
        with connection.cursor() as cursor:
            cursor.execute("SHOW search_path")
            previous_path = cursor.fetchone()[0]
            cursor.execute(f"CREATE SCHEMA {quote(schema)}")
            cursor.execute("SELECT set_config('search_path', %s, false)", [schema])
        try:
            target = INTEGRITY if integrity_applied else BASE
            executor = MigrationExecutor(connection)
            executor.migrate([(APP, target)])
            yield executor.loader.project_state([(APP, target)]).apps
        finally:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT set_config('search_path', %s, false)", [previous_path]
                )
                cursor.execute(f"DROP SCHEMA {quote(schema)} CASCADE")

    def seed(self, apps, *, duplicate=False):
        def create(model_name, **values):
            return apps.get_model(APP, model_name).objects.create(**values)

        create("AppConfigurationRevision", key="legacy-preservation", revision=7)
        create(
            "AppPermissionRule", permission="admin", scope_type="employee",
            target_id="legacy-admin",
        )
        ledger = create(
            "Ledger", code="LEGACY", name="旧账套", subject_id="17",
            created_by_user_id="legacy",
        )
        item = create(
            "Item", code="LEGACY", name="旧物料", unit="件", kind="finished",
            default_supply="buy", created_by_user_id="legacy",
        )
        record = {"ledger": ledger, "created_by_user_id": "legacy"}
        task = create("ProcurementTask", number="OLD-1", title="保留的任务", **record)
        product = create(
            "TaskProduct", task=task, line_no=1, item=item, item_name=item.name,
            item_code=item.code, unit=item.unit, quantity=2, **record,
        )
        for number in range(1, 3 if duplicate else 2):
            run = create(
                "BomRun", task_product=product, run_no=number,
                source_signature="legacy", product_quantity=2, **record,
            )
            line = create(
                "BomRunLine", run=run, line_no=1, source_type="direct",
                suggested_action="purchase", item=item, item_code=item.code,
                item_name=item.name, unit=item.unit, quantity=2, **record,
            )
            create(
                "MaterialDisposition", bom_run_line=line, action="purchase",
                quantity=2, source_key=f"old-key-{number}", **record,
            )
        document = create(
            "DemandDocument", number="OLD-1", kind="internal", title="保留的需求",
            document_date=timezone.localdate(), requester_user_id="legacy",
            requested_due_date=timezone.localdate(), **record,
        )
        create(
            "DemandLine", document=document, line_no=1, item=item,
            item_name=item.name, unit=item.unit, quantity=2, **record,
        )

    def introduce_legacy_drift(self):
        with connection.cursor() as cursor:
            for table, column in [
                ("demand_lines", "is_custom"),
                ("demand_lines", "custom_requirements"),
                ("material_dispositions", "source_key"),
                ("warehouse_feedbacks", "kind"),
                ("warehouse_feedbacks", "production_line_id"),
                ("warehouse_feedbacks", "task_id"),
            ]:
                cursor.execute(f"ALTER TABLE {table} DROP COLUMN {column} CASCADE")
            cursor.execute(
                "ALTER TABLE material_dispositions ADD CONSTRAINT "
                "disposition_source_action_unique UNIQUE (bom_run_line_id, action)"
            )

    def columns(self, table):
        with connection.cursor() as cursor:
            return {
                column.name for column in
                connection.introspection.get_table_description(cursor, table)
            }

    def assert_repaired(self, apps):
        self.assertTrue(
            {"is_custom", "custom_requirements"} <= self.columns("demand_lines")
        )
        self.assertTrue(
            {"kind", "production_line_id", "task_id"}
            <= self.columns("warehouse_feedbacks")
        )
        with connection.cursor() as cursor:
            constraints = connection.introspection.get_constraints(
                cursor, "warehouse_feedbacks"
            )
            dispositions = connection.introspection.get_constraints(
                cursor, "material_dispositions"
            )
        self.assertTrue(
            {
                "warehouse_production_version", "warehouse_task_version",
                "warehouse_production_current", "warehouse_task_current",
                "warehouse_target_valid", "pm_composite_fk_00", "pm_composite_fk_01",
            } <= constraints.keys()
        )
        self.assertEqual(
            dispositions["disposition_source_action_unique"]["columns"],
            ["source_key", "action"],
        )
        revision = apps.get_model(APP, "AppConfigurationRevision").objects.get(
            key="legacy-preservation"
        )
        self.assertEqual(revision.revision, 7)
        rule = apps.get_model(APP, "AppPermissionRule").objects.get()
        self.assertEqual(rule.target_id, "legacy-admin")
        demand = apps.get_model(APP, "DemandLine").objects.get()
        self.assertEqual(demand.quantity, 2)
        self.assertEqual(demand.custom_requirements, {})
        disposition = apps.get_model(APP, "MaterialDisposition").objects.get()
        from ..bom.disposition_services import disposition_source

        self.assertEqual(
            disposition.source_key, disposition_source(disposition.bom_run_line)
        )
        self.assertEqual(disposition.quantity, 2)

    def test_recovery_before_pending_integrity_migration_preserves_data(self):
        with self.legacy_schema() as apps:
            self.seed(apps)
            self.introduce_legacy_drift()
            preview = StringIO()
            call_command(COMMAND, stdout=preview)
            self.assertIn("source_key", preview.getvalue())
            self.assertNotIn("source_key", self.columns("material_dispositions"))
            call_command(COMMAND, apply=True, stdout=StringIO())
            call_command(COMMAND, apply=True, stdout=StringIO())
            self.assertNotIn(
                (APP, INTEGRITY), MigrationRecorder(connection).applied_migrations()
            )
            MigrationExecutor(connection).migrate([(APP, REPAIR)])
            self.assert_repaired(apps)

    def test_forward_migration_repairs_already_applied_integrity_schema(self):
        with self.legacy_schema(integrity_applied=True) as apps:
            self.seed(apps)
            self.introduce_legacy_drift()
            MigrationExecutor(connection).migrate([(APP, REPAIR)])
            self.assert_repaired(apps)

    def test_ambiguous_dispositions_roll_back_without_removing_data(self):
        with self.legacy_schema() as apps:
            self.seed(apps, duplicate=True)
            self.introduce_legacy_drift()
            with self.assertRaisesMessage(CommandError, "重复"):
                call_command(COMMAND, apply=True, stdout=StringIO())
            self.assertNotIn("source_key", self.columns("material_dispositions"))
            self.assertNotIn("is_custom", self.columns("demand_lines"))
            with connection.cursor() as cursor:
                cursor.execute("SELECT count(*), sum(quantity) FROM material_dispositions")
                self.assertEqual(cursor.fetchone(), (2, 4))
