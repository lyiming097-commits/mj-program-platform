import io
import json
from copy import deepcopy
from unittest.mock import patch

from django.test import TestCase
from openpyxl import load_workbook

from . import internal_catalog, internal_products, views
from .models import ProductArchiveCategory, ProductArchiveHistory, ProductArchiveProduct
from .test_support import AdminRequestFactory


class FourLevelCategoryTests(TestCase):
    def setUp(self):
        self.factory = AdminRequestFactory()
        self.tree = [{"id": "domain", "name": "设备", "children": [{
            "id": "second", "name": "讲台", "children": [{
                "id": "third", "name": "电子讲台", "children": [
                    {"id": "fourth-a", "name": "双屏"},
                    {"id": "fourth-b", "name": "单屏"},
                ],
            }, {"id": "third-other", "name": "普通讲台"}],
        }]}]
        views.synchronize_category_records(self.tree)

    def product(self, level_four="双屏", **values):
        return views.upsert_product({"name": "分类产品", "productDomain": "设备",
            "levelTwo": "讲台", "category": "电子讲台", "levelFour": level_four,
            "priceInfo": {"bomPrice": "100", "a1Approved": "200"}, **values})

    def save_tree(self, tree, **extra):
        request = self.factory.put('/api/product-archive/categories/',
            data=json.dumps({"items": tree, "categoryMaxDepth": 4,
                "revision": views.configuration_revision_value(views.PRODUCT_CATEGORY_CONFIGURATION_KEY), **extra}),
            content_type='application/json')
        return views.categories(request)

    def patch_product(self, item, **values):
        return views.product_detail(self.factory.patch(f'/api/product-archive/products/{item.pk}/',
            data=json.dumps({"revision": views.item_revision(item), **values}),
            content_type='application/json'), item.pk)

    def test_four_levels_round_trip_and_legacy_third_level_shape(self):
        response = views.categories(self.factory.get('/api/product-archive/categories/'))
        self.assertEqual(json.loads(response.content)['items'], self.tree)
        self.assertEqual(json.loads(response.content)['categoryMaxDepth'], 4)
        self.assertEqual(views.bootstrap_payload(self.factory.get('/'), initial=True)['categoryMaxDepth'], 4)
        fourth = ProductArchiveCategory.objects.get(key='fourth-a')
        self.assertEqual(fourth.level, 4)
        self.assertEqual(views.category_record_path(fourth), ('设备', '讲台', '电子讲台', '双屏'))
        self.assertNotIn('children', json.loads(response.content)['items'][0]['children'][0]['children'][1])

    def test_fifth_level_duplicate_names_and_non_array_children_rejected_atomically(self):
        for children in ([{'id': 'fifth', 'name': '过深'}], 'bad'):
            tree = deepcopy(self.tree)
            tree[0]['children'][0]['children'][0]['children'][0]['children'] = children
            self.assertEqual(self.save_tree(tree).status_code, 400)
        tree = deepcopy(self.tree)
        tree[0]['children'][0]['children'][0]['children'][1]['name'] = '双屏'
        self.assertEqual(self.save_tree(tree).status_code, 400)
        self.assertEqual(views.current_category_tree_items(), self.tree)

    def test_legacy_tree_save_cannot_silently_drop_unused_fourth_nodes(self):
        tree = deepcopy(self.tree)
        tree[0]['children'][0]['children'][0].pop('children')
        response = self.save_tree(tree, categoryMaxDepth=None)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(views.current_category_tree_items(), self.tree)
        response = self.save_tree(tree)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(ProductArchiveCategory.objects.filter(level=4).exists())
        self.assertEqual(self.save_tree(tree, categoryMaxDepth=None).status_code, 200)

    def test_legacy_full_replace_cannot_silently_drop_unused_fourth_nodes(self):
        tree = deepcopy(self.tree)
        tree[0]['children'][0]['children'][0].pop('children')
        request = self.factory.post('/api/product-archive/replace-all/',
            data=json.dumps({'products': [], 'parameters': [], 'certificates': [], 'categories': tree,
                'categoryRevision': views.configuration_revision_value(views.PRODUCT_CATEGORY_CONFIGURATION_KEY)}),
            content_type='application/json')
        response = views.replace_all(request)
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(views.current_category_tree_items(), self.tree)

    def test_product_creation_and_validation_require_complete_four_level_path(self):
        payload = {"name": "新产品", "productDomain": "设备", "levelTwo": "讲台",
            "category": "电子讲台", "levelFour": "双屏"}
        for invalid in ({'levelTwo': ''}, {'category': ''}, {'levelFour': '不存在'}):
            request = self.factory.post('/api/product-archive/products/',
                data=json.dumps({**payload, **invalid}), content_type='application/json')
            self.assertEqual(views.products(request).status_code, 400)
        response = views.products(self.factory.post('/api/product-archive/products/',
            data=json.dumps(payload), content_type='application/json'))
        self.assertEqual(response.status_code, 201, response.content)
        item = ProductArchiveProduct.objects.get(pk=json.loads(response.content)['item']['id'])
        self.assertEqual(item.level_four, '双屏')
        self.assertEqual(item.category_node.key, 'fourth-a')

    def test_parent_and_fourth_rename_preserve_binding_and_audit_only_category_fields(self):
        item = self.product()
        old_node = item.category_node_id
        old_price = deepcopy(item.payload['priceInfo'])
        tree = deepcopy(self.tree)
        tree[0]['name'] = '设备新名称'
        tree[0]['children'][0]['children'][0]['children'][0]['name'] = '双屏新名称'
        response = self.save_tree(tree)
        self.assertEqual(response.status_code, 200, response.content)
        item.refresh_from_db()
        self.assertEqual(item.category_node_id, old_node)
        self.assertEqual((item.product_domain, item.level_four), ('设备新名称', '双屏新名称'))
        self.assertEqual(item.payload['priceInfo'], old_price)
        self.assertEqual(item.payload['levelFour'], '双屏新名称')
        summary = ProductArchiveHistory.objects.get().payload['summary']
        self.assertIn('levelFour', summary)
        self.assertIn('双屏', summary)
        self.assertIn('双屏新名称', summary)
        self.assertNotIn('priceInfo', summary)

    def test_moving_fourth_node_to_another_parent_preserves_product_foreign_key(self):
        item = self.product()
        node_id = item.category_node_id
        tree = deepcopy(self.tree)
        siblings = tree[0]['children'][0]['children']
        moved = siblings[0]['children'].pop(0)
        siblings[1]['children'] = [moved]
        response = self.save_tree(tree)
        self.assertEqual(response.status_code, 200, response.content)
        item.refresh_from_db()
        self.assertEqual(item.category_node_id, node_id)
        self.assertEqual((item.category, item.level_four), ('普通讲台', '双屏'))

    def test_deleting_fourth_or_ancestor_with_products_is_rejected(self):
        item = self.product()
        for delete_parent in (False, True):
            tree = deepcopy(self.tree)
            if delete_parent:
                tree[0]['children'][0]['children'].pop(0)
            else:
                tree[0]['children'][0]['children'][0]['children'].pop(0)
            response = self.save_tree(tree)
            self.assertEqual(response.status_code, 409, response.content)
            item.refresh_from_db()
            self.assertEqual(item.category_node.key, 'fourth-a')
            self.assertEqual(views.current_category_tree_items(), self.tree)
        self.assertFalse(ProductArchiveHistory.objects.exists())

    def test_explicit_product_move_uses_revision_and_clears_optional_fourth(self):
        item = self.product()
        update = {'id': item.pk, 'productDomain': '设备', 'levelTwo': '讲台',
            'category': '普通讲台', 'levelFour': ''}
        self.assertEqual(self.save_tree(self.tree, productUpdates=[update]).status_code, 409)
        response = self.save_tree(self.tree, productUpdates=[{**update, 'revision': views.item_revision(item)}])
        self.assertEqual(response.status_code, 200, response.content)
        item.refresh_from_db()
        self.assertEqual(item.level_four, '')
        self.assertEqual(item.category_node.key, 'third-other')

    def test_legacy_put_without_fourth_preserves_binding_and_explicit_clear_is_supported(self):
        item = self.product()
        payload = views.unfiltered_product_payload(item)
        payload.pop('levelFour')
        payload['name'] = '旧客户端改名'
        response = views.product_detail(self.factory.put(f'/api/product-archive/products/{item.pk}/',
            data=json.dumps(payload), content_type='application/json'), item.pk)
        self.assertEqual(response.status_code, 200, response.content)
        item.refresh_from_db()
        self.assertEqual(item.level_four, '双屏')
        self.assertEqual(item.category_node.key, 'fourth-a')
        response = self.patch_product(item, levelFour='')
        self.assertEqual(response.status_code, 200, response.content)
        item.refresh_from_db()
        self.assertEqual(item.level_four, '')
        self.assertEqual(item.category_node.key, 'third')

    def test_fourth_field_follows_category_visibility_and_edit_permission(self):
        item = self.product()
        self.assertNotIn('levelFour', views.product_to_dict(item, field_permissions={'categoryInfo': 'hidden'}))
        preserved = views.preserve_non_editable_product_fields(item, {'levelFour': '单屏'}, {'categoryInfo': 'readonly'})
        self.assertEqual(preserved['levelFour'], '双屏')
        self.assertEqual(views.product_to_dict(item, field_permissions={'categoryInfo': 'readonly'})['levelFour'], '双屏')

    def test_fourth_filter_pagination_and_configured_order(self):
        single = self.product('单屏', name='A')
        double = self.product('双屏', name='Z')
        self.product('', name='未选四级')
        for query in ({'page': 1, 'pageSize': 1}, {}):
            response = views.products(self.factory.get('/api/product-archive/products/', query))
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(json.loads(response.content)['items'][0]['id'], double.pk)
        response = views.products(self.factory.get('/api/product-archive/products/', {'levelFour': '单屏', 'page': 1}))
        data = json.loads(response.content)
        self.assertEqual(data['total'], 1)
        self.assertEqual(data['items'][0]['id'], single.pk)
        self.assertEqual(data['items'][0]['levelFour'], '单屏')

    def test_fourth_is_exportable_under_category_permission(self):
        self.product()
        response = views.products_export(self.factory.get('/api/product-archive/products/export/', {'fields': 'name,productDomain,levelTwo,category,levelFour'}))
        self.assertEqual(response.status_code, 200, response.content[:100])
        sheet = load_workbook(io.BytesIO(response.content)).active
        self.assertEqual(list(sheet.values), [('产品名称', '产品域', '一级分类', '二级分类', '三级分类'), ('分类产品', '设备', '讲台', '电子讲台', '双屏')])

    @patch('product_archive.internal_catalog.validate_internal_service_request',
        return_value={'serviceName': 'dev-management-backend', 'appId': 'dev-management'})
    def test_internal_create_accepts_and_returns_fourth_category(self, _auth):
        request = self.factory.post('/api/internal/product-catalog/products/',
            data=json.dumps({'schemaVersion': 1, 'product': {'kingdeeCode': 'FOURTH-API-1',
                'name': '四级接口产品', 'productDomain': '设备', 'levelTwo': '讲台',
                'category': '电子讲台', 'levelFour': '双屏'}}),
            content_type='application/json', HTTP_IDEMPOTENCY_KEY='fourth-create-1')
        response = internal_catalog.product_catalog_products(request)
        self.assertEqual(response.status_code, 201, response.content)
        item = ProductArchiveProduct.objects.get(kingdee_code='FOURTH-API-1')
        self.assertEqual(item.category_node.key, 'fourth-a')
        self.assertEqual(json.loads(response.content)['product']['levelFour'], '双屏')

    @patch('product_archive.internal_catalog.validate_internal_service_request', return_value={})
    def test_internal_catalog_and_procurement_path_include_fourth_without_remapping_legacy_categories(self, _auth):
        item = self.product()
        response = internal_catalog.product_catalog_categories(self.factory.get('/', {'level': 4}))
        data = json.loads(response.content)
        self.assertEqual(data['total'], 2)
        self.assertEqual([row['levelFour'] for row in data['items']], ['双屏', '单屏'])
        self.assertEqual(data['items'][0]['levelThree'], '电子讲台')
        response = internal_catalog.product_catalog_products(self.factory.get('/', {'levelFour': '双屏'}))
        self.assertEqual(response.status_code, 200, response.content)
        data = json.loads(response.content)
        self.assertEqual(data['items'][0]['id'], item.pk)
        self.assertEqual((data['items'][0]['category_a'], data['items'][0]['category_b'], data['items'][0]['levelFour']),
            ('讲台', '电子讲台', '双屏'))
        response = internal_products.product_catalog_products_sync(self.factory.get('/'))
        path = json.loads(response.content)['items'][0]['categoryPath']
        self.assertEqual([row['level'] for row in path], [1, 2, 3, 4])
        self.assertEqual(path[-1]['id'], item.category_node_id)
