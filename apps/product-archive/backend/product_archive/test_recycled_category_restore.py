import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from unittest import skipUnless

from django.db import connection, connections, transaction
from django.test import TestCase, TransactionTestCase

from . import views
from .models import (
    ProductArchiveCategory, ProductArchiveCertificate, ProductArchiveFieldPermissionGroup,
    ProductArchiveHistory, ProductArchiveProduct, ProductArchiveProductParameter,
)
from .test_support import AdminRequestFactory, set_business_identity


class RecycledCategoryFixture:
    def setUp(self):
        self.factory = AdminRequestFactory()
        self.tree = [{'id': 'domain', 'name': '合作设备', 'children': [
            {'id': 'second', 'name': '显示类', 'children': [
                {'id': 'third', 'name': '显示器', 'children': [{'id': 'fourth', 'name': '大屏'}]},
            ]},
            {'id': 'second-keep', 'name': '人工智能', 'children': [
                {'id': 'third-keep', 'name': '教学设备', 'children': [{'id': 'fourth-keep', 'name': '实验台'}]},
            ]},
        ]}, {'id': 'other-domain', 'name': '自制设备', 'children': []}]
        with transaction.atomic():
            views.synchronize_category_records(self.tree)
        self.item = views.upsert_product({'name': '回收分类产品', 'productDomain': '合作设备',
            'levelTwo': '显示类', 'category': '显示器',
            'priceInfo': {'bomPrice': 120}, 'documentUrls': {'brochure': 'https://example.com/product.pdf'}})
        self.parameter = views.upsert_product_parameter({'id': 'recycled-parameter',
            'productId': self.item.pk, 'bid': '保留参数'})
        self.certificate = views.upsert_certificate({'id': 'recycled-certificate',
            'name': '保留证书', 'type': '检测报告', 'ownerProductId': self.item.pk, 'productIds': [self.item.pk]})
        response = views.product_detail(self.factory.delete(f'/api/product-archive/products/{self.item.pk}/'), self.item.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.item.refresh_from_db()
        self.category_revision = views.configuration_revision_value(views.PRODUCT_CATEGORY_CONFIGURATION_KEY)
        views.configuration_revision_value(views.PRODUCT_PERMISSION_CONFIGURATION_KEY)

    def save_tree(self, tree):
        return views.categories(self.factory.put('/api/product-archive/categories/',
            data=json.dumps({'items': tree, 'revision': self.category_revision, 'categoryMaxDepth': 4}),
            content_type='application/json'))

    def tree_without_second(self):
        tree = deepcopy(self.tree)
        tree[0]['children'].pop(0)
        return tree

    def restore(self, category_path=None, user_id=None):
        payload = {'restore': True, 'revision': views.item_revision(self.item)}
        if category_path is not None:
            payload['categoryPath'] = category_path
        request = self.factory.post(f'/api/product-archive/products/{self.item.pk}/',
            data=json.dumps(payload), content_type='application/json')
        if user_id:
            set_business_identity(request, user_id)
        return views.product_detail(request, self.item.pk)

    def assert_only_category_binding_detached(self, before):
        after = ProductArchiveProduct.objects.filter(pk=self.item.pk).values().get()
        self.assertIsNone(after['category_node_id'])
        self.assertEqual(after, {**before, 'category_node_id': None})

    def valid_target(self):
        return {'productDomain': '合作设备', 'levelTwo': '人工智能', 'category': '教学设备', 'levelFour': '实验台'}


class RecycledCategoryRestoreTests(RecycledCategoryFixture, TestCase):
    def test_deleting_third_level_with_only_recycled_products_keeps_archive_and_snapshot(self):
        before = ProductArchiveProduct.objects.filter(pk=self.item.pk).values().get()
        tree = deepcopy(self.tree)
        tree[0]['children'][0]['children'] = []
        response = self.save_tree(tree)
        self.assertEqual(response.status_code, 200, response.content)
        self.assert_only_category_binding_detached(before)
        self.assertFalse(ProductArchiveCategory.objects.filter(key__in=['third', 'fourth']).exists())

    def test_deleting_second_branch_with_recycled_products_does_not_rebind_on_later_saves(self):
        before = ProductArchiveProduct.objects.filter(pk=self.item.pk).values().get()
        response = self.save_tree(self.tree_without_second())
        self.assertEqual(response.status_code, 200, response.content)
        self.assert_only_category_binding_detached(before)
        self.category_revision = json.loads(response.content)['revision']
        response = self.save_tree(self.tree)
        self.assertEqual(response.status_code, 200, response.content)
        self.item.refresh_from_db()
        self.assertIsNone(self.item.category_node_id)
        self.assert_only_category_binding_detached(before)
        # The same historical path may be restored once it exists again.
        response = self.restore()
        self.assertEqual(response.status_code, 200, response.content)
        self.item.refresh_from_db()
        self.assertEqual(self.item.category_node.key, 'third')

    def test_active_product_in_removed_branch_rolls_back_all_changes(self):
        active = views.upsert_product({'name': '使用中的产品', 'productDomain': '合作设备',
            'levelTwo': '显示类', 'category': '显示器'})
        before = list(ProductArchiveProduct.objects.order_by('pk').values())
        history_count = ProductArchiveHistory.objects.count()
        response = self.save_tree(self.tree_without_second())
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(list(ProductArchiveProduct.objects.order_by('pk').values()), before)
        self.assertEqual(views.current_category_tree_items(), self.tree)
        self.assertEqual(views.configuration_revision_value(views.PRODUCT_CATEGORY_CONFIGURATION_KEY), self.category_revision)
        self.assertEqual(ProductArchiveHistory.objects.count(), history_count)
        self.assertIsNone(active.deleted_at)

    def test_invalid_original_category_requires_selection_without_restoring_relations(self):
        self.assertEqual(self.save_tree(self.tree_without_second()).status_code, 200)
        before = ProductArchiveProduct.objects.filter(pk=self.item.pk).values().get()
        history_count = ProductArchiveHistory.objects.count()
        response = self.restore()
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(json.loads(response.content)['code'], 'PRODUCT_RESTORE_CATEGORY_REQUIRED')
        self.assertEqual(ProductArchiveProduct.objects.filter(pk=self.item.pk).values().get(), before)
        self.parameter.refresh_from_db()
        self.certificate.refresh_from_db()
        self.assertIsNone(self.parameter.product_id)
        self.assertEqual(self.certificate.product_ids, [])
        self.assertEqual(ProductArchiveHistory.objects.count(), history_count)

    def test_selected_valid_fourth_category_restores_bindings_and_audits_category_change(self):
        self.assertEqual(self.save_tree(self.tree_without_second()).status_code, 200)
        response = self.restore(self.valid_target())
        self.assertEqual(response.status_code, 200, response.content)
        self.item.refresh_from_db()
        self.parameter.refresh_from_db()
        self.certificate.refresh_from_db()
        self.assertIsNone(self.item.deleted_at)
        self.assertEqual(self.item.category_node.key, 'fourth-keep')
        self.assertEqual(self.item.level_four, '实验台')
        self.assertEqual(self.parameter.product_id, self.item.pk)
        self.assertEqual(self.certificate.product_ids, [self.item.pk])
        self.assertEqual(self.item.payload['priceInfo']['bomPrice'], 120)
        self.assertEqual(self.item.payload['documentUrls']['brochure'], 'https://example.com/product.pdf')
        summary = json.loads(response.content)['historyItem']['summary']
        self.assertIn('【产品分类】合作设备 / 显示类 / 显示器 > 合作设备 / 人工智能 / 教学设备 / 实验台', summary)

    def test_invalid_cross_domain_or_malformed_paths_leave_archive_untouched(self):
        self.assertEqual(self.save_tree(self.tree_without_second()).status_code, 200)
        before = ProductArchiveProduct.objects.filter(pk=self.item.pk).values().get()
        for target in ('invalid', {'productDomain': '自制设备'},
            {**self.valid_target(), 'category': '不存在'}, {**self.valid_target(), 'levelTwo': ''}):
            response = self.restore(target)
            self.assertEqual(response.status_code, 400, response.content)
            self.assertEqual(ProductArchiveProduct.objects.filter(pk=self.item.pk).values().get(), before)

    def test_restore_selection_requires_category_edit_and_restore_permissions(self):
        self.assertEqual(self.save_tree(self.tree_without_second()).status_code, 200)
        before = ProductArchiveProduct.objects.filter(pk=self.item.pk).values().get()
        for user_id, permissions in (
            ('restore-readonly-category', {'productCreateDelete': 'edit', 'categoryInfo': 'readonly'}),
            ('restore-no-delete', {'productCreateDelete': 'readonly', 'categoryInfo': 'edit'}),
        ):
            ProductArchiveFieldPermissionGroup.objects.create(name=user_id,
                scopes={'employees': [{'id': user_id, 'name': user_id}]}, field_permissions=permissions)
            response = self.restore(self.valid_target(), user_id=user_id)
            self.assertEqual(response.status_code, 403, response.content)
            self.assertEqual(ProductArchiveProduct.objects.filter(pk=self.item.pk).values().get(), before)

    def test_restore_respects_managed_domain_scope(self):
        user_id = 'restore-other-domain'
        ProductArchiveFieldPermissionGroup.objects.create(name=user_id,
            scopes={'employees': [{'id': user_id, 'name': user_id}],
                'managedDomains': [{'id': 'other-domain', 'name': '自制设备'}]},
            field_permissions={'productCreateDelete': 'edit', 'categoryInfo': 'edit'})
        before = ProductArchiveProduct.objects.filter(pk=self.item.pk).values().get()
        response = self.restore(self.valid_target(), user_id=user_id)
        self.assertEqual(response.status_code, 403, response.content)
        self.assertEqual(ProductArchiveProduct.objects.filter(pk=self.item.pk).values().get(), before)

    def test_unchanged_valid_path_can_restore_without_category_edit_permission(self):
        user_id = 'restore-original-category'
        ProductArchiveFieldPermissionGroup.objects.create(name=user_id,
            scopes={'employees': [{'id': user_id, 'name': user_id}]},
            field_permissions={'productCreateDelete': 'edit', 'categoryInfo': 'readonly'})
        response = self.restore(user_id=user_id)
        self.assertEqual(response.status_code, 200, response.content)
        self.item.refresh_from_db()
        self.assertIsNone(self.item.deleted_at)
        self.assertEqual(self.item.category_node.key, 'third')

    def test_parent_rename_keeps_recycled_binding_and_normal_restore(self):
        original_id = self.item.category_node_id
        tree = deepcopy(self.tree)
        tree[0]['children'][0]['name'] = '显示设备'
        self.assertEqual(self.save_tree(tree).status_code, 200)
        self.item.refresh_from_db()
        self.assertEqual(self.item.level_two, '显示设备')
        self.assertEqual(self.item.category_node_id, original_id)
        response = self.restore()
        self.assertEqual(response.status_code, 200, response.content)
        self.item.refresh_from_db()
        self.assertEqual(self.item.category_node_id, original_id)

    def test_full_replace_can_remove_recycled_category_without_modifying_archive(self):
        before = ProductArchiveProduct.objects.filter(pk=self.item.pk).values().get()
        response = views.replace_all(self.factory.post('/api/product-archive/replace-all/',
            data=json.dumps({'products': [], 'parameters': [], 'certificates': [],
                'categories': self.tree_without_second(), 'categoryRevision': self.category_revision,
                'categoryMaxDepth': 4}), content_type='application/json'))
        self.assertEqual(response.status_code, 200, response.content)
        self.assert_only_category_binding_detached(before)


@skipUnless(connection.vendor == 'postgresql', 'Requires PostgreSQL row locks')
class RecycledCategoryConcurrencyTests(RecycledCategoryFixture, TransactionTestCase):
    def test_restore_waits_for_category_deletion_and_cannot_reactivate_a_missing_path(self):
        started = threading.Event()
        restore_pid = []
        revision = views.item_revision(self.item)

        def restore():
            try:
                with connection.cursor() as cursor:
                    cursor.execute('SELECT pg_backend_pid()')
                    restore_pid.append(cursor.fetchone()[0])
                started.set()
                response = views.product_detail(AdminRequestFactory().post(
                    f'/api/product-archive/products/{self.item.pk}/',
                    data=json.dumps({'restore': True, 'revision': revision}),
                    content_type='application/json'), self.item.pk)
                return response.status_code, json.loads(response.content)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                views.lock_configuration_state(views.PRODUCT_CATEGORY_CONFIGURATION_KEY)
                future = pool.submit(restore)
                self.assertTrue(started.wait(5))
                deadline = time.monotonic() + 5
                blocked = False
                while time.monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute('SELECT EXISTS (SELECT 1 FROM pg_locks WHERE pid = %s AND NOT granted)', restore_pid)
                        blocked = cursor.fetchone()[0]
                    if blocked or future.done():
                        break
                    time.sleep(.02)
                self.assertTrue(blocked, 'restore must wait for the category mutation')
                response = self.save_tree(self.tree_without_second())
                self.assertEqual(response.status_code, 200, response.content)
            status, data = future.result(timeout=10)
        self.assertEqual(status, 409, data)
        self.assertEqual(data['code'], 'PRODUCT_RESTORE_CATEGORY_REQUIRED')
        self.item.refresh_from_db()
        self.assertIsNotNone(self.item.deleted_at)
        self.assertIsNone(self.item.category_node_id)

    def test_category_delete_waits_for_restore_and_then_rejects_active_product(self):
        started = threading.Event()
        writer_pid = []

        def remove_category():
            try:
                with connection.cursor() as cursor:
                    cursor.execute('SELECT pg_backend_pid()')
                    writer_pid.append(cursor.fetchone()[0])
                started.set()
                return self.save_tree(self.tree_without_second()).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                views.lock_configuration_state(views.PRODUCT_CATEGORY_CONFIGURATION_KEY)
                future = pool.submit(remove_category)
                self.assertTrue(started.wait(5))
                deadline = time.monotonic() + 5
                blocked = False
                while time.monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute('SELECT EXISTS (SELECT 1 FROM pg_locks WHERE pid = %s AND NOT granted)', writer_pid)
                        blocked = cursor.fetchone()[0]
                    if blocked or future.done():
                        break
                    time.sleep(.02)
                self.assertTrue(blocked, 'category deletion must wait for restoration')
                response = self.restore()
                self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(future.result(timeout=10), 409)
        self.item.refresh_from_db()
        self.assertIsNone(self.item.deleted_at)
        self.assertEqual(self.item.category_node.key, 'third')
