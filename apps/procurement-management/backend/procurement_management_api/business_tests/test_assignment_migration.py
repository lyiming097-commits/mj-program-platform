"""Upgrade preserves the old classification and its business configuration."""
from unittest import skipUnless

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


@skipUnless(connection.vendor == "postgresql", "requires PostgreSQL migration validation")
class AssignmentCategoryMigrationTests(TransactionTestCase):
    def test_upgrade_marks_old_sources_as_level_two_without_reassigning(self):
        before = [("procurement_management_api", "0077_shared_supplier_materials")]
        after = [("procurement_management_api", "0078_assignment_category_level")]
        executor = MigrationExecutor(connection)
        executor.migrate(before)
        try:
            apps = executor.loader.project_state(before).apps
            Series = apps.get_model("procurement_management_api", "ProductSeries")
            Settings = apps.get_model("procurement_management_api", "GlobalProcurementSettings")
            Catalog = apps.get_model("procurement_management_api", "CatalogProduct")
            parent = Series.objects.create(source_category_id=2, code="PA-CATEGORY-2", name="原二级分类",
                default_purchaser_user_id="buyer", created_by_user_id="test")
            manual = Series.objects.create(code="MANUAL", name="手工系列", created_by_user_id="test")
            catalog = Catalog.objects.create(series=parent, name="原产品", created_by_user_id="test")
            data = {"productRules": {"seriesPurchasers": [{"seriesId": str(parent.pk), "userId": "buyer"}]}}
            settings, _ = Settings.objects.update_or_create(key="global", defaults={"data": data, "row_version": 7, "created_by_user_id": "test"})
            executor = MigrationExecutor(connection)
            executor.migrate(after)
            upgraded = executor.loader.project_state(after).apps
            Series = upgraded.get_model("procurement_management_api", "ProductSeries")
            self.assertEqual(Series.objects.get(pk=parent.pk).source_category_level, 2)
            self.assertIsNone(Series.objects.get(pk=manual.pk).source_category_level)
            self.assertEqual(Series.objects.get(pk=parent.pk).default_purchaser_user_id, "buyer")
            self.assertEqual(upgraded.get_model("procurement_management_api", "CatalogProduct").objects.get(pk=catalog.pk).series_id, parent.pk)
            saved = upgraded.get_model("procurement_management_api", "GlobalProcurementSettings").objects.get(pk=settings.pk)
            self.assertEqual((saved.data, saved.row_version), (data, 7))
        finally:
            MigrationExecutor(connection).migrate(after)
