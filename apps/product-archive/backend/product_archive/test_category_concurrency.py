import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from unittest import skipUnless
from unittest.mock import patch

from django.db import connection, connections, transaction
from django.test import TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext

from . import views
from .models import (
    ProductArchiveCategory,
    ProductArchiveCommodity,
    ProductArchiveCommodityField,
    ProductArchiveCommodityOption,
    ProductArchiveCommodityProduct,
    ProductArchiveFieldPermissionGroup,
    ProductArchiveHistory,
    ProductArchiveProduct,
    ProductArchiveProductCommodityValue,
    ProductArchiveProductOptionalGroup,
    ProductArchiveProductOptionalItem,
)
from .test_support import AdminRequestFactory, set_business_identity


class CategoryMutationTests(TestCase):
    def setUp(self):
        self.factory = AdminRequestFactory()
        self.items = [{"id": "domain-a", "name": "设备", "children": [{
            "id": "second-a", "name": "讲台", "children": [{"id": "third-a", "name": "电子讲台"}],
        }]}, {"id": "domain-b", "name": "家具", "children": []}]
        views.synchronize_category_records(self.items)
        self.product = views.upsert_product({"kingdeeCode": "CATEGORY-CONCURRENCY", "name": "分类产品",
            "productDomain": "设备", "levelTwo": "讲台", "category": "电子讲台"})
        self.revision = views.configuration_revision_value(views.PRODUCT_CATEGORY_CONFIGURATION_KEY)

    def save(self, items, **extra):
        return views.categories(self.factory.put('/api/product-archive/categories/',
            data=json.dumps({"items": items, "revision": self.revision, **extra}), content_type='application/json'))

    def move_product(self):
        target = ProductArchiveCategory.objects.get(key='domain-b')
        views.apply_category_path_to_product(self.product, ('家具',), target)

    def test_stale_or_missing_product_revision_cannot_reverse_another_editors_move(self):
        old_revision = views.item_revision(self.product)
        self.move_product()
        for extra in ({}, {"revision": old_revision}):
            with self.subTest(extra=extra):
                tree = deepcopy(self.items)
                tree[0]['children'][0]['children'][0]['name'] = '新电子讲台'
                response = self.save(tree, productUpdates=[{"id": self.product.pk,
                    "productDomain": "设备", "levelTwo": "讲台", "category": "新电子讲台", **extra}])
                self.assertEqual(response.status_code, 409)
                self.product.refresh_from_db()
                self.assertEqual(self.product.category_node.key, 'domain-b')
                self.assertEqual(views.current_category_tree_items(), self.items)
                self.assertEqual(views.configuration_revision_value(views.PRODUCT_CATEGORY_CONFIGURATION_KEY), self.revision)
                self.assertFalse(ProductArchiveHistory.objects.exists())

    def test_current_product_revision_allows_explicit_move_in_the_same_tree_transaction(self):
        revision = views.item_revision(self.product)
        tree = deepcopy(self.items)
        tree[1]['name'] = '家具新名称'
        response = self.save(tree, productUpdates=[{"id": self.product.pk, "revision": revision,
            "productDomain": "家具新名称", "levelTwo": "", "category": ""}])
        self.assertEqual(response.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.category_node.key, 'domain-b')
        self.assertEqual(self.product.product_domain, '家具新名称')
        self.assertEqual(ProductArchiveHistory.objects.count(), 1)

    def test_tree_rename_preserves_concurrent_product_move_and_updates_remaining_products(self):
        self.move_product()
        remaining = views.upsert_product({"kingdeeCode": "CATEGORY-REMAINING", "name": "未移动产品",
            "productDomain": "设备", "levelTwo": "讲台", "category": "电子讲台"})
        node_id = remaining.category_node_id
        tree = deepcopy(self.items)
        tree[0]['children'][0]['children'][0]['name'] = '新电子讲台'
        response = self.save(tree)
        self.assertEqual(response.status_code, 200)
        self.product.refresh_from_db()
        remaining.refresh_from_db()
        self.assertEqual(self.product.category_node.key, 'domain-b')
        self.assertEqual(remaining.category_node_id, node_id)
        self.assertEqual(remaining.category, '新电子讲台')
        self.assertEqual(ProductArchiveHistory.objects.count(), 1)

    def test_used_category_delete_rolls_back_tree_products_permissions_and_revision(self):
        permission_revision = views.configuration_revision_value(views.PRODUCT_PERMISSION_CONFIGURATION_KEY)
        response = self.save([self.items[1]])
        self.assertEqual(response.status_code, 409)
        self.assertIn('仍有关联产品', json.loads(response.content)['error'])
        self.assertEqual(views.current_category_tree_items(), self.items)
        self.assertEqual(views.configuration_revision_value(views.PRODUCT_CATEGORY_CONFIGURATION_KEY), self.revision)
        self.assertEqual(views.configuration_revision_value(views.PRODUCT_PERMISSION_CONFIGURATION_KEY), permission_revision)
        self.assertFalse(ProductArchiveHistory.objects.exists())

    def test_empty_tree_stays_empty_in_both_read_endpoints(self):
        self.product.delete()
        response = self.save([])
        self.assertEqual(response.status_code, 200)
        read = json.loads(views.categories(self.factory.get('/api/product-archive/categories/')).content)
        bootstrap = views.bootstrap_payload(self.factory.get('/api/product-archive/bootstrap/'), initial=True)
        self.assertEqual(read['items'], [])
        self.assertEqual(bootstrap['categories'], [])
        self.assertEqual(read['revision'], self.revision + 1)
        self.assertEqual(bootstrap['categoryRevision'], read['revision'])

    def test_editing_another_branch_preserves_unchanged_category_media_revision(self):
        category = ProductArchiveCategory.objects.get(key='third-a')
        category.introduction_media = {'videos': [{'id': 'video-a', 'title': '讲台介绍'}]}
        category.save(update_fields=['introduction_media', 'updated_at'])
        revision = views.item_revision(category)
        tree = deepcopy(self.items)
        tree[1]['name'] = '家具新名称'
        self.assertEqual(self.save(tree).status_code, 200)
        category.refresh_from_db()
        self.assertEqual(views.item_revision(category), revision)
        self.assertEqual(category.introduction_media['videos'][0]['title'], '讲台介绍')

    def test_revoked_category_admin_cannot_save_using_request_cached_permissions(self):
        group = ProductArchiveFieldPermissionGroup.objects.create(name='系统管理员',
            scopes={'employees': [{'id': 'category-admin', 'name': '分类管理员'}]}, field_permissions={})
        request = set_business_identity(self.factory.put('/api/product-archive/categories/',
            data=json.dumps({'items': self.items, 'revision': self.revision}), content_type='application/json'), 'category-admin')
        original_lock = views.lock_configuration_state

        def revoke_before_permission_lock(key):
            state = original_lock(key)
            if key == views.PRODUCT_PERMISSION_CONFIGURATION_KEY:
                group.scopes = {}
                group.save(update_fields=['scopes'])
            return state

        with patch.object(views, 'lock_configuration_state', side_effect=revoke_before_permission_lock):
            response = views.categories(request)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(views.configuration_revision_value(views.PRODUCT_CATEGORY_CONFIGURATION_KEY), self.revision)
        self.assertEqual(views.current_category_tree_items(), self.items)

    def assert_category_query_growth_is_bounded(self, mutate_tree):
        # Normalize legacy payload caches and initialize configuration rows
        # before measuring; these repairs are separate from a tree-only edit.
        views.synchronize_product_category_caches()
        initial = self.save(self.items)
        self.assertEqual(initial.status_code, 200)
        self.revision = json.loads(initial.content)['revision']
        ProductArchiveHistory.objects.all().delete()

        first_tree = mutate_tree(deepcopy(self.items), 'first')
        with CaptureQueriesContext(connection) as baseline:
            first = self.save(first_tree)
        self.assertEqual(first.status_code, 200)
        self.revision = json.loads(first.content)['revision']
        self.assertEqual(json.loads(first.content)['products'], [])

        target = ProductArchiveCategory.objects.get(key='domain-b')
        unrelated = ProductArchiveProduct.objects.bulk_create([
            ProductArchiveProduct(
                kingdee_code=f'CATEGORY-UNRELATED-{index}',
                name=f'无关产品{index}', product_domain='家具', category_node=target,
                payload={'productDomain': '家具', 'levelTwo': '', 'category': '',
                         'priceInfo': {'bomPrice': 1000 + index, 'a1Approved': 2500}},
            ) for index in range(40)
        ])
        for product in unrelated:
            product.payload['id'] = product.pk
        ProductArchiveProduct.objects.bulk_update(unrelated, ['payload'])
        product_snapshots = list(ProductArchiveProduct.objects.order_by('pk').values())

        second_tree = mutate_tree(deepcopy(first_tree), 'second')
        with CaptureQueriesContext(connection) as expanded:
            second = self.save(second_tree)
        self.assertEqual(second.status_code, 200)
        self.assertLessEqual(
            len(expanded), len(baseline) + 5,
            f'Adding 40 unrelated products grew category SQL from {len(baseline)} to {len(expanded)}',
        )
        self.assertEqual(json.loads(second.content)['products'], [])
        self.assertFalse(ProductArchiveHistory.objects.exists())
        self.assertEqual(list(ProductArchiveProduct.objects.order_by('pk').values()), product_snapshots)

    def test_adding_a_category_does_not_query_relations_for_every_unrelated_product(self):
        def add_category(items, suffix):
            domain = next(item for item in items if item['id'] == 'domain-a')
            domain['children'][0]['children'].append({'id': f'new-{suffix}', 'name': f'新增分类{suffix}'})
            return items

        self.assert_category_query_growth_is_bounded(add_category)

    def test_reordering_categories_does_not_query_relations_for_every_unrelated_product(self):
        self.assert_category_query_growth_is_bounded(lambda items, _suffix: list(reversed(items)))

    def test_rename_history_contains_only_category_changes_and_preserves_prices_and_relations(self):
        option_product = views.upsert_product({
            'kingdeeCode': 'CATEGORY-OPTION', 'name': '选配模块', 'productDomain': '家具',
            'priceInfo': {'bomPrice': 300, 'a1Approved': 600},
        })
        views.synchronize_product_category_caches()
        self.product.refresh_from_db()
        self.product.payload['priceInfo'] = {'bomPrice': 1234.5, 'a0Factor': 0.5, 'a1Approved': 3000}
        self.product.save(update_fields=['payload'])
        commodity = ProductArchiveCommodity.objects.create(
            name='保留关联商品', short_name='关联商品', representative_product=self.product,
        )
        ProductArchiveCommodityProduct.objects.create(commodity=commodity, product=self.product, sort_order=2)
        field = ProductArchiveCommodityField.objects.create(commodity=commodity, name='外观颜色')
        option = ProductArchiveCommodityOption.objects.create(field=field, label='深灰色')
        ProductArchiveProductCommodityValue.objects.create(product=self.product, field=field, option=option)
        group = ProductArchiveProductOptionalGroup.objects.create(
            product=self.product, name='功能模块', selection_type='single', required=True, sort_order=3,
        )
        ProductArchiveProductOptionalItem.objects.create(group=group, option_product=option_product, quantity='2.5000')
        relation_models = (
            ProductArchiveCommodity, ProductArchiveCommodityProduct, ProductArchiveCommodityField,
            ProductArchiveCommodityOption, ProductArchiveProductCommodityValue,
            ProductArchiveProductOptionalGroup, ProductArchiveProductOptionalItem,
        )
        relation_snapshots = {model: list(model.objects.order_by('pk').values()) for model in relation_models}
        before_payload = deepcopy(self.product.payload)
        unrelated_snapshot = ProductArchiveProduct.objects.filter(pk=option_product.pk).values().get()
        before_response = views.products_to_dict([self.product], request=self.factory.get('/api/product-archive/products/'))[0]

        tree = deepcopy(self.items)
        tree[0]['name'] = '设备新名称'
        tree[0]['children'][0]['name'] = '讲台新名称'
        tree[0]['children'][0]['children'][0]['name'] = '电子讲台新名称'
        response = self.save(tree)
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)
        self.assertEqual([item['id'] for item in data['products']], [self.product.pk])
        saved = data['products'][0]
        category_values = {'productDomain': '设备新名称', 'levelTwo': '讲台新名称', 'category': '电子讲台新名称'}
        for key, value in category_values.items():
            self.assertEqual(saved[key], value)
        self.assertNotEqual(saved['revision'], before_response['revision'])
        changed_keys = {*category_values, 'revision'}
        self.assertEqual(
            {key: value for key, value in saved.items() if key not in changed_keys},
            {key: value for key, value in before_response.items() if key not in changed_keys},
        )
        self.assertEqual(saved['optionalProductIds'], [option_product.pk])
        self.product.refresh_from_db()
        self.assertEqual(self.product.payload, {**before_payload, **category_values})
        self.assertEqual(ProductArchiveProduct.objects.filter(pk=option_product.pk).values().get(), unrelated_snapshot)
        for model, snapshot in relation_snapshots.items():
            self.assertEqual(list(model.objects.order_by('pk').values()), snapshot, model.__name__)

        history = ProductArchiveHistory.objects.get()
        self.assertEqual(history.target_type, 'product')
        self.assertEqual(history.target_id, str(self.product.pk))
        self.assertEqual(history.action, '调整产品分类')
        self.assertEqual(history.payload['summary'].splitlines(), [
            '调整产品分类「分类产品」',
            '【category】电子讲台 > 电子讲台新名称',
            '【levelTwo】讲台 > 讲台新名称',
            '【productDomain】设备 > 设备新名称',
        ])
        self.assertEqual(len(data['historyItems']), 1)
        self.assertEqual(data['historyItems'][0]['summary'], history.payload['summary'])


@skipUnless(connection.vendor == 'postgresql', 'Requires PostgreSQL row locks')
class CategoryDatabaseConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.factory = AdminRequestFactory()
        self.items = [{"id": "domain-a", "name": "旧分类", "children": []}]
        with transaction.atomic():
            views.synchronize_category_records(self.items)
        self.revision = views.configuration_revision_value(views.PRODUCT_CATEGORY_CONFIGURATION_KEY)

    def assert_consistent_read(self, bootstrap=False):
        started = threading.Event()
        reader_pid = []

        def read():
            try:
                with connection.cursor() as cursor:
                    cursor.execute('SELECT pg_backend_pid()')
                    reader_pid.append(cursor.fetchone()[0])
                started.set()
                request = AdminRequestFactory().get('/api/product-archive/bootstrap/' if bootstrap else '/api/product-archive/categories/')
                return views.bootstrap_payload(request, initial=True) if bootstrap else json.loads(views.categories(request).content)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                state = views.lock_configuration_state(views.PRODUCT_CATEGORY_CONFIGURATION_KEY)
                future = pool.submit(read)
                self.assertTrue(started.wait(5))
                deadline = time.monotonic() + 5
                blocked = False
                while time.monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute('SELECT EXISTS (SELECT 1 FROM pg_locks WHERE pid = %s AND NOT granted)', reader_pid)
                        blocked = cursor.fetchone()[0]
                    if blocked or future.done():
                        break
                    time.sleep(.02)
                self.assertTrue(blocked, 'the read must wait until the category writer commits')
                next_items = [{"id": "domain-a", "name": "新分类", "children": []}]
                views.synchronize_category_records(next_items)
                views.advance_configuration_revision(state)
            data = future.result(timeout=10)
        self.assertEqual(data['categoryRevision' if bootstrap else 'revision'], self.revision + 1)
        self.assertEqual(data['categories' if bootstrap else 'items'], next_items)

    def test_category_read_waits_for_tree_and_revision_to_commit(self):
        self.assert_consistent_read()

    def test_bootstrap_waits_for_tree_and_revision_to_commit(self):
        self.assert_consistent_read(bootstrap=True)

    def test_simultaneous_writes_from_the_same_revision_have_exactly_one_winner(self):
        ready = threading.Barrier(2)

        def write(name):
            try:
                ready.wait(timeout=5)
                response = views.categories(AdminRequestFactory().put('/api/product-archive/categories/',
                    data=json.dumps({'revision': self.revision, 'items': [{'id': 'domain-a', 'name': name, 'children': []}]}),
                    content_type='application/json'))
                return response.status_code, name
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(write, name) for name in ['分类甲', '分类乙']]
            results = [future.result(timeout=15) for future in futures]
        self.assertEqual(sorted(status for status, _ in results), [200, 409])
        winner = next(name for status, name in results if status == 200)
        self.assertEqual(views.current_category_tree_items()[0]['name'], winner)
        self.assertEqual(views.configuration_revision_value(views.PRODUCT_CATEGORY_CONFIGURATION_KEY), self.revision + 1)
