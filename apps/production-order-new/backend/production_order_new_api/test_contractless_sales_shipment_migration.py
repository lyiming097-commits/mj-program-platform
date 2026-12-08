from datetime import date

from django.db import connection
from django.db.migrations.exceptions import IrreversibleError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class ContractlessSalesShipmentMigrationTests(TransactionTestCase):
    migrate_from = [("production_order_new_api", "0040_remove_order_customer_name_snapshots")]
    migrate_to = [("production_order_new_api", "0041_sales_shipment_parties_and_optional_order")]

    def setUp(self):
        super().setUp()
        MigrationExecutor(connection).migrate(self.migrate_to)

    def tearDown(self):
        # Restore the current schema, including migrations added after 0041,
        # so later tests can query all current models and readiness tables.
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
        super().tearDown()

    def test_reverse_requires_contractless_shipments_to_be_resolved_first(self):
        executor = MigrationExecutor(connection)
        apps = executor.loader.project_state(self.migrate_to).apps
        shipment_model = apps.get_model("production_order_new_api", "SalesShipmentRecord")
        shipment = shipment_model.objects.create(
            order=None,
            shipment_date=date(2026, 9, 10),
            customer_name="Contractless customer",
        )

        with self.assertRaisesMessage(
            IrreversibleError,
            "Cannot reverse shipment party storage while contractless shipments exist",
        ):
            MigrationExecutor(connection).migrate(self.migrate_from)

        shipment.delete()
        MigrationExecutor(connection).migrate(self.migrate_from)
        MigrationExecutor(connection).migrate(self.migrate_to)
