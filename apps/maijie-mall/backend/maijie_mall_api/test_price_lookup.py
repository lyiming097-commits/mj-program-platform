import json
import tempfile
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.test import TestCase
from openpyxl import Workbook

from .fallback_prices import activate_fallback_batch, parse_fallback_workbook
from .models import FallbackMaterialPrice, FallbackPriceBatch
from .price_lookup import lookup_prices
from .product_source import ProductSourceError


def archive_response(codes, found=None):
    found = found or {}
    return {'ok': True, 'schema_version': 1, 'items': [
        {'kingdee_code': code, 'found': code in found, **({'product_archive_id': index + 1,
         'archive_updated_at': '2026-11-13T00:00:00Z', 'prices': found[code]} if code in found else {})}
        for index, code in enumerate(codes)
    ]}


class PriceLookupTests(TestCase):
    def setUp(self):
        self.batch = FallbackPriceBatch.objects.create(source_file='测试.xlsx', source_sha256='a' * 64,
                                                     sheet_name='备用库物料', source_row_count=4, is_active=True)
        for code in ['ARCHIVE', 'FALLBACK', 'CONFLICT']:
            FallbackMaterialPrice.objects.create(batch=self.batch, kingdee_code=code,
                prices={'a1_price': '12.3456', 'a0_price': '0', 'tax_cost': '999'}, source_rows=[2],
                conflicts={'a1_price': [{'row': 2, 'value': '12'}, {'row': 3, 'value': '13'}]} if code == 'CONFLICT' else {})

    @patch('maijie_mall_api.price_lookup._request_json')
    def test_archive_priority_including_null_zero_and_fallback_field_conflict(self, request):
        request.side_effect = lambda _path, data: archive_response(data['kingdeeCodes'], {
            'ARCHIVE': {'a1_price': None, 'a0_price': '0', 'bom_price': '7.00'},
        })
        result = lookup_prices(['ARCHIVE', 'FALLBACK', 'CONFLICT', 'MISSING', 'FALLBACK', ''])
        self.assertEqual(request.call_count, 1)
        self.assertEqual(result['ARCHIVE']['status'], 'archive')
        self.assertIsNone(result['ARCHIVE']['prices']['a1_price'])
        self.assertEqual(result['ARCHIVE']['prices']['a0_price'], 0)
        self.assertEqual(result['ARCHIVE']['prices']['bom_price'], Decimal('7.00'))
        self.assertEqual(result['FALLBACK']['prices']['a1_price'], Decimal('12.35'))
        self.assertEqual(result['FALLBACK']['prices']['bom_price'], Decimal('999.00'))
        self.assertIsNone(result['CONFLICT']['prices']['a1_price'])
        self.assertEqual(result['CONFLICT']['prices']['a0_price'], 0)
        self.assertEqual(result['MISSING']['status'], 'unmatched')
        self.assertEqual(result['FALLBACK']['source']['source_sha256'], 'a' * 64)

    @patch('maijie_mall_api.price_lookup._request_json')
    def test_fallback_tax_cost_supplies_bom_with_rounding_zero_missing_and_conflicts(self, request):
        request.side_effect = lambda _path, data: archive_response(data['kingdeeCodes'])
        material = self.batch.materials.get(kingdee_code='FALLBACK')
        for value, expected in [('1.6046', '1.60'), ('1.7628', '1.76'), ('5.763', '5.76'),
                                ('1.005', '1.01'), ('0', '0.00'), (None, None), ('', None)]:
            with self.subTest(tax_cost=value):
                material.prices['tax_cost'] = value
                material.save(update_fields=['prices'])
                result = lookup_prices(['FALLBACK'])['FALLBACK']
                self.assertEqual(result['prices']['bom_price'], Decimal(expected) if expected is not None else None)
                self.assertEqual(result['conflicts'], [])
        material.prices.pop('tax_cost')
        material.save(update_fields=['prices'])
        self.assertIsNone(lookup_prices(['FALLBACK'])['FALLBACK']['prices']['bom_price'])
        material.prices['tax_cost'] = '1.60'
        material.conflicts = {'tax_cost': [{'row': 2, 'value': '1.60'}, {'row': 3, 'value': '1.76'}]}
        material.save(update_fields=['prices', 'conflicts'])
        result = lookup_prices(['FALLBACK'])['FALLBACK']
        self.assertIsNone(result['prices']['bom_price'])
        self.assertEqual(result['conflicts'], ['bom_price'])
        self.assertEqual(result['prices']['a1_price'], Decimal('12.35'))
        self.assertEqual(result['prices']['a0_price'], 0)

    @patch('maijie_mall_api.price_lookup._request_json')
    def test_archive_missing_bom_does_not_use_fallback_tax_cost(self, request):
        request.side_effect = lambda _path, data: archive_response(data['kingdeeCodes'], {
            'ARCHIVE': {'a1_price': '12', 'a0_price': '10', 'bom_price': None},
        })
        result = lookup_prices(['ARCHIVE'])['ARCHIVE']
        self.assertEqual(result['status'], 'archive')
        self.assertIsNone(result['prices']['bom_price'])

    @patch('maijie_mall_api.price_lookup._request_json')
    def test_all_batches_must_succeed_and_response_must_cover_every_code(self, request):
        request.side_effect = lambda _path, data: archive_response(data['kingdeeCodes'])
        self.assertEqual(len(lookup_prices([f'CODE-{i}' for i in range(401)])), 401)
        self.assertEqual(request.call_count, 3)
        for response in [{'schema_version': 1, 'items': []}, {'schema_version': 0, 'items': []},
                         archive_response(['OTHER']), archive_response(['FALLBACK', 'FALLBACK'])]:
            request.side_effect = None; request.return_value = response
            with self.assertRaises(ProductSourceError):
                lookup_prices(['FALLBACK'])
        request.side_effect = ProductSourceError('上游超时')
        with self.assertRaises(ProductSourceError):
            lookup_prices(['FALLBACK'])

    def workbook(self, folder, rows):
        book = Workbook(); sheet = book.active; sheet.title = '备用库物料'
        sheet.append(['产品长代码', '产品名称', '规格型号', '单位', '物料属性', '含税成本', '含税A0', 'A1'])
        for row in rows: sheet.append(row)
        path = Path(folder) / '测试.xlsx'; book.save(path); book.close()
        return path

    def test_workbook_preserves_precision_conflicts_zero_and_idempotent_activation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.workbook(folder, [
                ['001.02', '设备', 'M', '台', '外购产品', 688, 688, 722.4],
                ['001.02', '设备', 'M', '台', '外购产品', 688, 688, 724.210526315789],
                ['ZERO', '设备', 'M', '台', '外购产品', 0, 0, 0],
                ['EMPTY', '设备', 'M', '台', '自制产品', None, None, None],
            ])
            parsed = parse_fallback_workbook(path)
            self.assertEqual(FallbackPriceBatch.objects.count(), 1)  # preview does not write
            self.assertEqual(parsed['source_row_count'], 4)
            self.assertEqual(parsed['materials'][0]['prices']['a0_price'], '688')
            self.assertIsNone(parsed['materials'][0]['prices']['a1_price'])
            self.assertEqual(parsed['materials'][0]['conflicts']['a1_price'][1]['value'], '724.210526315789')
            batch, created = activate_fallback_batch(parsed)
            again, recreated = activate_fallback_batch(parsed)
            self.assertTrue(created); self.assertFalse(recreated); self.assertEqual(batch.pk, again.pk)
            self.assertEqual(FallbackPriceBatch.objects.filter(is_active=True).count(), 1)
            self.assertEqual(batch.materials.count(), 3)
            self.assertEqual(batch.materials.get(kingdee_code='ZERO').prices['a1_price'], '0')
            self.assertIsNone(batch.materials.get(kingdee_code='EMPTY').prices['a1_price'])

    def test_invalid_cells_and_numeric_codes_fail_before_writes(self):
        with tempfile.TemporaryDirectory() as folder:
            for code, price in [(123, 10), ('A', '#VALUE!'), ('A', '-1'), ('A', 'NaN')]:
                path = self.workbook(folder, [[code, '设备', 'M', '台', '外购产品', 10, 10, price]])
                with self.assertRaises(ValueError): parse_fallback_workbook(path)
            self.assertEqual(FallbackPriceBatch.objects.count(), 1)
