import io
import json

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.test import TestCase

from .internal_catalog import _add_optional_screen_compatibility, _mall_product_detail_payload
from .management.commands.configure_lectern_screen_counts import SCREEN_PRODUCTS
from .models import (
    ProductArchiveCommodity, ProductArchiveCommodityField, ProductArchiveCommodityOption,
    ProductArchiveCommodityProduct, ProductArchiveProduct, ProductArchiveProductCommodityValue,
    ProductArchiveProductOptionalGroup, ProductArchiveProductOptionalItem,
)


class ScreenCompatibilityTests(TestCase):
    def test_optional_details_reuse_bracket_attribute_and_hidden_display_count(self):
        parent = ProductArchiveProduct.objects.create(name="讲台")
        bracket = ProductArchiveProduct.objects.create(name="支架（名称不含单双屏）")
        display = ProductArchiveProduct.objects.create(name="组合屏", screen_count=2)
        other = ProductArchiveProduct.objects.create(name="接口盒")
        commodity = ProductArchiveCommodity.objects.create(name="讲台屏幕支架")
        ProductArchiveCommodityProduct.objects.create(commodity=commodity, product=bracket)
        field = ProductArchiveCommodityField.objects.create(commodity=commodity, name="屏幕数量")
        value = ProductArchiveCommodityOption.objects.create(field=field, label="双屏")
        ProductArchiveProductCommodityValue.objects.create(product=bracket, field=field, option=value)
        group = ProductArchiveProductOptionalGroup.objects.create(product=parent, name="选配")
        for product in (bracket, display, other):
            ProductArchiveProductOptionalItem.objects.create(group=group, option_product=product)
        detail = _mall_product_detail_payload(parent)
        items = {row["productId"]: row for row in detail["optionalGroups"][0]["items"]}
        self.assertEqual(items[bracket.pk]["screenRole"], "bracket")
        self.assertEqual(items[bracket.pk]["screenCount"], 2)
        self.assertEqual(items[display.pk]["screenRole"], "display")
        self.assertEqual(items[display.pk]["screenCount"], 2)
        self.assertNotIn("screenRole", items[other.pk])
        self.assertNotIn("screenCount", detail)
        # Products, commodity bindings, representative candidates, fields and
        # values each use one bulk query regardless of repeated option count.
        groups = [{"items": [{"productId": product.pk} for product in (bracket, display, other)] * 20}]
        with self.assertNumQueries(5):
            _add_optional_screen_compatibility(groups)

    def test_hidden_count_survives_payload_replacement_and_is_database_validated(self):
        product = ProductArchiveProduct.objects.create(name="显示屏", screen_count=2)
        product.payload = {"configInfo": "更新参数"}
        product.save()
        product.refresh_from_db()
        self.assertEqual(product.screen_count, 2)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProductArchiveProduct.objects.filter(pk=product.pk).update(screen_count=3)

    def test_backfill_is_previewed_atomic_and_idempotent(self):
        for code, model, _ in SCREEN_PRODUCTS:
            ProductArchiveProduct.objects.create(kingdee_code=code, model=model, category="讲台显示器系列产品")
        output = io.StringIO()
        call_command("configure_lectern_screen_counts", stdout=output)
        self.assertEqual(json.loads(output.getvalue())["changed"], 8)
        self.assertFalse(ProductArchiveProduct.objects.exclude(screen_count=None).exists())
        # An unexpected model aborts the entire operation.
        product = ProductArchiveProduct.objects.get(kingdee_code=SCREEN_PRODUCTS[-1][0])
        product.model = "错误型号"
        product.save()
        with self.assertRaises(CommandError):
            call_command("configure_lectern_screen_counts", apply=True, stdout=io.StringIO())
        self.assertFalse(ProductArchiveProduct.objects.exclude(screen_count=None).exists())
        product.model = SCREEN_PRODUCTS[-1][1]
        product.save()
        call_command("configure_lectern_screen_counts", apply=True, stdout=io.StringIO())
        self.assertEqual(ProductArchiveProduct.objects.filter(screen_count=1).count(), 4)
        self.assertEqual(ProductArchiveProduct.objects.filter(screen_count=2).count(), 4)
        output = io.StringIO()
        call_command("configure_lectern_screen_counts", apply=True, stdout=output)
        self.assertEqual(json.loads(output.getvalue())["changed"], 0)
