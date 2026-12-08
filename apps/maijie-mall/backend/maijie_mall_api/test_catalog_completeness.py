"""A partial upstream snapshot must never deactivate the last good catalog."""
from copy import deepcopy
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from .models import Category, Product
from .product_source import ProductSourceError, _fetch_catalog, _fetch_category_nodes, _normalize_row, sync_product_catalog


def node(pk=1, name='目录'):
    return {'id': pk, 'level': 1, 'sortOrder': 0, 'productDomain': name}


class CatalogPaginationTests(SimpleTestCase):
    def assert_products_rejected(self, pages):
        with patch('maijie_mall_api.product_source._request_json', side_effect=pages), patch(
                'maijie_mall_api.product_source._fetch_category_nodes', return_value=[]):
            with self.assertRaises(ProductSourceError):
                _fetch_catalog()

    def test_products_reject_early_empty_page_duplicate_ids_and_changed_total(self):
        first = {'items': [{'id': 1, 'product_domain': '目录'}], 'total': 2}
        for second in [
            {'items': [], 'total': 2},
            {'items': [{'id': 1, 'product_domain': '目录'}], 'total': 2},
            {'items': [{'id': 2, 'product_domain': '目录'}], 'total': 3},
        ]:
            with self.subTest(second=second):
                self.assert_products_rejected([first, second])

    def test_products_reject_invalid_totals_and_more_rows_than_declared(self):
        for total in [None, -1, True, '2', 0]:
            with self.subTest(total=total):
                self.assert_products_rejected([{'items': [{'id': 1}], 'total': total}])

    def test_categories_reject_duplicate_ids_paths_changed_totals_and_invalid_rows(self):
        first = {'items': [node()], 'total': 2}
        for second in [
            {'items': [node()], 'total': 2},
            {'items': [node(1, '改名')], 'total': 2},
            {'items': [node(2)], 'total': 2},
            {'items': [node(2, '其他')], 'total': 3},
            {'items': [], 'total': 2},
        ]:
            with self.subTest(second=second), patch('maijie_mall_api.product_source._request_json', side_effect=[first, second]):
                with self.assertRaises(ProductSourceError):
                    _fetch_category_nodes()
        for entry in [None, {**node(), 'id': True}, {**node(), 'level': True}, {**node(), 'sortOrder': 'bad'}]:
            with self.subTest(entry=entry), patch('maijie_mall_api.product_source._request_json', return_value={'items': [entry], 'total': 1}):
                with self.assertRaises(ProductSourceError):
                    _fetch_category_nodes()

    def test_complete_pages_and_empty_catalog_are_accepted(self):
        with patch('maijie_mall_api.product_source._request_json', side_effect=[
            {'items': [node()], 'total': 2}, {'items': [node(2, '其他')], 'total': 2},
        ]):
            self.assertEqual([row['id'] for row in _fetch_category_nodes()], [1, 2])
        with patch('maijie_mall_api.product_source._request_json', return_value={'items': [], 'total': 0}):
            self.assertEqual(_fetch_catalog(), ([], []))

    def test_explicit_category_path_must_be_contiguous_and_nonempty(self):
        for path in [None, '目录', [], ['目录', ''], ['目录', None], ['目录', 2], ['目录'] * 5]:
            with self.subTest(path=path), self.assertRaises(ProductSourceError):
                _normalize_row({'id': 1, 'product_domain': '目录', 'categoryPath': path})


class CatalogSnapshotPreservationTests(TestCase):
    def test_parent_assigned_products_use_real_path_and_keep_their_mall_ids(self):
        root, first = '自制设备', '讲台'
        directory = [node(1, root), {'id': 2, 'level': 2, 'sortOrder': 0,
            'productDomain': root, 'levelTwo': first}, {'id': 3, 'level': 2, 'sortOrder': 1,
            'productDomain': root, 'levelTwo': '其他'}]
        products = [
            {'id': 1, 'product_domain': root, 'category_a': '未分类', 'category_b': '其他', 'categoryPath': [root]},
            {'id': 2, 'product_domain': root, 'category_a': first, 'category_b': '其他', 'categoryPath': [root, first]},
            {'id': 3, 'product_domain': root, 'category_a': '其他', 'category_b': '其他', 'categoryPath': [root, '其他']},
        ]
        def fetch(route):
            entries = directory if route.startswith('categories/') else products
            return {'items': entries, 'total': len(entries)}
        with patch('maijie_mall_api.product_source._request_json', side_effect=fetch):
            sync_product_catalog(force=True)
            synced = {product.product_archive_id: product for product in Product.objects.select_related('category')}
            original_ids = {source_id: product.pk for source_id, product in synced.items()}
            self.assertEqual(synced[1].category.name, root)
            self.assertIsNone(synced[1].category.parent_id)
            self.assertEqual(synced[2].category.name, first)
            self.assertEqual(synced[3].category.name, '其他')
            self.assertEqual(synced[2].category.parent_id, synced[1].category_id)
            self.assertEqual(synced[3].category.parent_id, synced[1].category_id)
            self.assertEqual(Category.objects.filter(source_origin='product_archive').count(), 3)
            self.assertFalse(Category.objects.filter(name='未分类', source_origin='product_archive').exists())
            # A product can move to a parent without changing saved mall IDs.
            products[1]['categoryPath'] = [root]
            products[1]['category_a'] = '未分类'
            sync_product_catalog(force=True)
        self.assertEqual(dict(Product.objects.values_list('product_archive_id', 'id')), original_ids)
        self.assertEqual(Product.objects.get(product_archive_id=2).category_id, synced[1].category_id)

    def test_incomplete_product_snapshot_preserves_products_categories_and_media(self):
        media = [{'title': '保留介绍', 'body': '原文', 'url': '/existing.mp4'}]
        category = Category.objects.create(name='已有分类', source_origin='product_archive', introduction_videos=deepcopy(media))
        product = Product.objects.create(name='保留产品', product_archive_id=2, category=category, status='active')
        with patch('maijie_mall_api.product_source._request_json', side_effect=[
            {'items': [{'id': 1, 'product_domain': '其他域'}], 'total': 2},
            {'items': [], 'total': 2},
        ]), patch('maijie_mall_api.product_source._fetch_category_nodes', return_value=[]):
            with self.assertRaises(ProductSourceError):
                sync_product_catalog(force=True)
        product.refresh_from_db(); category.refresh_from_db()
        self.assertEqual(product.status, 'active')
        self.assertEqual(product.category_id, category.pk)
        self.assertEqual(category.status, 'active')
        self.assertEqual(category.source_origin, 'product_archive')
        self.assertEqual(category.introduction_videos, media)
        self.assertFalse(Product.objects.filter(product_archive_id=1).exists())
