import importlib
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from unittest import skipUnless

from django.apps import apps
from django.db import connection, connections, transaction
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from . import views
from .category_defaults import category_nodes_by_key, default_category_key, with_default_categories
from .models import (ProductArchiveCategory, ProductArchiveCategoryTree, ProductArchiveFieldPermissionGroup,
    ProductArchiveHistory, ProductArchiveProduct)
from .test_support import AdminRequestFactory, set_business_identity


class DefaultCategoryFixture:
    def setUp(self):
        self.factory = AdminRequestFactory()
        self.original = [{'id': 'domain', 'name': '设备', 'children': [
            {'id': 'second', 'name': '讲台', 'children': [
                {'id': 'third', 'name': '电子讲台', 'children': [{'id': 'fourth', 'name': '双屏'}]},
            ]}, {'id': 'keep', 'name': '保留分类', 'children': []},
        ]}, {'id': 'other-domain', 'name': '其他设备', 'children': []}]
        with transaction.atomic():
            # Fixtures model an upgraded catalog; the migration is separately tested.
            views.synchronize_category_records(self.original)
            self.tree = views.synchronize_category_records(self.original, move_to_defaults=True)
        self.active = self.product('在用产品')
        self.recycled = self.product('回收产品')
        self.parameter = views.upsert_product_parameter({'id': 'default-test-parameter', 'productId': self.recycled.pk, 'bid': '保留参数'})
        self.certificate = views.upsert_certificate({'id': 'default-test-cert', 'name': '保留证书', 'type': '检测报告',
            'ownerProductId': self.recycled.pk, 'productIds': [self.recycled.pk]})
        response = views.product_detail(self.factory.delete(f'/api/product-archive/products/{self.recycled.pk}/'), self.recycled.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.recycled.refresh_from_db()
        ProductArchiveHistory.objects.all().delete()

    def product(self, name, **extra):
        return views.upsert_product({'name': name, 'productDomain': '设备', 'levelTwo': '讲台',
            'category': '电子讲台', 'levelFour': '双屏', 'priceInfo': {'bomPrice': '120', 'a1Approved': '250'},
            'documentUrls': {'brochure': 'https://example.com/manual.pdf'}, **extra})

    def preview(self, key='second'):
        response = views.category_deletion_preview(self.factory.get('/api/product-archive/categories/deletion-preview/', {'categoryId': key}))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response['Cache-Control'], 'no-store')
        return json.loads(response.content)

    def pruned(self, key='second'):
        def visit(rows):
            return [{**row, **({'children': visit(row['children'])} if 'children' in row else {})}
                    for row in rows if row['id'] != key]
        return visit(self.tree)

    def save(self, tree, **extra):
        return views.categories(self.factory.put('/api/product-archive/categories/', data=json.dumps({
            'items': tree, 'revision': views.configuration_revision_value(views.PRODUCT_CATEGORY_CONFIGURATION_KEY),
            'categoryMaxDepth': 4, 'categoryDeleteMode': 'moveToDefault', **extra,
        }), content_type='application/json'))


class DefaultCategoryTests(DefaultCategoryFixture, TestCase):
    def assert_defaults(self, rows, level=1):
        self.assertEqual(rows[-1]['name'], '默认分类')
        self.assertTrue(rows[-1]['isDefault'])
        self.assertEqual(sum(row['name'] == '默认分类' for row in rows), 1)
        if level < 4:
            for row in rows:
                self.assert_defaults(row['children'], level + 1)

    def test_defaults_every_level_stable_last_after_add_and_reorder(self):
        self.assert_defaults(self.tree)
        old_keys = {key for key, entry in category_nodes_by_key(self.tree).items() if entry['row'].get('isDefault')}
        tree = deepcopy(self.tree)
        tree.insert(0, tree.pop())
        tree.append({'id': 'new', 'name': '新增域'})
        response = self.save(tree)
        self.assertEqual(response.status_code, 200, response.content)
        data = json.loads(response.content)
        self.assert_defaults(data['items'])
        self.assertTrue(old_keys.issubset(category_nodes_by_key(data['items'])))
        self.assertEqual(data['categoryDeleteMode'], 'moveToDefault')

    def test_defaults_reject_rename_delete_move_and_forged_ids(self):
        for mode in ('rename', 'delete', 'move', 'forged'):
            with self.subTest(mode=mode):
                tree = deepcopy(self.tree)
                if mode == 'rename': tree[-1]['name'] = '更改默认'
                if mode == 'delete': tree.pop()
                if mode == 'move': tree[0]['children'].append(tree[-1]['children'].pop())
                if mode == 'forged': tree[0]['children'].append({'id': default_category_key('wrong'), 'name': '伪造'})
                response = self.save(tree)
                self.assertEqual(response.status_code, 400, response.content)
                self.assertEqual(views.current_category_tree_items(), self.tree)
        self.assertFalse(ProductArchiveHistory.objects.exists())

    def assert_delete(self, key, target):
        preview = self.preview(key)
        self.assertEqual((preview['productCount'], preview['activeProductCount'], preview['recycledProductCount']), (2, 1, 1))
        self.assertEqual(preview['targetPath'], target)
        before = {row['id']: row for row in ProductArchiveProduct.objects.values()}
        parameter_before = type(self.parameter).objects.values().get(pk=self.parameter.pk)
        cert_before = type(self.certificate).objects.values().get(pk=self.certificate.pk)
        response = self.save(self.pruned(key), deletionPreview=preview)
        self.assertEqual(response.status_code, 200, response.content)
        data = json.loads(response.content)
        self.assertEqual(data['movedProductCount'], 2)
        self.assertEqual([row['id'] for row in data['products']], [self.active.pk])
        self.assertEqual([row['id'] for row in data['deletedProducts']], [self.recycled.pk])
        for item in (self.active, self.recycled):
            item.refresh_from_db()
            self.assertEqual(views.product_category_path(item), tuple(target))
            self.assertEqual(item.category_node.name, '默认分类')
            now = ProductArchiveProduct.objects.values().get(pk=item.pk)
            for field in before[item.pk]:
                if field not in {'category_node_id', 'product_domain', 'level_two', 'category', 'level_four', 'payload', 'updated_at'}:
                    self.assertEqual(now[field], before[item.pk][field], field)
            category_keys = {'productDomain', 'levelTwo', 'category', 'levelFour', 'levelOne', 'id'}
            self.assertEqual(now['payload']['id'], item.pk)
            self.assertEqual({k:v for k,v in now['payload'].items() if k not in category_keys},
                             {k:v for k,v in before[item.pk]['payload'].items() if k not in category_keys})
            self.assertNotEqual(now['updated_at'], before[item.pk]['updated_at'])
        self.assertEqual(type(self.parameter).objects.values().get(pk=self.parameter.pk), parameter_before)
        self.assertEqual(type(self.certificate).objects.values().get(pk=self.certificate.pk), cert_before)
        self.assertEqual(ProductArchiveHistory.objects.filter(action='分类删除转入默认分类').count(), 2)
        self.assertFalse(ProductArchiveCategory.objects.filter(key=key).exists())
        # Restoring after reclassification restores original relationships.
        response = views.product_detail(self.factory.post(f'/api/product-archive/products/{self.recycled.pk}/',
            data=json.dumps({'restore': True, 'revision': views.item_revision(self.recycled)}), content_type='application/json'), self.recycled.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.recycled.refresh_from_db(); self.parameter.refresh_from_db(); self.certificate.refresh_from_db()
        self.assertIsNone(self.recycled.deleted_at)
        self.assertEqual(views.product_category_path(self.recycled), tuple(target))
        self.assertEqual(self.parameter.product_id, self.recycled.pk)
        self.assertEqual(self.certificate.product_ids, [self.recycled.pk])

    def test_delete_domain(self): self.assert_delete('domain', ['默认分类'])
    def test_delete_second(self): self.assert_delete('second', ['设备', '默认分类'])
    def test_delete_third(self): self.assert_delete('third', ['设备', '讲台', '默认分类'])
    def test_delete_fourth(self): self.assert_delete('fourth', ['设备', '讲台', '电子讲台', '默认分类'])

    def test_missing_stale_or_changed_membership_preview_never_mutates(self):
        preview = self.preview()
        before = list(ProductArchiveProduct.objects.values())
        for extra in ({}, {'deletionPreview': {**preview, 'token': 'bad'}}, {'deletionPreview': preview, 'revision': preview['revision'] - 1}):
            self.assertEqual(self.save(self.pruned(), **extra).status_code, 409)
            self.assertEqual(list(ProductArchiveProduct.objects.values()), before)
        added = self.product('新进入分类的产品')
        self.assertEqual(self.save(self.pruned(), deletionPreview=preview).status_code, 409)
        added.delete()
        ProductArchiveProduct.objects.filter(pk=self.recycled.pk).update(deleted_at=None)
        self.assertEqual(self.save(self.pruned(), deletionPreview=preview).status_code, 409)
        self.assertEqual(views.current_category_tree_items(), self.tree)
        self.assertFalse(ProductArchiveHistory.objects.exists())

    def test_preview_rejects_non_admin_and_default(self):
        request = set_business_identity(self.factory.get('/', {'categoryId': 'second'}), 'ordinary')
        self.assertEqual(views.category_deletion_preview(request).status_code, 403)
        request = self.factory.get('/', {'categoryId': default_category_key()})
        self.assertEqual(views.category_deletion_preview(request).status_code, 400)
        request = set_business_identity(self.factory.put('/', data=json.dumps({'items': self.tree}), content_type='application/json'), 'ordinary')
        self.assertEqual(views.categories(request).status_code, 403)

    def test_unbound_recycled_descendant_is_counted_and_moved(self):
        ProductArchiveProduct.objects.filter(pk=self.recycled.pk).update(category_node=None, level_four='历史已删除的四级')
        preview = self.preview('third')
        self.assertEqual(preview['recycledProductCount'], 1)
        response = self.save(self.pruned('third'), deletionPreview=preview)
        self.assertEqual(response.status_code, 200, response.content)
        self.recycled.refresh_from_db()
        self.assertEqual((self.recycled.category, self.recycled.level_four), ('默认分类', ''))
        self.assertIsNotNone(self.recycled.deleted_at)

    def test_legacy_delete_and_replace_all_fail_safely(self):
        response = self.save(self.pruned(), categoryDeleteMode=None)
        self.assertEqual(response.status_code, 409)
        response = views.replace_all(self.factory.post('/', data=json.dumps({'categories': self.pruned(),
            'categoryMaxDepth': 4, 'categoryRevision': views.configuration_revision_value(views.PRODUCT_CATEGORY_CONFIGURATION_KEY),
            'products': [], 'parameters': [], 'certificates': []}), content_type='application/json'))
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(views.current_category_tree_items(), self.tree)

    def test_delete_cannot_combine_unconfirmed_rename_or_product_updates(self):
        preview = self.preview()
        tree = self.pruned(); tree[0]['name'] = '更改目标上级'
        self.assertEqual(self.save(tree, deletionPreview=preview).status_code, 409)
        self.assertEqual(self.save(self.pruned(), deletionPreview=preview, productUpdates=[{'id': self.active.pk}]).status_code, 400)
        self.assertEqual(views.current_category_tree_items(), self.tree)


class DefaultCategoryMigrationTests(TestCase):
    def run_migration(self):
        module = importlib.import_module('product_archive.migrations.0087_default_categories')
        module.initialize_defaults(apps, type('Editor', (), {'connection': connection})())

    def test_existing_and_historical_paths_permissions_and_rerun(self):
        with transaction.atomic():
            views.synchronize_category_records([{'id': 'a', 'name': '设备', 'children': [
                {'id': 'b', 'name': '讲台', 'children': [{'id': 'c', 'name': '触控'}]},
                {'id': 'existing-default', 'name': '默认分类', 'children': []},
                {'id': 'later', 'name': '后续分类', 'children': []},
            ]}])
        valid = views.upsert_product({'name': '有效', 'productDomain': '设备', 'levelTwo': '讲台', 'category': '触控'})
        original = ProductArchiveProduct.objects.values().get(pk=valid.pk)
        orphan = ProductArchiveProduct.objects.create(name='历史', product_domain='设备', level_two='旧分类', category='旧子类',
            deleted_at=timezone.now(), payload={'priceInfo': {'bomPrice': 123}, views.PRODUCT_DELETE_LINK_SNAPSHOT_KEY: {'preserved': True}})
        deleted_at = orphan.deleted_at
        group = ProductArchiveFieldPermissionGroup.objects.create(name='普通组', field_permissions={'name': 'edit'},
            payload={'domainFieldPermissions': {'设备': {'customOnly': 'readonly', 'name': 'edit'}}})
        self.run_migration()
        self.assertEqual(ProductArchiveProduct.objects.values().get(pk=valid.pk), original)
        orphan.refresh_from_db(); group.refresh_from_db()
        self.assertEqual(views.product_category_path(orphan), ('设备', '默认分类'))
        self.assertEqual(orphan.category_node.key, 'existing-default')
        self.assertEqual(orphan.deleted_at, deleted_at)
        self.assertEqual(orphan.payload['priceInfo'], {'bomPrice': 123})
        self.assertEqual(orphan.payload[views.PRODUCT_DELETE_LINK_SNAPSHOT_KEY], {'preserved': True})
        permissions = group.payload['domainFieldPermissions']
        self.assertEqual(permissions['设备'], {'customOnly': 'readonly', 'name': 'edit'})
        self.assertEqual(permissions['默认分类']['customOnly'], 'hidden')
        tree = views.current_category_tree_items()
        self.assertEqual(tree[0]['children'][-1]['id'], 'existing-default')
        counts = (ProductArchiveCategory.objects.count(), ProductArchiveHistory.objects.count())
        self.run_migration()
        self.assertEqual((ProductArchiveCategory.objects.count(), ProductArchiveHistory.objects.count()), counts)

    def test_fresh_and_legacy_serialized_tree_receive_defaults(self):
        ProductArchiveCategory.objects.all().delete(); ProductArchiveCategoryTree.objects.all().delete()
        self.run_migration()
        response = views.categories(AdminRequestFactory().put('/', data=json.dumps({
            'items': [], 'categoryDeleteMode': 'moveToDefault', 'categoryMaxDepth': 4,
            'revision': views.configuration_revision_value(views.PRODUCT_CATEGORY_CONFIGURATION_KEY),
        }), content_type='application/json'))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(views.current_category_tree_items()[0]['name'], '默认分类')
        self.assertEqual(ProductArchiveCategory.objects.count(), 4)
        ProductArchiveCategory.objects.all().delete()
        ProductArchiveCategoryTree.objects.update_or_create(key='default', defaults={'items': [{'id': 'legacy', 'name': '旧域'}]})
        self.run_migration()
        self.assertEqual(views.current_category_tree_items()[0]['id'], 'legacy')
        self.assertEqual(views.current_category_tree_items()[-1]['name'], '默认分类')


@skipUnless(connection.vendor == 'postgresql', 'Requires PostgreSQL row locks')
class DefaultCategoryConcurrencyTests(DefaultCategoryFixture, TransactionTestCase):
    def test_restoration_while_waiting_invalidates_confirmation(self):
        preview = self.preview()
        started, pids = threading.Event(), []
        def remove():
            try:
                with connection.cursor() as cursor:
                    cursor.execute('SELECT pg_backend_pid()'); pids.append(cursor.fetchone()[0])
                started.set()
                return self.save(self.pruned(), deletionPreview=preview).status_code
            finally: connections.close_all()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                views.lock_configuration_state(views.PRODUCT_CATEGORY_CONFIGURATION_KEY)
                future = pool.submit(remove)
                self.assertTrue(started.wait(5))
                deadline, blocked = time.monotonic() + 5, False
                while time.monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute('SELECT EXISTS (SELECT 1 FROM pg_locks WHERE pid=%s AND NOT granted)', pids)
                        blocked = cursor.fetchone()[0]
                    if blocked: break
                    time.sleep(.02)
                self.assertTrue(blocked)
                response = views.product_detail(self.factory.post('/', data=json.dumps({'restore': True,
                    'revision': views.item_revision(self.recycled)}), content_type='application/json'), self.recycled.pk)
                self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(future.result(timeout=10), 409)
        self.assertEqual(views.current_category_tree_items(), self.tree)
