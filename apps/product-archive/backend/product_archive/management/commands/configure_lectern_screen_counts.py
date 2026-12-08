"""Backfill verified lectern displays only. Preview by default; --apply persists."""
import json

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from product_archive.models import ProductArchiveProduct


SCREEN_PRODUCTS = (
    ("9.1.20.0013", "IWCP-D2410MD", 2),
    ("9.1.20.0022", "IWCP-D2410MD02", 2),
    ("9.1.20.0011", "IWCP-C21MD", 2),
    ("9.1.20.0010", "IWCP-C21CD", 2),
    ("9.1.20.0009", "IWCP-B23MD", 1),
    ("9.1.20.0008", "IWCP-B23CD", 1),
    ("9.1.20.0007", "IWCP-B21MD", 1),
    ("9.1.20.0006", "IWCP-B21CD", 1),
)


class Command(BaseCommand):
    help = "核对并配置 8 款讲台显示器隐藏屏幕数量（默认只预览）"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        products = {
            product.kingdee_code: product
            for product in ProductArchiveProduct.objects.select_for_update().filter(
                kingdee_code__in=[row[0] for row in SCREEN_PRODUCTS], deleted_at__isnull=True,
            )
        }
        changes = []
        for code, model, count in SCREEN_PRODUCTS:
            product = products.get(code)
            if not product or product.model != model or product.category != "讲台显示器系列产品":
                raise CommandError(f"产品核对失败：{code} / {model}，未写入任何数据")
            changes.append({
                "id": product.pk, "kingdeeCode": code, "model": model,
                "name": product.short_name, "before": product.screen_count, "after": count,
            })
        changed = [row for row in changes if row["before"] != row["after"]]
        if options["apply"]:
            now = timezone.now()
            for row in changed:
                ProductArchiveProduct.objects.filter(pk=row["id"]).update(
                    screen_count=row["after"], updated_at=now,
                )
        self.stdout.write(json.dumps({
            "applied": options["apply"], "changed": len(changed), "products": changes,
        }, ensure_ascii=False))
