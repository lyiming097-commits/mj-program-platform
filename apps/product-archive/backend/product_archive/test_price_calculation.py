from django.test import TestCase
from unittest.mock import patch

from . import views
from .price_calculation import calculate_product_auto_prices
from .price_compatibility import canonical_legacy_prices
from .price_modifications import price_revision
from .price_releases import _snapshot, _visible_product


class ProductPriceCalculationTests(TestCase):
    def test_cooperative_bom_at_coefficient_one_is_exact_and_other_domains_keep_rounding(self):
        for amount, rounded, a1 in (("1234.56", 1300, 1400), ("18250.00", 19000, 20000)):
            with self.subTest(amount=amount):
                source = {"bomPrice": amount, "a0Factor": "1.00", "a1Factor": "0.93", "a0Auto": 999999}
                prices = calculate_product_auto_prices(source, product_domain="合作设备")
                self.assertEqual(prices["a0Auto"], float(amount))
                self.assertEqual(prices["a1Auto"], a1)
                for domain in ("", "自制设备", "线材"):
                    self.assertEqual(calculate_product_auto_prices(source, product_domain=domain)["a0Auto"], rounded)
                source["a0Base"] = "777.77"
                self.assertEqual(calculate_product_auto_prices(source, product_domain="合作设备")["a0Auto"], float(amount))
                self.assertEqual(calculate_product_auto_prices(source, product_domain="自制设备")["a0Auto"], rounded)

    def test_cooperative_bom_respects_explicit_coefficients_and_empty_bom_has_no_fallback(self):
        for factor, expected in (("0.60", 2100), ("0.90", 1400), (0, ""), (None, ""), ("", "")):
            with self.subTest(factor=factor):
                prices = calculate_product_auto_prices({"bomPrice": "1234.56", "a0Base": 18250,
                                                        "a0Factor": factor}, product_domain="合作设备")
                self.assertEqual(prices["a0Auto"], expected)
        self.assertEqual(calculate_product_auto_prices({"bomPrice": 1234.56, "a0Base": 18250}, product_domain="合作设备")["a0Auto"], "")
        for empty in (None, "", "  ", True, "NaN", "invalid"):
            with self.subTest(bom=empty):
                prices = calculate_product_auto_prices({"bomPrice": empty, "a0Base": "18250.00",
                    "a0Factor": 0, "a1Factor": "0.93"}, product_domain="合作设备")
                self.assertEqual(prices["a0Auto"], "")
                self.assertEqual(prices["a1Auto"], "")
        self.assertEqual(calculate_product_auto_prices({"bomPrice": 0, "a0Base": 18250, "a0Factor": 1}, product_domain="合作设备")["a0Auto"], 0)
        self.assertEqual(calculate_product_auto_prices({"bomPrice": 0, "a0Base": 18250, "a0Factor": 0}, product_domain="合作设备")["a0Auto"], "")

    def test_new_cooperative_products_default_only_missing_coefficients_without_changing_global_settings(self):
        record = views.price_factor_default_record()
        record.a0_factor = "0.73"
        record.save()
        for supplied, expected in (({}, 1), ({"a0Factor": None}, 1), ({"a0Factor": ""}, 1),
                                   ({"a0Factor": 0.6}, 0.6), ({"a0Factor": 1}, 1), ({"a0Factor": 0}, 0)):
            with self.subTest(supplied=supplied):
                product = views.upsert_product({"name": "合作设备默认系数", "productDomain": "合作设备",
                                               "priceInfo": {"bomPrice": "1234.56", **supplied}})
                self.assertEqual(product.payload["priceInfo"]["a0Factor"], expected)
        other = views.upsert_product({"name": "自制设备默认系数", "productDomain": "自制设备", "priceInfo": {}})
        self.assertEqual(other.payload["priceInfo"]["a0Factor"], 0.73)
        updated = views.upsert_product({"name": "普通编辑不补系数", "productDomain": "合作设备",
                                       "priceInfo": {"bomPrice": "1234.56", "a0Factor": ""}}, product_pk=product.pk)
        self.assertEqual(updated.payload["priceInfo"]["a0Factor"], "")
        record.refresh_from_db()
        self.assertEqual(str(record.a0_factor), "0.73")
        self.assertEqual(views.price_factor_default_values()["a0Factor"], 0.73)

    def test_cooperative_detail_and_list_calculate_before_hiding_source_fields(self):
        product = views.upsert_product({"name": "合作设备价格投影", "productDomain": "合作设备",
                                       "priceInfo": {"bomPrice": "1234.56", "a0Factor": 1, "a1Factor": "0.93"}})
        product.payload["priceInfo"]["a0Base"] = "18250.00"
        product.save(update_fields=["payload"])
        original = dict(product.payload["priceInfo"])
        for serialize in (views.product_to_dict, views.product_list_to_dict):
            prices = serialize(product)["priceInfo"]
            self.assertNotIn("a0Base", prices)
            self.assertEqual(prices["a0Auto"], 1234.56)
            self.assertEqual(prices["a1Auto"], 1400)
            hidden_bom = serialize(product, field_permissions={"priceInfo.bomPrice": "hidden", "priceInfo.a0Factor": "hidden"})["priceInfo"]
            self.assertNotIn("bomPrice", hidden_bom)
            self.assertNotIn("a0Factor", hidden_bom)
            self.assertEqual(hidden_bom["a0Auto"], 1234.56)
            hidden_a0 = serialize(product, field_permissions={"priceInfo.bomPrice": "hidden", "priceInfo.a0Auto": "hidden"})["priceInfo"]
            self.assertNotIn("a0Base", hidden_a0)
            self.assertNotIn("a0Auto", hidden_a0)
            self.assertNotIn("bomPrice", hidden_a0)
            self.assertEqual(hidden_a0["a1Auto"], 1400)
        product.refresh_from_db()
        self.assertEqual(product.payload["priceInfo"], original)

    def test_legacy_snapshot_conversion_preserves_exact_cooperative_prices_without_mutating_source(self):
        for base, expected in (("18250.00", 20000), (2400, 2600), (0, 0), (9.5, 11)):
            with self.subTest(base=base):
                source = {
                    "a0Base": base, "bomPrice": "", "a0Factor": 0,
                    "a1Factor": "0.93", "a0Auto": 1,
                }
                canonical = canonical_legacy_prices(source, product_domain="合作设备")
                self.assertNotIn("a0Base", canonical)
                self.assertEqual(canonical["bomPrice"], base)
                self.assertEqual(canonical["a0Factor"], 1)
                self.assertEqual(source["bomPrice"], "")
                self.assertEqual(source["a0Base"], base)
                prices = calculate_product_auto_prices(canonical, product_domain="合作设备")
                self.assertEqual(prices["a0Auto"], float(base))
                self.assertEqual(prices["a1Auto"], expected)
        for invalid in (None, "", "  ", True, "NaN", "Infinity", "invalid"):
            with self.subTest(invalid=invalid):
                self.assertEqual(calculate_product_auto_prices({
                    "a0Base": invalid, "bomPrice": 100, "a0Factor": 1,
                })["a0Auto"], 100)

    def test_ordinary_save_preserves_legacy_amount_in_bom_and_discards_client_retired_key(self):
        for incoming in ({}, {"a0Base": 1}, {"a0Base": ""}, {"bomPrice": "", "a0Factor": 0.6}):
            with self.subTest(incoming=incoming):
                product = views.upsert_product({"name": "旧导入", "productDomain": "合作设备",
                    "priceInfo": {"a0Base": 1, "a1Factor": 0.93}})
                self.assertNotIn("a0Base", product.payload["priceInfo"])
                product.payload["priceInfo"].update(a0Base="18250.00", bomPrice="", a0Factor=0.6)
                product.save(update_fields=["payload"])
                product = views.upsert_product({"name": "普通编辑", "productDomain": "合作设备",
                    "priceInfo": {**incoming, "a1Factor": 0.93}}, product_pk=product.pk)
                self.assertNotIn("a0Base", product.payload["priceInfo"])
                self.assertEqual(product.payload["priceInfo"]["bomPrice"], "18250.00")
                self.assertEqual(product.payload["priceInfo"]["a0Factor"], 1)
                for serialize in (views.product_to_dict, views.product_list_to_dict):
                    prices = serialize(product)["priceInfo"]
                    self.assertEqual(prices["a0Auto"], 18250)
                    self.assertEqual(prices["a1Auto"], 20000)
                    self.assertNotIn("a0Base", prices)

    def test_ordinary_save_preserves_maintained_bom_and_rejects_invalid_legacy_source(self):
        product = views.upsert_product({"name": "已维护BOM", "productDomain": "合作设备",
                                       "priceInfo": {"bomPrice": 1234.56, "a0Factor": 0.6}})
        product.payload["priceInfo"]["a0Base"] = 18250
        product.save(update_fields=["payload"])
        product = views.upsert_product({"name": product.name, "productDomain": "合作设备"}, product_pk=product.pk)
        self.assertEqual(product.payload["priceInfo"]["bomPrice"], 1234.56)
        self.assertEqual(product.payload["priceInfo"]["a0Factor"], 0.6)
        self.assertNotIn("a0Base", product.payload["priceInfo"])
        product.payload["priceInfo"].update(a0Base="invalid", bomPrice="")
        product.save(update_fields=["payload"])
        with self.assertRaisesRegex(ValueError, "旧A0价格无效"):
            views.upsert_product({"name": "不能悄悄清理", "productDomain": "合作设备"}, product_pk=product.pk)
        product.refresh_from_db()
        self.assertEqual(product.payload["priceInfo"]["a0Base"], "invalid")

    def test_revisions_only_follow_standard_fields_and_new_snapshots_have_no_retired_key(self):
        product = views.upsert_product({"name": "A0审核", "productDomain": "合作设备", "priceInfo": {"a1Factor": 0.93}})
        legacy = price_revision(product)
        product.payload["priceInfo"]["a0Base"] = ""
        self.assertEqual(price_revision(product), legacy)
        product.payload["priceInfo"]["a0Base"] = "18250.00"
        first = price_revision(product)
        self.assertEqual(first, legacy)
        snapshot = _snapshot(product, {"a1Approved": "20000.00"})
        for side in ("before", "after"):
            self.assertNotIn("a0Base", snapshot[side])
            self.assertEqual(snapshot[side]["bomPrice"], "18250.00")
            self.assertEqual(snapshot[side]["a0Factor"], 1)
        with patch.object(views, "effective_product_field_permissions", return_value={"priceInfo.a0Auto": "hidden", "priceInfo.bomPrice": "hidden"}):
            hidden = _visible_product(None, product.product_domain, snapshot)
            self.assertNotIn("a0Base", hidden["before"])
            self.assertNotIn("a0Base", hidden["after"])
            self.assertNotIn("bomPrice", hidden["after"])
            self.assertNotIn("a0Auto", hidden["after"])
            self.assertEqual(hidden["after"]["a1Auto"], 20000)
        product.payload["priceInfo"]["a0Base"] = 18250
        self.assertEqual(price_revision(product), first)
        product.payload["priceInfo"]["a0Base"] = 18251
        self.assertEqual(price_revision(product), first)
        product.payload["priceInfo"]["bomPrice"] = 18251
        self.assertNotEqual(price_revision(product), first)

    def test_automatic_prices_follow_the_single_approved_price_chain(self):
        prices = calculate_product_auto_prices({
            "bomPrice": 3548,
            "a0Factor": 0.6,
            "a1Factor": 0.9,
            "a1Approved": 8000,
            "salespersonFactor": 0.8,
            "dealerFactor": 0.85,
            "budgetFactor": 0.8,
            "marketFactor": 0.6,
            "a0Auto": 999999,
            "dealerAuto": 1,
        })

        self.assertEqual(prices, {
            "a0Auto": 6000,
            "a1Auto": 6700,
            "salespersonAuto": 10000,
            "dealerAuto": 12000,
            "budgetAuto": 15000,
            "marketAuto": 25000,
        })

    def test_automatic_price_rounding_uses_the_amount_tier_and_exact_boundaries(self):
        cases = (
            (9.876, 9.88),
            (9.999, 10),
            (10, 10),
            (10.01, 11),
            (99.01, 100),
            (100, 100),
            (100.01, 110),
            (999.01, 1000),
            (1000, 1000),
            (1000.01, 1100),
            (9999.01, 10000),
            (10000, 10000),
            (10000.01, 11000),
        )

        for raw_price, expected in cases:
            with self.subTest(raw_price=raw_price):
                prices = calculate_product_auto_prices({"bomPrice": raw_price, "a0Factor": 1})
                self.assertEqual(prices["a0Auto"], expected)

    def test_missing_or_zero_inputs_make_only_that_automatic_price_blank(self):
        prices = calculate_product_auto_prices({
            "bomPrice": 100,
            "a0Factor": 0,
            "a1Factor": 2,
            "a1Approved": "",
            "salespersonFactor": 0.8,
            "dealerFactor": 0.5,
            "budgetFactor": 0.5,
            "marketFactor": "not-a-number",
            "a0Auto": 200,
            "salespersonAuto": 250,
            "dealerAuto": 300,
        })

        self.assertEqual(prices, {
            "a0Auto": "",
            "a1Auto": "",
            "salespersonAuto": "",
            "dealerAuto": "",
            "budgetAuto": "",
            "marketAuto": "",
        })

    def test_product_payload_does_not_store_client_automatic_values_and_detail_recomputes_them(self):
        product = views.upsert_product({
            "id": "PRICE-DERIVED-1",
            "name": "派生价格测试",
            "productDomain": "Domain A",
            "priceInfo": {
                "bomPrice": 100,
                "a0Factor": 0.6,
                "a0Approved": 200,
                "a1Factor": 0.8,
                "a1Approved": 300,
                "salespersonFactor": 0.75,
                "salespersonApproved": 400,
                "dealerFactor": 0.8,
                "dealerApproved": 500,
                "budgetFactor": 0.5,
                "marketFactor": 0.4,
                "marketApproved": 1200,
                "a0Auto": 1,
                "a1Auto": 2,
                "salespersonAuto": 3,
                "dealerAuto": 3,
                "marketAuto": 4,
            },
        })

        stored_prices = product.payload["priceInfo"]
        self.assertNotIn("a0Auto", stored_prices)
        self.assertNotIn("a0Approved", stored_prices)
        self.assertNotIn("salespersonApproved", stored_prices)
        self.assertNotIn("dealerApproved", stored_prices)
        self.assertNotIn("marketApproved", stored_prices)
        self.assertNotIn("salespersonAuto", stored_prices)
        self.assertNotIn("dealerAuto", stored_prices)
        self.assertEqual(views.product_to_dict(product)["priceInfo"], {
            **stored_prices,
            "a0Auto": 170,
            "a1Auto": 220,
            "salespersonAuto": 400,
            "dealerAuto": 500,
            "budgetAuto": 1000,
            "marketAuto": 2500,
        })

    def test_product_list_includes_factors_and_recomputed_automatic_prices(self):
        product = views.upsert_product({
            "id": "PRICE-LIST-1",
            "name": "价格列表测试",
            "productDomain": "自制设备",
            "priceInfo": {
                "bomPrice": 100,
                "a0Factor": 0.6,
                "a1Factor": 0.8,
                "a1Approved": 300,
                "salespersonFactor": 0.75,
                "dealerFactor": 0.8,
                "budgetFactor": 0.5,
                "marketFactor": 0.5,
                "a0Auto": 999999,
            },
        })

        price_info = views.product_list_to_dict(product)["priceInfo"]

        self.assertEqual(price_info["a0Factor"], 0.6)
        self.assertEqual(price_info["a0Auto"], 170)
        self.assertEqual(price_info["a1Auto"], 220)
        self.assertEqual(price_info["salespersonAuto"], 400)
        self.assertEqual(price_info["dealerAuto"], 500)
        self.assertEqual(price_info["budgetAuto"], 1000)
        self.assertEqual(price_info["marketAuto"], 2000)
