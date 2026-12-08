"""Large targeted reads keep one warehouse snapshot and bounded local queries."""
import io
import json
import os
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.db import connection
from django.test import SimpleTestCase
from django.test.utils import CaptureQueriesContext

from .base import ProcurementTests
from .test_parts_planning import PartsPlanningFixtures
from ..catalogs.models import Item
from ..inventory.models import WarehouseInventoryFact
from ..shared.errors import DomainError
from ..warehouse_sync.client import WarehouseClient
from ..warehouse_sync.live_inventory import read_inventory
from ..warehouse_sync.summary_reader import read_summary


class LargeBomInventoryReadTests(PartsPlanningFixtures, ProcurementTests):
    def catalog(self, size=32284):
        items = [self.item, *Item.objects.bulk_create([Item(code=f'BOM-{i:04}', name=f'测试零件{i}',
            unit='件', created_by_user_id='test') for i in range(200)])]
        self.remote.items = lambda: items
        response = self.remote.page('inventory-summary', None)
        rows = response['items']
        for index in range(len(rows)+1, size+1):
            rows.append({**rows[0], 'code': f'OTHER-{index}', 'materialId': str(index), 'positions': []})
        return items, response

    def paged(self, response, *, change=None):
        calls = []
        def page(resource, ledger=None, cursor=None, *, filters=None):
            self.assertEqual(resource, 'inventory-summary')
            self.assertIsNone(filters, '大 BOM 必须继续完整读取同一快照，不能拼接分时库存')
            offset = int(cursor or 0)
            calls.append(offset)
            rows = response['items'][offset:offset+500]
            result = {**response, 'items': rows,
                'nextCursor': str(offset+500) if offset+500 < len(response['items']) else None}
            return change(result, offset) if change else result
        return page, calls

    def test_32284_catalog_returns_only_201_requested_items_and_batches_identity_checks(self):
        items, response = self.catalog()
        page, calls = self.paged(response)
        with patch('procurement_management_api.warehouse_sync.client.WarehouseClient.page', side_effect=page), \
                CaptureQueriesContext(connection) as queries:
            result = read_inventory(self.ledger.pk, [item.pk for item in items])
        self.assertEqual(len(result['rows']), 201)
        self.assertEqual({row['code'] for row in result['rows']}, {item.code for item in items})
        self.assertEqual(len(calls), 65)
        self.assertEqual(result['sourceSnapshotId'], response['snapshotId'])
        self.assertFalse(result['full'])
        self.assertLessEqual(len(queries), 4, '映射校验不能逐物料访问数据库')
        self.assertFalse(WarehouseInventoryFact.objects.exists(), '读取不得提前写入部分结果')

    def test_200_materials_still_use_the_targeted_contract(self):
        items, response = self.catalog(501)
        selected = items[:200]
        codes = {item.code for item in selected}
        response['items'] = [row for row in response['items'] if row['code'] in codes]
        with patch('procurement_management_api.warehouse_sync.client.WarehouseClient.page',
                   return_value=response) as page:
            result = read_inventory(self.ledger.pk, [item.pk for item in selected])
        self.assertEqual(len(result['rows']), 200)
        self.assertEqual(page.call_args.kwargs['filters'], {'materialCodes': sorted(codes)})
        self.assertEqual(page.call_count, 1)

    def test_duplicate_in_an_unrequested_later_page_is_rejected(self):
        items, response = self.catalog(1001)
        response['items'][500] = response['items'][300]
        page, _ = self.paged(response)
        with patch('procurement_management_api.warehouse_sync.client.WarehouseClient.page', side_effect=page), \
                self.assertRaises(DomainError) as caught:
            read_summary([item.pk for item in items])
        self.assertEqual(caught.exception.code, 'WAREHOUSE_INVALID_RESPONSE')

    def test_changed_snapshot_or_content_cannot_be_mixed_across_pages(self):
        items, response = self.catalog(501)
        for field in ('snapshotId', 'contentSignature', 'asOf', 'scopeSignature'):
            with self.subTest(field=field):
                def change(page, offset):
                    return {**page, field: 'changed'} if offset else page
                page, _ = self.paged(response, change=change)
                with patch('procurement_management_api.warehouse_sync.client.WarehouseClient.page', side_effect=page), \
                        self.assertRaises(DomainError):
                    read_summary([item.pk for item in items])
        self.assertFalse(WarehouseInventoryFact.objects.exists())

    def test_partial_failure_never_returns_a_partial_read(self):
        items, response = self.catalog(501)
        def change(page, offset):
            if offset:
                raise DomainError('游标已过期', code='SNAPSHOT_EXPIRED', status=409)
            return page
        page, _ = self.paged(response, change=change)
        with patch('procurement_management_api.warehouse_sync.client.WarehouseClient.page', side_effect=page), \
                self.assertRaises(DomainError) as caught:
            read_inventory(self.ledger.pk, [item.pk for item in items])
        self.assertEqual(caught.exception.code, 'SNAPSHOT_EXPIRED')
        self.assertFalse(WarehouseInventoryFact.objects.exists())

    def test_missing_requested_material_stays_unmatched_instead_of_becoming_zero_stock(self):
        items, response = self.catalog(501)
        response['items'] = [row for row in response['items'] if row['code'] != items[0].code]
        page, _ = self.paged(response)
        with patch('procurement_management_api.warehouse_sync.client.WarehouseClient.page', side_effect=page), \
                self.assertRaises(DomainError) as caught:
            read_inventory(self.ledger.pk, [item.pk for item in items])
        self.assertEqual(caught.exception.code, 'WAREHOUSE_MATERIAL_UNBOUND')


class SummaryPageSizeTests(SimpleTestCase):
    def test_summary_uses_documented_500_row_pages_and_other_resources_keep_their_size(self):
        payload = json.dumps({'ok': True, 'items': [], 'nextCursor': None,
                              'scopeSignature': 'test-scope'}).encode()
        with patch.dict(os.environ, {'AUTH_SERVICE_INTROSPECTION_SECRET': 'isolated-test-only',
                                      'AUTH_SERVICE_INTROSPECTION_SECRET_FILE': ''}), \
                patch('urllib.request.urlopen', side_effect=lambda *a, **kw: io.BytesIO(payload)) as fetch:
            WarehouseClient().page('inventory-summary')
            WarehouseClient().page('inventory', 'test-ledger')
        urls = [parse_qs(urlsplit(call.args[0].full_url).query) for call in fetch.call_args_list]
        self.assertEqual([url['limit'] for url in urls], [['500'], ['200']])
        self.assertNotIn('ledgerId', urls[0])
