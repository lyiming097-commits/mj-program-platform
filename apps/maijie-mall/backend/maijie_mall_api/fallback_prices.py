"""Validated, versioned fallback prices. Never creates catalog products."""
import hashlib
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.db import transaction
from openpyxl import load_workbook

from .models import FallbackMaterialPrice, FallbackPriceBatch


SHEET_NAME = "备用库物料"
PRICE_COLUMNS = {"tax_cost": "含税成本", "a0_price": "含税A0", "a1_price": "A1"}
TEXT_COLUMNS = {"name": "产品名称", "model": "规格型号", "unit": "单位", "material_attribute": "物料属性"}


def parse_fallback_workbook(path):
    path = Path(path)
    if path.stat().st_size > 16 * 1024 * 1024:
        raise ValueError("兜底工作簿不能超过 16MB")
    fingerprint = hashlib.sha256(path.read_bytes()).hexdigest()
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        if SHEET_NAME not in book.sheetnames:
            raise ValueError(f"未找到工作表“{SHEET_NAME}”")
        sheet = book[SHEET_NAME]
        if sheet.max_row > 20001 or sheet.max_column > 100:
            raise ValueError("兜底工作表不能超过 20000 行、100 列")
        rows = sheet.iter_rows(values_only=True)
        header = [str(value or "").strip() for value in next(rows)]
        required = ["产品长代码", *TEXT_COLUMNS.values(), *PRICE_COLUMNS.values()]
        if any(header.count(label) != 1 for label in required):
            raise ValueError("兜底表头缺失或重复；需要：" + "、".join(required))
        indices = {label: header.index(label) for label in required}
        grouped = defaultdict(list)
        for number, row in enumerate(rows, 2):
            if all(value in (None, "") for value in row):
                continue
            values = {label: row[index] if index < len(row) else None for label, index in indices.items()}
            code = values["产品长代码"]
            if not isinstance(code, str) or not code.strip() or len(code.strip()) > 128:
                raise ValueError(f"第 {number} 行产品长代码必须是 1–128 字的文本，保留前导零")
            data = {"source_row": number}
            for field, label in TEXT_COLUMNS.items():
                value = str(values[label] or "").strip()
                maximum = {"unit": 32, "material_attribute": 64}.get(field, 255)
                if len(value) > maximum:
                    raise ValueError(f"第 {number} 行{label}过长")
                data[field] = value
            for field, label in PRICE_COLUMNS.items():
                value = values[label]
                if value in (None, ""):
                    data[field] = None
                    continue
                try:
                    price = Decimal(str(value))
                    if isinstance(value, bool) or not price.is_finite() or not 0 <= price <= Decimal("9999999999.99"):
                        raise ValueError
                    data[field] = str(price)
                except (ValueError, InvalidOperation):
                    raise ValueError(f"第 {number} 行{label}必须是有效非负价格") from None
            grouped[code.strip()].append(data)
        if not grouped:
            raise ValueError("兜底表没有物料")
    finally:
        book.close()
    materials = []
    for code, rows in grouped.items():
        prices, conflicts = {}, {}
        for field in PRICE_COLUMNS:
            values = {Decimal(row[field]) for row in rows if row[field] is not None}
            prices[field] = str(next(iter(values))) if len(values) == 1 else None
            if len(values) > 1:
                conflicts[field] = [{"row": row["source_row"], "value": row[field]} for row in rows]
        # Descriptive conflicts cannot affect an existing scheme's identity.
        descriptions = {}
        for field in TEXT_COLUMNS:
            values = {row[field] for row in rows if row[field]}
            descriptions[field] = next(iter(values)) if len(values) == 1 else ""
        materials.append({"kingdee_code": code, **descriptions, "prices": prices,
                          "conflicts": conflicts, "source_rows": [row["source_row"] for row in rows]})
    return {"source_file": path.name, "source_sha256": fingerprint, "sheet_name": SHEET_NAME,
            "source_row_count": sum(len(rows) for rows in grouped.values()), "materials": materials}


@transaction.atomic
def activate_fallback_batch(parsed):
    # The conditional unique constraint also protects simultaneous first imports.
    list(FallbackPriceBatch.objects.select_for_update().order_by("pk").values_list("id", flat=True))
    batch, created = FallbackPriceBatch.objects.get_or_create(
        source_sha256=parsed["source_sha256"],
        defaults={field: parsed[field] for field in ("source_file", "sheet_name", "source_row_count")},
    )
    if created:
        FallbackMaterialPrice.objects.bulk_create([
            FallbackMaterialPrice(batch=batch, **row) for row in parsed["materials"]
        ])
    FallbackPriceBatch.objects.filter(is_active=True).exclude(pk=batch.pk).update(is_active=False)
    if not batch.is_active:
        batch.is_active = True
        batch.save(update_fields=["is_active", "updated_at"])
    return batch, created
