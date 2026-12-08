from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from .domains.commodity_storage import maintenance_scope

from .models import ProductArchiveProduct, ProductArchiveCommodity, ProductArchiveHistory


class StandardLecternDisplayTests(TestCase):
    def setUp(self):
        self.product = ProductArchiveProduct.objects.create(
            kingdee_code="9.1.20.0022", model="IWCP-D2410MD02", short_name="组合屏（标准版）",
            product_domain="自制设备", category="讲台显示器系列产品",
            status="成熟产品", lifecycle="成熟产品",
        )

    def run_command(self, **options):
        call_command("configure_standard_lectern_display", stdout=StringIO(), **options)

    def test_preview_does_not_create_commodity_or_history(self):
        self.run_command()
        self.assertFalse(ProductArchiveCommodity.objects.exists())
        self.assertFalse(ProductArchiveHistory.objects.exists())

    def test_apply_binds_real_product_and_is_idempotent(self):
        self.run_command(apply=True, operator="测试维护")
        self.run_command(apply=True, operator="测试维护")
        commodity = ProductArchiveCommodity.objects.get()
        self.assertEqual(commodity.representative_product_id, self.product.pk)
        self.assertEqual(list(commodity.product_bindings.filter(is_active=True).values_list("product_id", flat=True)), [self.product.pk])
        self.assertEqual(commodity.fields.count(), 0)
        self.assertEqual(ProductArchiveHistory.objects.count(), 1)
        self.assertEqual(ProductArchiveHistory.objects.get().operator, "测试维护")

    def test_does_not_publish_unverified_or_retired_model(self):
        self.product.lifecycle = "拟淘汰"
        self.product.save()
        with self.assertRaises(CommandError):
            self.run_command(apply=True, operator="测试维护")
        self.assertFalse(ProductArchiveCommodity.objects.exists())

    def test_requires_operator_and_preserves_conflicting_configuration(self):
        with self.assertRaises(CommandError):
            self.run_command(apply=True)
        with maintenance_scope(self.product.product_domain):
            existing = ProductArchiveCommodity.objects.create(name="组合屏（标准版）", short_name="组合屏（标准版）")
        with self.assertRaises(CommandError):
            self.run_command(apply=True, operator="测试维护")
        self.assertEqual(ProductArchiveCommodity.objects.get().pk, existing.pk)
        self.assertFalse(ProductArchiveHistory.objects.exists())
