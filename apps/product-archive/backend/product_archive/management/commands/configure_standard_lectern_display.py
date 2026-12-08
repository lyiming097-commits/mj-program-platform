"""Complete the verified standard combination display's commodity binding."""
import json
import uuid

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from product_archive.commodity_service import save_commodity_product_bindings
from product_archive.domains.commodity_storage import maintenance_scope
from product_archive.models import (
    ProductArchiveCommodity, ProductArchiveCommodityProduct,
    ProductArchiveHistory, ProductArchiveProduct,
)


class Command(BaseCommand):
    help = "补齐组合屏标准版的商城商品归属，默认只输出计划"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--operator", default="")

    def handle(self, *args, **options):
        with maintenance_scope("自制设备"):
            self._configure(**options)

    @transaction.atomic
    def _configure(self, **options):
        operator = options["operator"].strip()
        if options["apply"] and not operator:
            raise CommandError("执行写入必须填写 --operator，记录实际维护来源")
        product = ProductArchiveProduct.objects.select_for_update().filter(
            kingdee_code="9.1.20.0022", deleted_at__isnull=True,
        ).first()
        if not product or (
            product.model, product.short_name, product.product_domain, product.category,
            product.status, product.lifecycle,
        ) != (
            "IWCP-D2410MD02", "组合屏（标准版）", "自制设备", "讲台显示器系列产品",
            "成熟产品", "成熟产品",
        ):
            raise CommandError("组合屏标准版的型号、分类或在售状态与核对结果不一致，未修改数据")
        binding = ProductArchiveCommodityProduct.objects.select_related("commodity").filter(
            product=product, is_active=True,
        ).first()
        if binding and (binding.commodity.deleted_at or binding.commodity.status != "启用"):
            raise CommandError("产品已有停用商品归属，请先人工核对，不自动转移")
        result = {
            "applied": options["apply"], "changed": not bool(binding),
            "productId": product.pk, "model": product.model,
            "commodityName": binding.commodity.short_name if binding else product.short_name,
            "commodityId": binding.commodity_id if binding else None,
        }
        if options["apply"] and not binding:
            commodity = ProductArchiveCommodity.objects.filter(
                name=product.short_name, short_name=product.short_name, deleted_at__isnull=True,
            ).first()
            if commodity:
                raise CommandError("已存在同名商品但未绑定目标产品，请先人工核对，不覆盖商品配置")
            commodity = ProductArchiveCommodity.objects.create(
                name=product.short_name, short_name=product.short_name, status="启用",
            )
            save_commodity_product_bindings(commodity, [product.pk], representative_product_id=product.pk)
            result["commodityId"] = commodity.pk
            ProductArchiveHistory.objects.create(
                code=f"HIST-{uuid.uuid4().hex}", target_type="commodity", target_id=str(commodity.pk),
                action="补齐组合屏标准版商城商品", operator=operator,
                time_text=timezone.now().isoformat(),
                payload={"before": {"commodityId": None}, "after": result, "source": "configure_standard_lectern_display"},
            )
        self.stdout.write(json.dumps(result, ensure_ascii=False))
