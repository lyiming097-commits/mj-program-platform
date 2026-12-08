from datetime import date
from decimal import Decimal

from django.db import connection
from django.test.utils import CaptureQueriesContext

from .base import ProcurementTests
from .material_archive_fixture import MaterialArchiveFixtureMixin, bind_material
from ..access.models import BusinessRoleRule
from ..catalogs.models import Item, Supplier
from ..product_sync.models import ProductSyncBinding
from ..supplier_relations.supply_models import SupplierSupply
from ..supplier_relations import material_directory


class MaterialSupplierDirectoryTests(MaterialArchiveFixtureMixin, ProcurementTests):
    def supply(self, supplier=None, item=None, **kwargs):
        return SupplierSupply.objects.create(supplier=supplier or self.profile.supplier,
            item=item, kind='purchase', created_by_user_id='manager', **kwargs)

    def read(self, **params):
        return self.api('get', 'supplier-relations/materials', params, user='buyer')

    def test_archive_binding_controls_scope_even_for_shared_product_identities(self):
        product = Item.objects.create(code='PRODUCT-ONLY', name='独立产品', unit='台', kind='finished',
            origin='product_archive', default_supply='buy', created_by_user_id='manager')
        manual = Item.objects.create(code='MANUAL', name='采购自建物料', unit='件', kind='material',
            origin='procurement_manual', default_supply='buy', created_by_user_id='manager')
        self.supply(item=product)
        self.supply(item=manual)
        self.assertEqual([row['itemId'] for row in self.read()['items']], [str(self.item.pk)])
        for params in [dict(q='独立产品'), dict(itemCode='PRODUCT-ONLY'),
                       dict(supplier=self.profile.supplier.name), dict(kind='purchase'),
                       dict(enabled=True), dict(supplierCountMin=1)]:
            self.assertEqual(self.read(**params)['total'], 0, params)
        # Neither a historical kind/origin nor a product binding excludes a real material.
        now = bind_material(product).observed_revision
        ProductSyncBinding.objects.create(source_product_id=9001, item=product, observed_at=now,
            observed_revision='a' * 64, status='ready')
        self.assertEqual(self.read(itemCode='PRODUCT-ONLY')['total'], 1)
        self.assertEqual(self.read(supplier=self.profile.supplier.name)['total'], 1)
        self.assertEqual(Item.objects.count(), 3)
        self.assertEqual(SupplierSupply.objects.count(), 2)

    def test_external_catalog_zero_suppliers_and_inactive_items_remain_visible(self):
        self.item.enabled = False
        self.item.save()
        empty = self.read()['items'][0]
        self.assertEqual(empty['itemId'], str(self.item.pk))
        self.assertFalse(empty['itemEnabled'])
        self.assertEqual((empty['supplierCount'], empty['enabledSupplierCount'], empty['supplies']), (0, 0, []))
        self.assertEqual(self.read(enabled=True)['total'], 0)
        self.assertEqual(self.read(kind='purchase')['total'], 0)

    def test_only_external_materials_remain_in_counts_filters_and_pages(self):
        outsourced = self.archive_item(code='OUTSOURCE', name='委外物料', unit='件', kind='material',
            default_supply='outsource', enabled=False, created_by_user_id='manager')
        made = self.archive_item(code='MAKE', name='自制物料', unit='件', kind='material',
            default_supply='make', created_by_user_id='manager')
        undecided = self.archive_item(code='UNDECIDED', name='待定物料', unit='件', kind='finished',
            default_supply='pending', created_by_user_id='manager')
        self.supply(item=self.item)
        made_supply = self.supply(item=made)
        self.supply(item=undecided)
        self.supply(source_item_code='LEGACY', source_item_name='待关联来源物料', source_unit='件')

        pages = [self.read(pageSize=1, page=index) for index in (1, 2)]
        self.assertTrue(all((page['total'], page['totalPages']) == (2, 2) for page in pages))
        self.assertEqual({row['itemId'] for page in pages for row in page['items']},
                         {str(self.item.pk), str(outsourced.pk)})
        self.assertEqual(self.read(supplierCountMax=0)['items'][0]['itemId'], str(outsourced.pk))
        self.assertEqual(self.read(association='inactive')['items'][0]['itemId'], str(outsourced.pk))
        self.assertEqual(self.read(association='pending')['total'], 0)
        for params in [dict(q='自制'), dict(itemCode='MAKE'), dict(itemName='待定'),
                       dict(supplier=self.profile.supplier.name, itemCode='MAKE'),
                       dict(kind='purchase', enabled=True, itemCode='MAKE')]:
            with self.subTest(params=params):
                self.assertEqual(self.read(**params)['total'], 0)

        # Directory visibility must not delete existing supply or historical data.
        self.assertTrue(SupplierSupply.objects.filter(pk=made_supply.pk, item=made).exists())

    def test_distinct_suppliers_multiple_kinds_disabled_and_prices(self):
        second = Supplier.objects.create(code='S2', name='另一供应商', created_by_user_id='manager')
        self.supply(item=self.item, reference_price=Decimal('0'), reference_price_date=date(2026, 1, 1))
        SupplierSupply.objects.create(supplier=self.profile.supplier, item=self.item, kind='outsource', created_by_user_id='manager')
        self.supply(supplier=second, item=self.item, enabled=False, reference_price_conflict=True)
        group = self.read()['items'][0]
        self.assertEqual((group['supplierCount'], group['enabledSupplierCount']), (2, 1))
        self.assertEqual(len(group['supplies']), 3)
        self.assertEqual({r['referencePriceStatus'] for r in group['supplies']}, {'available', 'empty', 'conflict'})
        self.assertEqual(next(r['referencePrice'] for r in group['supplies'] if r['referencePriceStatus'] == 'available'), '0.0000')
        self.assertEqual(self.read(enabled=False)['items'][0]['supplierCount'], 1)
        self.assertEqual(self.read(kind='outsource')['items'][0]['supplierCount'], 1)
        filtered = self.read(supplier='另一')['items'][0]
        self.assertEqual((filtered['supplierCount'], filtered['enabledSupplierCount']), (1, 0))
        self.assertEqual(filtered['supplies'][0]['supplierId'], str(second.pk))

    def test_pending_sources_are_retained_but_not_catalog_materials(self):
        second = Supplier.objects.create(code='S2', name='另一供应商', created_by_user_id='manager')
        source = dict(source_item_code=self.item.code, source_item_name=self.item.name, source_model='', source_unit=self.item.unit)
        self.supply(**source)
        self.supply(supplier=second, **source)
        self.supply(**{**source, 'source_unit':'套'})
        self.supply(supplier=second, **{**source, 'source_model':'不同规格', 'source_unit':'套'})
        groups = self.read()['items']
        self.assertEqual(len(groups), 1)
        pending = self.read(association='pending')['items']
        self.assertEqual(pending, [])
        self.assertEqual(SupplierSupply.objects.filter(item__isnull=True).count(), 4)
        self.assertEqual(groups[0]['supplierCount'], 0)
        self.assertEqual(self.read(association='linked')['total'], 1)
        self.assertEqual(self.read(q='不同规格')['total'], 0)

    def test_material_identity_unit_and_group_pagination_never_split_children(self):
        other = self.archive_item(code=self.item.code, name='相同编码不同单位', unit='套', kind='material', default_supply='buy', created_by_user_id='manager')
        for index in range(25):
            supplier = Supplier.objects.create(code=f'S{index}', name=f'供货方{index:02}', created_by_user_id='manager')
            self.supply(supplier=supplier, item=self.item)
        first = self.read(pageSize=1, page=1)
        second = self.read(pageSize=1, page=2)
        self.assertEqual((first['total'], second['total']), (2, 2))
        all_groups = first['items'] + second['items']
        self.assertEqual({g['itemId'] for g in all_groups}, {str(self.item.pk), str(other.pk)})
        self.assertEqual(sorted(len(g['supplies']) for g in all_groups), [0, 25])

    def test_business_roles_proxy_revocation_and_features(self):
        for user in ['manager', 'supervisor', 'buyer']:
            self.api('get', 'supplier-relations/materials', user=user)
            access = self.api('get', 'access/me', user=user)
            self.assertTrue(access['features']['materialSupplierDirectory'])
            self.assertTrue(access['features']['supplierRelationHeaderFilters'])
            bootstrap = self.api('get', 'bootstrap', user=user)
            self.assertTrue(bootstrap['access']['features']['materialSupplierDirectory'])
            self.assertTrue(bootstrap['access']['features']['supplierRelationHeaderFilters'])
        self.api('get', 'supplier-relations/materials', user='outsider', status=403)
        self.api('get', 'supplier-relations/materials', user='outsider', actor='manager', status=403)
        self.api('get', 'supplier-relations/materials', user='buyer', actor='manager')
        BusinessRoleRule.objects.filter(target_id='buyer').delete()
        self.api('get', 'supplier-relations/materials', user='buyer', status=403)

    def test_query_count_is_bounded_for_10_579_and_1000_materials(self):
        ctx = self.ctx('buyer')
        measured = []
        for count in [10, 579, 1000]:
            existing = Item.objects.count()
            Item.objects.bulk_create([Item(code=f'PERF-{index:04}', name=f'物料{index}', unit='件', kind='material', default_supply='buy',
                                           created_by_user_id='manager') for index in range(existing, count)])
            for item in Item.objects.filter(material_binding__isnull=True):
                bind_material(item)
            with CaptureQueriesContext(connection) as queries:
                groups, supplies = material_directory.query(ctx, {})
                self.assertEqual(groups.count(), count)
                page = list(groups[:20])
                material_directory.prepare_page(page, supplies)
                result = [material_directory.material_row(row) for row in page]
                self.assertEqual(len(result), min(count, 20))
            measured.append(len(queries))
        self.assertEqual(measured, [3, 3, 3])

    def test_query_validation_and_single_supplier_overview_capability(self):
        self.api('get', 'supplier-relations/materials', {'pageSize':101}, status=400)
        self.api('get', 'supplier-relations/materials', {'enabled':'unknown'}, status=400)
        overview = self.api('get', f'supplier-relations/{self.profile.supplier_id}/overview')['item']
        self.assertEqual(overview['supplier']['id'], str(self.profile.supplier_id))
        self.assertEqual(overview['capabilities']['sharedSupplierRelations'], 1)
        self.assertTrue(overview['capabilities']['canMaintainDefaultsAndAgreements'])

    def test_supplier_without_cooperation_profile_is_readable(self):
        supplier = Supplier.objects.create(code='BARE', name='尚未登记供货范围', created_by_user_id='manager')
        for suffix in ['overview', 'orders', 'records']:
            data = self.api('get', f'supplier-relations/{supplier.pk}/{suffix}', user='buyer')['item']
            if suffix == 'overview':
                self.assertFalse(data['capabilities']['canMaintainDefaultsAndAgreements'])
        self.api('get', f'supplier-relations/{supplier.pk}/overview', user='outsider', status=403)

    def test_independent_text_columns_and_material_states(self):
        self.item.model = 'MODEL-A'
        self.item.specification = '600×400'
        self.item.save()
        self.supply(source_item_code='OLD', source_item_name='来源物料', source_model='MODEL-B', source_unit='套')
        for params in [dict(itemCode=self.item.code), dict(itemName=self.item.name),
                       dict(model='600×400'), dict(model='MODEL-A'), dict(unit='件')]:
            with self.subTest(params=params):
                result = self.read(**params)
                self.assertEqual(result['total'], 1)
                self.assertEqual(result['items'][0]['itemId'], str(self.item.pk))
        self.assertEqual(self.read(itemCode=self.item.name)['total'], 0)
        self.assertEqual(self.read(itemName=self.item.code)['total'], 0)
        self.assertEqual(self.read(itemCode='OLD', itemName='来源', model='MODEL-B', unit='套')['total'], 0)
        self.assertEqual(self.read(association='active')['total'], 1)
        self.item.enabled = False
        self.item.save()
        self.assertEqual(self.read(association='active')['total'], 0)
        self.assertEqual(self.read(association='inactive')['total'], 1)
        self.assertEqual(self.read(association='linked')['total'], 1)  # Old deep links retain their meaning.
        self.assertEqual(self.read(association='pending')['total'], 0)

    def test_supplier_count_range_distinct_kinds_pending_and_zero(self):
        second = Supplier.objects.create(code='S2', name='另一供应商', created_by_user_id='manager')
        self.supply(item=self.item)
        self.supply(supplier=second, item=self.item, enabled=False)
        SupplierSupply.objects.create(supplier=self.profile.supplier, item=self.item, kind='outsource', created_by_user_id='manager')
        source = dict(source_item_code='OLD', source_item_name='来源', source_model='MODEL', source_unit='件')
        self.supply(**source)
        self.supply(supplier=second, **source)
        self.supply(**{**source, 'source_unit':'套'})
        empty = self.archive_item(code='EMPTY', name='无供货物料', unit='件', kind='material', default_supply='buy', created_by_user_id='manager')
        self.assertEqual(self.read(supplierCountMin=2, supplierCountMax=2)['total'], 1)
        self.assertEqual(self.read(association='pending', supplierCountMin=2)['items'], [])
        zeros = self.read(supplierCountMax=0)['items']
        self.assertEqual([row['itemId'] for row in zeros], [str(empty.pk)])
        filtered = self.read(enabled=True, supplierCountMin=1, supplierCountMax=1)
        self.assertEqual(filtered['total'], 1)
        self.assertTrue(all(row['supplierCount'] == 1 for row in filtered['items']))
        self.assertEqual(self.read(supplier='另一', supplierCountMin=2)['total'], 0)

    def test_price_and_date_ranges_filter_same_supply_and_keep_zero(self):
        second = Supplier.objects.create(code='S2', name='另一供应商', created_by_user_id='manager')
        zero = self.supply(item=self.item, reference_price=Decimal('0'), reference_price_date=date(2026, 1, 1))
        self.supply(supplier=second, item=self.item, reference_price=Decimal('12.3456'), reference_price_date=date(2026, 2, 1))
        self.supply(source_item_code='OLD', source_item_name='来源', source_model='', source_unit='件',
                    reference_price=Decimal('0'), reference_price_date=date(2026, 1, 1))
        self.supply(source_item_code='CONFLICT', source_item_name='待确认', source_unit='件', reference_price_conflict=True)
        filtered = self.read(referencePriceMin='0.0000', referencePriceMax='0.0000',
                             referencePriceDateFrom='2026-01-01', referencePriceDateTo='2026-01-01')
        self.assertEqual(filtered['total'], 1)
        self.assertTrue(all(row['supplierCount'] == 1 for row in filtered['items']))
        linked = next(row for row in filtered['items'] if row['itemId'])
        self.assertEqual([row['id'] for row in linked['supplies']], [str(zero.pk)])
        self.assertEqual(self.read(referencePriceMax='0', referencePriceDateFrom='2026-02-01')['total'], 0)
        self.assertEqual(self.read(referencePriceMin='12.3456', referencePriceMax='12.3456')['total'], 1)
        self.assertEqual(self.read(referencePriceDateTo='2025-12-31')['total'], 0)

    def test_filter_before_pagination_and_counts_match_full_result(self):
        for index in range(24):
            item = self.archive_item(code=f'PAGE-{index:02}', name='分页筛选物料', unit='套', kind='material', default_supply='buy', created_by_user_id='manager')
            self.supply(item=item, reference_price=Decimal(index), reference_price_date=date(2026, 1, 1))
        params = dict(itemName='分页筛选', unit='套', supplierCountMin=1, referencePriceMin='20', pageSize=2)
        first, second = self.read(**params, page=1), self.read(**params, page=2)
        self.assertEqual((first['total'], second['total'], first['totalPages']), (4, 4, 2))
        self.assertEqual([r['itemCode'] for r in first['items'] + second['items']], ['PAGE-20', 'PAGE-21', 'PAGE-22', 'PAGE-23'])

    def test_supply_detail_price_date_and_note_filters(self):
        row = self.supply(item=self.item, reference_price=Decimal('0'), reference_price_date=date(2026, 1, 1), note='需要冷链运输')
        self.supply(source_item_code='OTHER', source_item_name='来源', source_unit='件', reference_price=Decimal('9.9999'), note='一般运输')
        result = self.api('get', 'supplier-relations/supplies', dict(supplierId=str(self.profile.supplier_id),
            referencePriceMin='0', referencePriceMax='0', referencePriceDateFrom='2026-01-01', referencePriceDateTo='2026-01-01', note='冷链'), user='buyer')
        self.assertEqual(result['total'], 1)
        self.assertEqual(result['items'][0]['id'], str(row.pk))
        self.assertEqual(self.api('get', 'supplier-relations/supplies', dict(referencePriceMin='1', note='冷链'), user='buyer')['total'], 0)

    def test_range_validation_on_both_endpoints(self):
        invalid = [dict(referencePriceMin='2', referencePriceMax='1'), dict(referencePriceMin='-1'),
                   dict(referencePriceMin='NaN'), dict(referencePriceMin='1.23456'),
                   dict(referencePriceDateFrom='2026-02-30'),
                   dict(referencePriceDateFrom='2026-02-01', referencePriceDateTo='2026-01-01')]
        for endpoint in ['supplier-relations/materials', 'supplier-relations/supplies']:
            for params in invalid:
                with self.subTest(endpoint=endpoint, params=params):
                    self.api('get', endpoint, params, status=400)
        for params in [dict(supplierCountMin=-1), dict(supplierCountMin='0.5'), dict(supplierCountMin=2, supplierCountMax=1)]:
            self.api('get', 'supplier-relations/materials', params, status=400)

    def test_filtered_queries_remain_batched(self):
        self.supply(item=self.item, reference_price=Decimal('0'))
        self.supply(source_item_code='OLD', source_item_name='来源', source_unit='件', reference_price=Decimal('0'))
        ctx = self.ctx('buyer')
        with CaptureQueriesContext(connection) as queries:
            groups, supplies = material_directory.query(ctx, {'supplierCountMin':1, 'referencePriceMax':Decimal('0')})
            self.assertEqual(groups.count(), 1)
            page = list(groups[:20])
            material_directory.prepare_page(page, supplies)
        self.assertEqual(len(queries), 3)

    def test_unit_candidates_are_distinct_paged_scoped_and_exact(self):
        self.item.unit='米'
        self.item.save(update_fields=['unit'])
        self.supply(item=self.item)
        other=self.archive_item(code='FILTER-MM',name='毫米物料',unit='毫米',kind='material',default_supply='buy',created_by_user_id='manager')
        self.supply(item=other)
        path='supplier-relations/materials/filter-options'
        options=self.api('get',path,{'field':'unitExact','unitExact':'不存在','pageSize':1},user='buyer')
        second=self.api('get',path,{'field':'unitExact','optionPage':2,'pageSize':1},user='buyer')
        self.assertEqual(options['total'],2)
        self.assertEqual({x['value'] for x in options['items']+second['items']},{'米','毫米'})
        self.assertEqual(self.read(unitExact='米')['total'],1)
        self.assertEqual(self.read(unit='米')['total'],2)
        scoped=self.api('get',path,{'field':'unitExact','itemCode':'FILTER-MM'},user='buyer')
        self.assertEqual(scoped['items'],[{'value':'毫米','label':'毫米'}])
        supplies='supplier-relations/supplies'
        self.assertEqual(self.api('get',supplies,{'unitExact':'米'},user='buyer')['total'],1)
        selected=self.api('get',supplies+'/filter-options',{'field':'unitExact','supplierId':str(self.profile.supplier_id),'unit':'不存在'},user='buyer')
        self.assertEqual(selected['total'],2)
        self.assertEqual(self.api('get',supplies+'/filter-options',{'field':'unitExact','kind':'outsource'},user='buyer')['total'],0)
        self.api('get',path,{'field':'unitExact'},user='outsider',status=403)
        self.api('get',path,{'field':'unitExact','unexpected':'x'},user='buyer',status=400)
