import json
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from .commodity_service import commodity_to_dict, save_commodity_product_bindings
from .domains.commodity_storage import maintenance_scope
from .management.commands.configure_partner_commodities import apply_plan, build_plan
from .models import (
    ProductArchiveCommodity, ProductArchiveCommodityProduct, ProductArchiveHistory,
    ProductArchiveProduct, ProductArchiveProductCommodityValue,
)


class PartnerCommodityTests(TestCase):
    def product(self, model="M1", **changes):
        values = dict(
            name="隔离测试显示器", short_name="隔离测试显示器", model=model, brand="测试品牌",
            product_domain="合作设备", level_two="智慧教室硬件产品", category="显示类产品",
            status="成熟产品", lifecycle="成熟产品", product_attribute="明星产品",
            payload={"priceInfo": {"a1Approved": "123.45"}, "imageData": "/existing.png", "configInfo": "现有配置"},
        )
        values.update(changes)
        return ProductArchiveProduct.objects.create(**values)

    def plan(self, grouping="series"):
        output = StringIO()
        call_command("configure_partner_commodities", grouping=grouping, stdout=output)
        return json.loads(output.getvalue())

    def existing_commodity(self, product, name):
        with maintenance_scope(product.product_domain):
            commodity = ProductArchiveCommodity.objects.create(name=name, short_name=name)
            save_commodity_product_bindings(commodity, [product.pk])
        return commodity

    def test_preview_has_no_writes_and_filters_domain_lifecycle_and_existing_bindings(self):
        first = self.product()
        self.product("M2", lifecycle="新产品", status="新产品")
        self.product("M3", product_domain="自制设备")
        old = self.product("M4")
        self.existing_commodity(old, "已维护")
        plan = self.plan()
        self.assertEqual([row["id"] for group in plan["groups"] for row in group["products"]], [first.pk])
        self.assertEqual(len(plan["skipped"]), 2)
        self.assertEqual(ProductArchiveCommodity.objects.count(), 1)
        self.assertFalse(ProductArchiveHistory.objects.exists())

    def test_group_and_model_selection_preserve_original_product_data(self):
        first, second = self.product(), self.product("M2")
        before = list(ProductArchiveProduct.objects.order_by("id").values())
        result = apply_plan(self.plan(), "隔离测试")
        self.assertEqual(len(result["created"]), 1)
        commodity = ProductArchiveCommodity.objects.get()
        self.assertEqual(commodity.commodity_attribute, "待评估")
        self.assertEqual(commodity.representative_product_id, first.pk)
        item = commodity_to_dict(commodity)
        self.assertEqual(item["productIds"], [first.pk, second.pk])
        self.assertEqual(item["fields"][0]["name"], "型号")
        self.assertEqual([option["label"] for option in item["fields"][0]["options"]], ["M1", "M2"])
        self.assertEqual(ProductArchiveProductCommodityValue.objects.count(), 2)
        after = list(ProductArchiveProduct.objects.order_by("id").values())
        for old, new in zip(before, after):
            old.pop("updated_at")
            new.pop("updated_at")
            self.assertEqual(old, new)
        history = ProductArchiveHistory.objects.get()
        self.assertEqual(history.operator, "隔离测试")
        self.assertEqual(history.payload["planSha256"], result["planSha256"])

    def test_brands_categories_and_names_never_merge(self):
        self.product()
        self.product("M2", brand="其他品牌")
        self.product("M3", category="其他分类")
        self.product("M4", name="其他全称")
        self.assertEqual(len(self.plan()["groups"]), 4)

    def test_same_or_missing_models_keep_separate_products(self):
        for model in ["M1", "M1", ""]:
            self.product(model)
        plan = self.plan()
        self.assertEqual(len(plan["groups"]), 3)
        self.assertTrue(all(not group["payload"]["fields"] for group in plan["groups"]))
        apply_plan(plan, "隔离测试")
        self.assertEqual(ProductArchiveCommodityProduct.objects.count(), 3)

    def test_individual_option_preserves_card_count(self):
        self.product()
        self.product("M2")
        self.assertEqual(len(self.plan("individual")["groups"]), 2)

    def test_scoped_plan_preserves_names_without_merging_other_products(self):
        first = self.product(name="完整名称", short_name="卡片名称")
        self.product("M2")
        output = StringIO()
        call_command("configure_partner_commodities", product_ids=[first.pk],
                     grouping="individual", preserve_card_names=True, stdout=output)
        plan = json.loads(output.getvalue())
        self.assertEqual(len(plan["groups"]), 1)
        payload = plan["groups"][0]["payload"]
        self.assertEqual((payload["name"], payload["shortName"]), ("完整名称 M1", "卡片名称"))
        self.assertEqual(payload["productIds"], [first.pk])
        self.assertEqual(payload["commodityAttribute"], "待评估")
        self.assertFalse(ProductArchiveCommodity.objects.exists())

    def test_scoped_plan_rejects_unknown_wrong_domain_duplicate_and_invalid_ids(self):
        first = self.product()
        other = self.product("M2", product_domain="自制设备")
        for ids in ([first.pk, 999999], [other.pk], [first.pk, first.pk], [0], [-1]):
            with self.subTest(ids=ids), self.assertRaises(CommandError):
                call_command("configure_partner_commodities", product_ids=ids, stdout=StringIO())
        self.assertFalse(ProductArchiveCommodity.objects.exists())

    def test_check_reports_missing_without_writing(self):
        first = self.product()
        output = StringIO()
        with self.assertRaises(CommandError):
            call_command("configure_partner_commodities", product_ids=[first.pk], check=True, stdout=output)
        result = json.loads(output.getvalue())
        self.assertFalse(result["ok"])
        self.assertEqual(result["missingCount"], 1)
        self.assertEqual(result["missing"][0]["id"], first.pk)
        self.assertFalse(ProductArchiveCommodity.objects.exists())
        self.assertFalse(ProductArchiveHistory.objects.exists())

    def test_check_accepts_existing_ownership_and_does_not_publish_new_products(self):
        first = self.product()
        second = self.product("M2", lifecycle="新产品", status="新产品")
        self.existing_commodity(first, "既有商品")
        output = StringIO()
        call_command("configure_partner_commodities", product_ids=[first.pk, second.pk], check=True, stdout=output)
        result = json.loads(output.getvalue())
        self.assertTrue(result["ok"])
        self.assertEqual(result["missingCount"], 0)
        self.assertEqual(len(result["skipped"]), 2)
        self.assertEqual(ProductArchiveCommodity.objects.count(), 1)
        self.assertFalse(ProductArchiveHistory.objects.exists())

    def test_execution_cannot_be_mixed_with_preview_options(self):
        for extra in ({"check": True}, {"product_ids": [1]}, {"preserve_card_names": True}):
            with self.subTest(extra=extra), self.assertRaises(CommandError):
                call_command("configure_partner_commodities", apply=True, plan="unused.json", **extra)

    def test_preserve_names_requires_individual_grouping(self):
        self.product()
        with self.assertRaises(CommandError):
            call_command("configure_partner_commodities", preserve_card_names=True, stdout=StringIO())

    def test_stale_plan_rejects_entire_batch(self):
        self.product()
        second = self.product("M2", brand="其他品牌")
        plan = self.plan()
        second.model = "新型号"
        second.save()
        with self.assertRaises(CommandError):
            apply_plan(plan, "隔离测试")
        self.assertFalse(ProductArchiveCommodity.objects.exists())
        self.assertFalse(ProductArchiveHistory.objects.exists())

    def test_new_binding_after_preview_never_moves_product(self):
        product = self.product()
        plan = self.plan()
        commodity = self.existing_commodity(product, "人工维护")
        with self.assertRaises(CommandError):
            apply_plan(plan, "隔离测试")
        self.assertEqual(ProductArchiveCommodityProduct.objects.get().commodity_id, commodity.pk)
        self.assertEqual(ProductArchiveCommodity.objects.count(), 1)

    def test_replay_does_not_reset_user_attribute_or_write_history(self):
        self.product()
        plan = self.plan()
        apply_plan(plan, "隔离测试")
        commodity = ProductArchiveCommodity.objects.get()
        commodity.commodity_attribute = "主推"
        commodity.save()
        result = apply_plan(plan, "隔离测试")
        self.assertEqual(result["created"], [])
        commodity.refresh_from_db()
        self.assertEqual(commodity.commodity_attribute, "主推")
        self.assertEqual(ProductArchiveHistory.objects.count(), 1)

    def test_mid_apply_failure_rolls_back_commodities_values_and_history(self):
        self.product()
        self.product("M2", brand="其他品牌")
        plan = self.plan()
        with patch("product_archive.management.commands.configure_partner_commodities.save_commodity_product_bindings", side_effect=[None, ValueError("模拟失败")]):
            with self.assertRaises(ValueError):
                apply_plan(plan, "隔离测试")
        self.assertFalse(ProductArchiveCommodity.objects.exists())
        self.assertFalse(ProductArchiveHistory.objects.exists())
        self.assertFalse(ProductArchiveProductCommodityValue.objects.exists())

    def test_apply_requires_explicit_plan_operator_and_unique_product_ids(self):
        self.product()
        with self.assertRaises(CommandError):
            call_command("configure_partner_commodities", apply=True, stdout=StringIO())
        plan = self.plan()
        with self.assertRaises(CommandError):
            apply_plan(plan, "")
        plan["groups"].append(plan["groups"][0])
        with self.assertRaises(CommandError):
            apply_plan(plan, "隔离测试")
        self.assertFalse(ProductArchiveCommodity.objects.exists())
