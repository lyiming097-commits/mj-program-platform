from django.core.management.base import CommandError
from django.test import override_settings

from ..catalogs.models import ProductSeries
from ..development_data.repair_catalogs import repair_purchaser_defaults
from ..development_data.sample_categories import sample_category_rule
from ..settings.models import GlobalProcurementSettings
from ..settings.resolver import purchaser_for
from .base import ProcurementTests


class DevelopmentCategoryRulesTests(ProcurementTests):
    @override_settings(DEBUG=True)
    def test_sample_repair_is_repeatable_and_resolves_without_retired_rules(self):
        series = ProductSeries.objects.create(code="DEV-CATEGORY", name="开发模拟分类",
            default_purchaser_user_id="buyer2", created_by_user_id="development-test")
        repair_purchaser_defaults([series], {})
        first = GlobalProcurementSettings.objects.get()
        version, data = first.row_version, first.data
        repair_purchaser_defaults([series], {})
        current = GlobalProcurementSettings.objects.get()
        self.assertEqual((current.row_version, current.data), (version, data))
        self.assertNotIn("seriesPurchasers", current.data["productRules"])
        self.assertEqual(purchaser_for(self.ledger.pk, series.pk), "buyer2")
        pending = self.task(self.demand(lines=[dict(itemId=str(self.item.pk), itemName=self.item.name,
            unit="件", quantity="1")])["taskIds"][0])
        self.assertEqual(pending["intakeSeries"][0]["defaultPurchaserUserId"], "buyer")

    @override_settings(DEBUG=False)
    def test_simulated_categories_cannot_be_created_in_production(self):
        series = ProductSeries.objects.create(code="NO-SIMULATION", name="不可模拟", created_by_user_id="test")
        with self.assertRaises(CommandError):
            sample_category_rule(series, "buyer")
        series.refresh_from_db()
        self.assertIsNone(series.source_category_id)
