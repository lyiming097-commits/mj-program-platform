import json
from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from ...models import SolutionItem, TempProduct
from .import_operation_statistics import IMPORT_MARKER


GUIDE_PRICE_QUANTUM = Decimal("0.01")


def _import_marker(value):
    try:
        parsed = json.loads(value or "{}")
    except (TypeError, ValueError):
        return {}
    marker = parsed.get(IMPORT_MARKER) if isinstance(parsed, dict) else None
    return marker if isinstance(marker, dict) else {}


class Command(BaseCommand):
    help = "按经营统计表最早来源行，将含税单价回填为自动创建临时产品的指导价"

    def add_arguments(self, parser):
        parser.add_argument("source_file", help="导入时记录的 Excel 文件名或路径")
        parser.add_argument(
            "--commit",
            action="store_true",
            help="实际写入；不传时仅输出预览统计",
        )

    def handle(self, *args, **options):
        source_file = Path(options["source_file"]).name
        linked_rows = SolutionItem.objects.filter(
            snapshot_json__operation_statistics_import__source_file=source_file,
        ).values_list("id", "snapshot_json")
        prices_by_temp_product = defaultdict(list)
        invalid_price_rows = 0
        for item_id, snapshot in linked_rows:
            if not isinstance(snapshot, dict):
                continue
            temp_product_id = snapshot.get("temp_product_id")
            marker = snapshot.get(IMPORT_MARKER)
            tax_unit_price = marker.get("tax_unit_price") if isinstance(marker, dict) else None
            if not temp_product_id or tax_unit_price is None:
                continue
            try:
                price = Decimal(str(tax_unit_price))
            except (InvalidOperation, TypeError, ValueError):
                invalid_price_rows += 1
                continue
            source_row = snapshot.get("source_row")
            try:
                source_row = int(source_row)
            except (TypeError, ValueError):
                source_row = 0
            prices_by_temp_product[int(temp_product_id)].append((source_row, item_id, price))

        products = {
            product.id: product
            for product in TempProduct.objects.filter(id__in=prices_by_temp_product)
        }
        now = timezone.now()
        changed = []
        unchanged = 0
        skipped_not_created_by_import = 0
        multiple_price_products = 0
        for temp_product_id, prices in prices_by_temp_product.items():
            product = products.get(temp_product_id)
            if product is None:
                continue
            marker = _import_marker(product.internal_remark)
            if Path(str(marker.get("source_file") or "")).name != source_file:
                skipped_not_created_by_import += 1
                continue
            distinct_prices = {row[2] for row in prices}
            if len(distinct_prices) > 1:
                multiple_price_products += 1
            first_price = min(
                prices,
                key=lambda row: (row[0] if row[0] > 0 else 2**31, row[1]),
            )[2].quantize(GUIDE_PRICE_QUANTUM, rounding=ROUND_HALF_UP)
            if product.guide_price == first_price:
                unchanged += 1
                continue
            product.guide_price = first_price
            product.updated_at = now
            changed.append(product)

        if options["commit"] and changed:
            with transaction.atomic():
                TempProduct.objects.bulk_update(changed, ["guide_price", "updated_at"])

        result = {
            "source_file": source_file,
            "commit": bool(options["commit"]),
            "linked_temp_products": len(prices_by_temp_product),
            "existing_temp_products": len(products),
            "multiple_price_products": multiple_price_products,
            "prices_to_update": len(changed),
            "unchanged_prices": unchanged,
            "skipped_not_created_by_import": skipped_not_created_by_import,
            "invalid_price_rows": invalid_price_rows,
        }
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
        if options["commit"]:
            self.stdout.write(self.style.SUCCESS("临时产品指导价回填完成"))
        else:
            self.stdout.write(self.style.WARNING("当前为预览模式；确认后加 --commit 执行写入"))
