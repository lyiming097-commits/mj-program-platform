from copy import deepcopy
from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.db import connection, transaction

from ..audit.models import BusinessAction
from ..catalogs.models import ProductSeries
from ..settings.models import GlobalProcurementSettings
from .base import ProcurementTests


class RemoveSeriesRulesTests(ProcurementTests):
    def migrate_rules(self):
        migration = import_module("procurement_management_api.migrations.0086_remove_series_purchaser_rules")
        migration.remove_series_rules(apps, SimpleNamespace(connection=connection))

    def seed_legacy(self):
        row = GlobalProcurementSettings.objects.get()
        row.data["productRules"]["seriesPurchasers"] = [{"seriesId": str(self.item.series_id), "userId": "buyer"}]
        row.save()
        return row

    def test_cleanup_is_idempotent_versioned_and_preserves_frozen_business(self):
        task = self.approved_task()
        row = self.seed_legacy()
        before = deepcopy(row.data)
        version = row.row_version
        self.migrate_rules()
        row.refresh_from_db()
        before["productRules"].pop("seriesPurchasers")
        self.assertEqual(row.data, before)
        self.assertEqual(row.row_version, version + 1)
        self.assertFalse(ProductSeries.objects.exclude(default_purchaser_user_id="").exists())
        self.assertEqual(self.task(task["id"])["assignments"], task["assignments"])
        self.assertEqual(self.task(task["id"])["reviews"], task["reviews"])
        audit = BusinessAction.objects.get(action="series_purchaser_rules_removed")
        self.assertEqual(audit.detail["removedRules"], 1)
        self.migrate_rules()
        row.refresh_from_db()
        self.assertEqual(row.row_version, version + 1)
        self.assertEqual(BusinessAction.objects.filter(action="series_purchaser_rules_removed").count(), 1)
        self.api("put", "settings/global", {"expectedVersion": version, "data": row.data}, status=409)

    def test_cleanup_rolls_back_settings_defaults_and_audit_together(self):
        row = self.seed_legacy()
        before = deepcopy(row.data)
        with self.assertRaisesRegex(RuntimeError, "rollback"):
            with transaction.atomic():
                self.migrate_rules()
                raise RuntimeError("rollback")
        row.refresh_from_db()
        self.assertEqual(row.data, before)
        self.assertTrue(ProductSeries.objects.exclude(default_purchaser_user_id="").exists())
        self.assertFalse(BusinessAction.objects.filter(action="series_purchaser_rules_removed").exists())
