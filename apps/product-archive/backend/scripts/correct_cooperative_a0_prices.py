"""Correct this one imported batch from BOM to independent A0, with locked guards.

Run with manage.py shell --no-imports. CORRECTION_PLAN and CORRECTION_BASELINE
point to private files on the backup disk. CORRECTION_MODE is plan/apply/verify.
This is a maintenance script, not an employee login or a price publication.
"""
import copy
import hashlib
import json
import os
from decimal import Decimal
from pathlib import Path

from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction
from django.utils import timezone

from product_archive.bom_price_history import record_bom_price_change
from product_archive.models import (
    ProductArchiveHistory, ProductArchiveProduct,
    ProductArchivePriceModification, ProductArchivePriceSubmission,
)
from product_archive.price_calculation import calculate_product_auto_prices

SOURCE_SHA = "ff3402c1e53b22f995ff264cd547dd6e5159ab206fe4ff779781830d9334cd19"
CORRECTION_ID = "COOP-A0-20261120"
PREVIOUS_CORRECTION_ID = "COOP-BOM-20261120-016"
OPERATOR = "maintenance:Codex:user-authorized:COOP-A0-20261120"


def canonical(value):
    return json.dumps(value, cls=DjangoJSONEncoder, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def normalized(value):
    return json.loads(canonical(value))


def fingerprint(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def expected_payload(before, record):
    after = copy.deepcopy(before)
    if record["a0_price"] is None:
        return after
    prices = dict(after.get("priceInfo") or {})
    # Persist sources only, as the API does. Never masquerade A0 as BOM.
    prices.update(bomPrice="", a0Base=record["a0_price"], a1Factor=0.93)
    calculated = calculate_product_auto_prices(prices)
    assert Decimal(str(calculated["a1Auto"])) == Decimal(record["a1_price"]), "A1 calculation differs from reviewed plan"
    prices["a1Approved"] = record["a1_price"]
    for key in calculated:
        prices.pop(key, None)
    after["priceInfo"] = prices
    after["priceImportCorrection"] = {
        "id": CORRECTION_ID, "previousCorrectionId": PREVIOUS_CORRECTION_ID,
        "sourceSha256": SOURCE_SHA, "excelRow": record["excel_row"],
        "from": "bomPrice", "to": "a0Base", "a1Factor": "0.93",
        "a1Rounding": "existing-reference-price-tier-ceiling",
        "a1Approved": record["a1_price"],
    }
    return after


def check_plan(plan):
    assert plan["source_sha256"] == SOURCE_SHA, "Wrong workbook hash"
    records = plan["records"]
    assert len(records) == 78 and [r["product_id"] for r in records] == list(range(1182, 1260)), "Wrong product range"
    assert [r["excel_row"] for r in records] == list(range(2, 80)), "Wrong Excel rows"
    assert [r["excel_row"] for r in records if r["a0_price"] is None] == [19, 20], "Wrong blank rows"
    assert all(r["a1_price"] is None for r in records if r["a0_price"] is None)
    assert all(Decimal(r["a0_price"]) > 0 and Decimal(r["a1_price"]) > 0 for r in records if r["a0_price"] is not None)


def check_initial(row, record, plan):
    payload = row["payload"]
    source = payload.get("importSource") or {}
    assert source.get("sourceSha256") == SOURCE_SHA, f"Source changed: {row['id']}"
    assert source.get("excelRow") == record["excel_row"], f"Row changed: {row['id']}"
    assert source.get("batchCode") == plan["batch_code"], f"Batch changed: {row['id']}"
    assert row["deleted_at"] is None, f"Product deleted: {row['id']}"
    prices = payload.get("priceInfo") or {}
    assert "a0Base" not in prices, f"A0 already maintained: {row['id']}"
    assert prices.get("a1Approved") in (None, ""), f"Formal A1 maintained: {row['id']}"
    if record["a0_price"] is None:
        assert prices.get("bomPrice") in (None, ""), f"Blank BOM maintained: {row['id']}"
        assert not payload.get("priceImportCorrection"), f"Blank row corrected: {row['id']}"
    else:
        marker = payload.get("priceImportCorrection") or {}
        assert marker.get("id") == PREVIOUS_CORRECTION_ID and marker.get("sourceSha256") == SOURCE_SHA, f"Previous correction changed: {row['id']}"
        assert marker.get("excelRow") == record["excel_row"], "Previous row changed"
        assert Decimal(str(prices.get("bomPrice"))) == Decimal(record["a0_price"]), f"BOM maintained: {row['id']}"
        assert Decimal(str(prices.get("a1Factor"))) == Decimal("0.9"), f"Coefficient maintained: {row['id']}"


def unaffected_fingerprints(ids):
    """Every other table and every non-target product must remain unchanged."""
    allowed = {ProductArchiveProduct._meta.db_table, ProductArchiveHistory._meta.db_table,
        "product_archive_bom_price_change", "product_archive_bom_price_change_note"}
    result = {}
    with connection.cursor() as cursor:
        for table in sorted(connection.introspection.table_names(cursor)):
            if table in allowed:
                continue
            quoted = connection.ops.quote_name(table)
            cursor.execute(f"SELECT count(*), md5(coalesce(string_agg(md5(row_to_json(t)::text), '' ORDER BY md5(row_to_json(t)::text)), '')) FROM {quoted} t")
            result[table] = list(cursor.fetchone())
    result["non_target_products"] = fingerprint(normalized(list(
        ProductArchiveProduct.objects.exclude(pk__in=ids).order_by("pk").values())))
    return result


def check_after(rows, baseline, records):
    for row, before, record in zip(rows, baseline, records):
        expected = copy.deepcopy(before)
        expected["payload"] = expected_payload(before["payload"], record)
        if record["a0_price"] is not None:
            expected["updated_at"] = row["updated_at"]
        assert row == expected, f"Unexpected product change: {row['id']}"
        if record["a0_price"] is not None:
            audit = ProductArchiveHistory.objects.get(code=f"{CORRECTION_ID}:{row['id']}")
            assert audit.payload["before"] == before["payload"]["priceInfo"]
            assert audit.payload["after"] == expected["payload"]["priceInfo"]
            assert audit.payload["bom_price_change_id"], "Missing BOM history"


def run():
    plan = globals().get("CORRECTION_INPUT_PLAN") or json.loads(Path(os.environ["CORRECTION_PLAN"]).read_text())
    check_plan(plan)
    records = plan["records"]
    ids = [r["product_id"] for r in records]
    mode = os.environ.get("CORRECTION_MODE", "plan")
    assert mode in ("plan", "apply", "verify")
    with transaction.atomic():
        if mode != "apply":
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
        query = ProductArchiveProduct.objects.filter(pk__in=ids).order_by("id")
        products = list(query.select_for_update() if mode == "apply" else query)
        rows = normalized(list(ProductArchiveProduct.objects.filter(pk__in=ids).order_by("id").values()))
        assert [r["id"] for r in rows] == ids, "Missing products"
        assert not ProductArchivePriceModification.objects.filter(product_id__in=ids).exists(), "Existing price draft; review before correction"
        assert not ProductArchivePriceSubmission.objects.filter(product_id__in=ids).exists(), "Existing price submission; review before correction"
        if mode == "plan":
            for row, record in zip(rows, records):
                check_initial(row, record, plan)
            print(canonical({"correction_id": CORRECTION_ID, "plan_sha256": fingerprint(plan),
                "baseline_sha256": fingerprint(rows), "products": rows}))
            return
        baseline = globals().get("CORRECTION_INPUT_BASELINE") or json.loads(Path(os.environ["CORRECTION_BASELINE"]).read_text())
        assert baseline["correction_id"] == CORRECTION_ID
        assert baseline["plan_sha256"] == fingerprint(plan), "Plan changed"
        assert baseline["baseline_sha256"] == fingerprint(baseline["products"]), "Baseline corrupt"
        initial = baseline["products"]
        assert [r["id"] for r in initial] == ids, "Baseline product range changed"
        already = all(row["payload"] == expected_payload(before["payload"], record)
            for row, before, record in zip(rows, initial, records))
        if already or mode == "verify":
            check_after(rows, initial, records)
            print(canonical({"status": "already_applied" if already and mode == "apply" else "verified",
                "products_checked": 78, "a0_prices": 76, "a1_approved_prices": 76, "blank_rows_unchanged": 2}))
            return
        assert fingerprint(rows) == baseline["baseline_sha256"], "Live products changed; abort entire correction"
        before_others = unaffected_fingerprints(ids)
        for product, before, record in zip(products, initial, records):
            check_initial(before, record, plan)
            if record["a0_price"] is None:
                continue
            after = expected_payload(before["payload"], record)
            product.payload = after
            product.save(update_fields=["payload", "updated_at"])
            change = record_bom_price_change(product, before["payload"], after,
                changed_by=OPERATOR, changed_by_name="用户指令 / Codex 服务端维护",
                change_note="用户确认原Excel价格为A0，清空误放BOM；A1按A0÷0.93并沿用系统参考价向上取整，作为正式初始A1。")
            assert change is not None
            ProductArchiveHistory.objects.create(code=f"{CORRECTION_ID}:{product.pk}",
                target_type="product", target_id=str(product.pk), action="Excel价格口径纠正：BOM→A0，A1=A0÷0.93",
                operator=OPERATOR, time_text=timezone.now().isoformat(),
                payload={"correction_id": CORRECTION_ID, "source_sha256": SOURCE_SHA,
                    "excel_row": record["excel_row"], "before": before["payload"]["priceInfo"],
                    "after": after["priceInfo"], "bom_price_change_id": change.pk,
                    "baseline_sha256": baseline["baseline_sha256"]})
        check_after(normalized(list(ProductArchiveProduct.objects.filter(pk__in=ids).order_by("id").values())), initial, records)
        assert unaffected_fingerprints(ids) == before_others, "Unrelated data changed; roll back"
        print(canonical({"status": "applied", "products_checked": 78, "a0_prices": 76,
            "a1_approved_prices": 76, "blank_rows_unchanged": 2, "unrelated_tables_unchanged": len(before_others) - 1,
            "other_products_unchanged": True, "baseline_sha256": baseline["baseline_sha256"]}))


run()
