"""Bounded, baseline-guarded correction of the 2026-11-20 Excel price mapping.

Run through manage.py shell --no-imports with CORRECTION_PLAN,
CORRECTION_BASELINE and CORRECTION_MODE=plan|apply|verify. Files are supplied
by the archive operator; this script never reads another App's database.
The baseline contains private product payloads and belongs on the backup disk.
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
from product_archive.models import ProductArchiveHistory, ProductArchiveProduct
from product_archive.price_calculation import with_calculated_product_auto_prices

SOURCE_SHA = 'ff3402c1e53b22f995ff264cd547dd6e5159ab206fe4ff779781830d9334cd19'
CORRECTION_ID = 'COOP-BOM-20261120-016'


def canonical(value):
    return json.dumps(value, cls=DjangoJSONEncoder, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def normalized(value):
    return json.loads(canonical(value))


def fingerprint(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def expected_payload(before, record):
    after = copy.deepcopy(before)
    if record['bom_price'] is None:
        return after
    prices = dict(after.get('priceInfo') or {})
    prices['bomPrice'] = record['bom_price']
    prices['a1Approved'] = ''
    after['priceInfo'] = with_calculated_product_auto_prices(prices)
    after['priceImportCorrection'] = {
        'id': CORRECTION_ID, 'sourceSha256': SOURCE_SHA,
        'excelRow': record['excel_row'], 'from': 'a1Approved', 'to': 'bomPrice',
    }
    return after


def check_plan(plan):
    assert plan['source_sha256'] == SOURCE_SHA, 'Wrong workbook hash'
    records = plan['records']
    assert len(records) == 78 and sorted(r['product_id'] for r in records) == list(range(1182, 1260)), 'Wrong import range'
    assert sorted(r['excel_row'] for r in records) == list(range(2, 80)), 'Wrong workbook rows'
    assert [r['excel_row'] for r in records if r['bom_price'] is None] == [19, 20], 'Wrong blank rows'
    assert all(Decimal(r['bom_price']) > 0 for r in records if r['bom_price'] is not None)


def check_initial(row, record, plan):
    payload = row['payload']
    source = payload.get('importSource') or {}
    assert source.get('sourceSha256') == SOURCE_SHA, f"Source changed: {row['id']}"
    assert source.get('excelRow') == record['excel_row'], f"Row changed: {row['id']}"
    assert source.get('batchCode') == plan['batch_code'], f"Batch changed: {row['id']}"
    assert row.get('deleted_at') is None, f"Product deleted: {row['id']}"
    assert not payload.get('priceImportCorrection'), f"Already corrected: {row['id']}"
    prices = payload.get('priceInfo') or {}
    assert prices.get('bomPrice') in (None, ''), f"BOM maintained after import: {row['id']}"
    original = prices.get('a1Approved')
    if record['bom_price'] is None:
        assert original in (None, ''), f"Blank A1 maintained: {row['id']}"
    else:
        assert Decimal(str(original)) == Decimal(record['bom_price']), f"A1 maintained after import: {row['id']}"


def check_after(rows, baseline, records):
    for row, before, record in zip(rows, baseline, records):
        expected = copy.deepcopy(before)
        expected['payload'] = expected_payload(before['payload'], record)
        if record['bom_price'] is not None:
            expected['updated_at'] = row['updated_at']
        assert row == expected, f"Unexpected post-correction change: {row['id']}"
        if record['bom_price'] is not None:
            code = f"{CORRECTION_ID}:{row['id']}"
            audit = ProductArchiveHistory.objects.get(code=code)
            assert audit.payload['before'] == before['payload']['priceInfo']
            assert audit.payload['after'] == expected['payload']['priceInfo']
            assert audit.payload['bom_price_change_id'], 'Missing BOM history'


def run():
    plan = json.loads(Path(os.environ['CORRECTION_PLAN']).read_text())
    check_plan(plan)
    records = sorted(plan['records'], key=lambda r: r['product_id'])
    ids = [r['product_id'] for r in records]
    mode = os.environ.get('CORRECTION_MODE', 'plan')
    assert mode in ('plan', 'apply', 'verify')
    with transaction.atomic():
        if mode != 'apply':
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION READ ONLY')
        query = ProductArchiveProduct.objects.filter(pk__in=ids).order_by('id')
        if mode == 'apply':
            query = query.select_for_update()
        products = list(query)
        rows = normalized(list(ProductArchiveProduct.objects.filter(pk__in=ids).order_by('id').values()))
        assert [row['id'] for row in rows] == ids, 'Missing products'
        if mode == 'plan':
            for row, record in zip(rows, records):
                check_initial(row, record, plan)
            print(canonical({'correction_id': CORRECTION_ID, 'plan_sha256': fingerprint(plan),
                'baseline_sha256': fingerprint(rows), 'products': rows}))
            return
        baseline = json.loads(Path(os.environ['CORRECTION_BASELINE']).read_text())
        assert baseline['plan_sha256'] == fingerprint(plan), 'Plan changed'
        assert baseline['baseline_sha256'] == fingerprint(baseline['products']), 'Baseline corrupt'
        initial = baseline['products']
        already = all(row['payload'] == expected_payload(before['payload'], record)
            for row, before, record in zip(rows, initial, records))
        if already or mode == 'verify':
            check_after(rows, initial, records)
            print(canonical({'status': 'already_applied' if already and mode == 'apply' else 'verified',
                'products_checked': 78, 'bom_prices': 76, 'blank_rows_unchanged': 2,
                'baseline_sha256': baseline['baseline_sha256']}))
            return
        assert fingerprint(rows) == baseline['baseline_sha256'], 'Live products changed since baseline; abort entire correction'
        for product, before, record in zip(products, initial, records):
            check_initial(before, record, plan)
            if record['bom_price'] is None:
                continue
            after = expected_payload(before['payload'], record)
            product.payload = after
            product.save(update_fields=['payload', 'updated_at'])
            change = record_bom_price_change(product, before['payload'], after,
                changed_by='maintenance:MJ-20261120-016', changed_by_name='授权价格口径纠正',
                change_note='用户确认原Excel表内数值为BOM价；将该行误导入的A1移至BOM，保留系数，清空误写A1并重算自动价。')
            assert change is not None
            ProductArchiveHistory.objects.create(code=f'{CORRECTION_ID}:{product.pk}',
                target_type='product', target_id=str(product.pk), action='Excel价格口径纠正：A1→BOM',
                operator='maintenance:MJ-20261120-016', time_text=timezone.now().isoformat(),
                payload={'correction_id': CORRECTION_ID, 'source_sha256': SOURCE_SHA,
                    'excel_row': record['excel_row'], 'before': before['payload']['priceInfo'],
                    'after': after['priceInfo'], 'bom_price_change_id': change.pk,
                    'baseline_sha256': baseline['baseline_sha256']})
        after_rows = normalized(list(ProductArchiveProduct.objects.filter(pk__in=ids).order_by('id').values()))
        check_after(after_rows, initial, records)
        print(canonical({'status': 'applied', 'products_checked': 78, 'bom_prices': 76,
            'blank_rows_unchanged': 2, 'baseline_sha256': baseline['baseline_sha256']}))


run()
