"""Module settings, data migration and media across every category level."""
import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless
from unittest.mock import patch

from django.apps import apps
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import resolve
from django.utils import timezone

from . import views, category_media, internal_catalog
from .domains.context import storage_scope
from .domains.middleware import DomainCompatibilityMiddleware
from .domains.settings_v2 import category_plan, migrate_domain
from .file_access import resolve_product_archive_file_path
from .file_cleanup import cleanup_orphaned_archive_files, stored_file_references
from .models import ProductArchiveCategory as Category, ProductArchiveProduct as Product, ProductArchiveDomainFieldConfig as Config, ProductArchiveFieldPermissionGroup as Group
from .test_support import AdminRequestFactory, set_business_identity


class CategoryPlanTests(SimpleTestCase):
    def node(self, pk, name, parent=None, order=0):
        return dict(id=pk, key=str(pk), name=name, parent_id=parent, sort_order=order, level=1, introduction_media={})

    def test_first_sibling_follows_sort_order_and_missing_children_fall_back_to_parent(self):
        rows = [self.node(1, '模块'), self.node(2, '默认分类', 1), self.node(3, '后', 1, 4), self.node(4, '先', 1, 2), self.node(5, '默认分类', 2), self.node(6, '默认分类', 5)]
        mapping, kept = category_plan(rows)
        self.assertEqual([mapping[key] for key in (2, 5, 6)], [4, 4, 4])
        self.assertEqual(set(kept), {1, 3, 4})

    def test_real_children_of_default_nodes_survive_and_merge_matching_siblings(self):
        rows = [self.node(1, '模块'), self.node(2, '正常', 1), self.node(3, '默认分类', 1), self.node(4, '子类', 2), self.node(5, '子类', 3), self.node(6, '细分', 5)]
        mapping, kept = category_plan(rows)
        self.assertEqual(mapping[5], 4)
        self.assertEqual(kept[6]['parent_id'], 4)
        self.assertEqual(kept[6]['level'], 4)


@skipUnless(connection.vendor == 'postgresql', 'Uses physically isolated module schemas')
class ModuleSettingsTests(TestCase):
    def setUp(self):
        self.factory = AdminRequestFactory()
        self.scope = storage_scope('self-equipment')
        self.scope.__enter__()
        self.addCleanup(self.scope.__exit__, None, None, None)
        self.org = patch.object(views, 'get_auth_organization_snapshot', return_value=([], [], 1))
        self.org.start(); self.addCleanup(self.org.stop)
        self.root = Category.objects.get(parent__isnull=True)
        self.first = Category.objects.create(key='FIRST', name='一级', parent=self.root, level=2, sort_order=0)
        self.second = Category.objects.create(key='SECOND', name='二级', parent=self.first, level=3)
        self.third = Category.objects.create(key='THIRD', name='三级', parent=self.second, level=4)

    def request(self, path, method='GET', data=None, user=None):
        request = self.factory.generic(method, '/api/product-archive/domains/self-equipment/' + path, data=json.dumps(data or {}), content_type='application/json')
        if user: set_business_identity(request, user)
        def handle(req):
            match = resolve(req.path)
            return match.func(req, *match.args, **match.kwargs)
        return DomainCompatibilityMiddleware(handle)(request)

    def body(self, response, status=200):
        self.assertEqual(response.status_code, status, response.content[:1000])
        return json.loads(response.content)

    def test_migration_moves_active_and_recycled_products_preserving_values_permissions_and_media(self):
        default = Category.objects.create(key='DEFAULT', name='默认分类', parent=self.root, level=2)
        child = Category.objects.create(key='DEFAULT-CHILD', name='默认分类', parent=default, level=3)
        video = {'id': 'a'*32, 'path': f'category_media/{child.pk}/{"a"*32}.mp4', 'title': '原视频'}
        child.introduction_media = {'videos': [video]}; child.save()
        group = Group.objects.create(name='保留权限', field_permissions={'name': 'readonly'}, scopes={'employees': [{'id': 'USER'}]})
        Config.objects.update_or_create(key='default', defaults={'items': {'自制设备': []}})
        rows = [Product.objects.create(name='迁移产品', product_domain='自制设备', level_two='默认分类', category='默认分类', category_node=child, kingdee_code=f'KEEP-{index}', deleted_at=timezone.now() if index else None, payload={'priceInfo': {'bomPrice': 123}, 'customFields': {'keep': '原数据'}}) for index in range(2)]
        result = migrate_domain(apps, connection.alias)
        self.assertEqual(result['movedProducts'], 2)
        self.assertFalse(Category.objects.filter(name='默认分类').exists())
        for index, product in enumerate(rows):
            product.refresh_from_db()
            self.assertEqual((product.category_node_id, product.level_two, product.category, product.level_four), (self.first.pk, '一级', '', ''))
            self.assertEqual(product.payload['priceInfo'], {'bomPrice': 123})
            self.assertEqual(bool(product.deleted_at), bool(index))
            self.assertEqual(product.kingdee_code, f'KEEP-{index}')
        group.refresh_from_db(); self.assertEqual(group.field_permissions, {'name': 'readonly'})
        self.assertEqual(Config.objects.get(key='default').items, {})
        self.first.refresh_from_db()
        self.assertEqual(category_media.category_video_items(self.first)[0]['path'], video['path'])
        self.assertTrue(all(all(values.values()) for values in views.domain_field_config_payload()['enabledByDomain'].values()))

    def test_edit_migrated_product_keeps_parent_binding_and_empty_lower_categories(self):
        default = Category.objects.create(key='DEFAULT', name='默认分类', parent=self.root, level=2)
        child = Category.objects.create(key='DEFAULT-CHILD', name='默认分类', parent=default, level=3)
        product = Product.objects.create(name='迁移前名称', kingdee_code='EDIT-PARENT', product_domain='自制设备', level_two='默认分类', category='默认分类', category_node=child)
        migrate_domain(apps, connection.alias)
        product.refresh_from_db()
        self.assertEqual(product.category_node_id, self.first.pk)
        self.assertTrue(Category.objects.filter(parent=self.first).exists())

        result = self.body(self.request(f'products/{product.pk}/', 'PATCH', {
            'name': '只修改产品名称', 'revision': views.item_revision(product),
        }))

        product.refresh_from_db()
        self.assertEqual(product.name, '只修改产品名称')
        self.assertEqual((product.category_node_id, product.level_two, product.category, product.level_four), (self.first.pk, '一级', '', ''))
        self.assertEqual((result['item']['levelTwo'], result['item']['category'], result['item']['levelFour']), ('一级', '', ''))

    def test_internal_catalog_keeps_exact_parent_paths_and_legacy_display_fields(self):
        factory = AdminRequestFactory()
        for index, node in enumerate((self.root, self.first, self.second, self.third)):
            names = ['自制设备', '一级', '二级', '三级'][:index + 1]
            values = (names + ['', '', ''])[:4]
            product = Product.objects.create(
                name=f'路径 {index}', kingdee_code=f'PATH-{index}', category_node=node,
                product_domain=values[0], level_two=values[1], category=values[2], level_four=values[3],
            )
            with patch.object(internal_catalog, 'validate_internal_service_request', return_value={'serviceName': 'maijie-mall-backend'}):
                listing = self.body(internal_catalog.product_catalog_products(factory.get('/', {'productIds': str(product.pk)})))
                detail = self.body(internal_catalog.product_catalog_product_detail(factory.get('/'), product.pk))
            self.assertEqual(len(listing['items']), 1)
            competitive = internal_catalog._competitive_catalog_product_payload(product)
            self.assertEqual([detail['item'][key] for key in ('productDomain', 'levelTwo', 'category', 'levelFour')], values)
            for payload in (listing['items'][0], competitive):
                self.assertEqual(payload['categoryPath'], names)
                self.assertEqual(payload['category_a'], values[1] or '未分类')
                self.assertEqual(payload['category_b'], values[2] or '其他')

    def test_migrated_media_streams_original_files_and_survives_orphan_cleanup(self):
        with TemporaryDirectory() as directory, override_settings(BASE_DIR=Path(directory)):
            default = Category.objects.create(key='DEFAULT', name='默认分类', parent=self.root, level=2)
            contents = {'videos': b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 80, 'files': b'%PDF-1.7\nretained'}
            media = {}
            for kind, item_id, suffix in (('videos', 'a' * 32, 'mp4'), ('files', 'b' * 32, 'pdf')):
                item = {'id': item_id, 'path': f'category_media/{default.pk}/{item_id}.{suffix}', 'name': f'intro.{suffix}', 'title': '保留资料'}
                disk_path = resolve_product_archive_file_path(item['path'])
                disk_path.parent.mkdir(parents=True, exist_ok=True)
                disk_path.write_bytes(contents[kind])
                media[kind] = [item]
            default.introduction_media = media
            default.save()
            orphan = resolve_product_archive_file_path(f'category_media/{default.pk}/orphan.mp4')
            orphan.write_bytes(b'orphan')

            migrate_domain(apps, connection.alias)
            self.assertFalse(Category.objects.filter(pk=default.pk).exists())
            self.first.refresh_from_db()
            payload = self.body(self.request(f'categories/by-key/{self.first.key}/media/'))
            for kind in ('videos', 'files'):
                original_path = media[kind][0]['path']
                self.assertEqual(self.first.introduction_media[kind][0]['path'], original_path)
                self.assertIn(original_path, stored_file_references())
                response = self.request(payload[kind][0]['url'].removeprefix('/api/product-archive/'))
                self.assertEqual(response.status_code, 200)
                try:
                    self.assertEqual(b''.join(response.streaming_content), contents[kind])
                finally:
                    with patch('django.http.response.signals.request_finished.send'):
                        response.close()

            removed = cleanup_orphaned_archive_files(older_than_seconds=0)
            self.assertEqual(removed, [f'category_media/{default.pk}/orphan.mp4'])
            self.assertFalse(orphan.exists())
            for kind in ('videos', 'files'):
                self.assertEqual(resolve_product_archive_file_path(media[kind][0]['path']).read_bytes(), contents[kind])

    def test_media_api_accepts_every_level_without_inheriting_parent_videos(self):
        with TemporaryDirectory() as directory, override_settings(BASE_DIR=Path(directory)):
            for category in (self.root, self.first, self.second, self.third):
                path = f'categories/by-key/{category.key}/media/'
                current = self.body(self.request(path))
                self.assertEqual(current['videos'], [])
                upload = self.factory.post('/api/product-archive/', {'kind': 'video', 'revision': current['revision'], 'file': SimpleUploadedFile('intro.mp4', b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 80, content_type='video/mp4')})
                result = self.body(category_media.category_media(upload, category.pk))
                self.body(self.request(path, 'PATCH', {'revision': result['revision'], 'videos': [{'id': result['videos'][0]['id'], 'title': category.name, 'body': '正文'}]}))
                category.refresh_from_db()
                self.assertEqual(internal_catalog._internal_category_row(category)['introductionVideos'][0]['title'], category.name)
                self.body(self.request(path, user='DENIED'), 403)
            for category in (self.root, self.first, self.second, self.third):
                self.assertEqual(len(self.body(self.request(f'categories/by-key/{category.key}/media/'))['videos']), 1)

    def delete_first(self):
        data = self.body(self.request('categories/'))
        data['items'][0]['children'] = []
        return self.request('categories/', 'PUT', {'revision': data['revision'], 'items': data['items'], 'categoryMaxDepth': 4, 'categoryDeleteMode': 'blockInUse'})

    def test_delete_blocks_active_products(self):
        Product.objects.create(name='在用', product_domain='自制设备', level_two='一级', category='二级', level_four='三级', category_node=self.third)
        self.body(self.delete_first(), 409)
        self.assertTrue(Category.objects.filter(pk=self.third.pk).exists())

    def test_delete_blocks_recycled_products(self):
        Product.objects.create(name='回收', product_domain='自制设备', level_two='一级', category_node=self.first, deleted_at=timezone.now())
        self.body(self.delete_first(), 409)
        self.assertTrue(Category.objects.filter(pk=self.first.pk).exists())

    def test_delete_blocks_recycled_products_with_only_a_legacy_category_path(self):
        Product.objects.create(name='旧回收', product_domain='自制设备', level_two='一级', category='二级', category_node=None, deleted_at=timezone.now())
        self.body(self.delete_first(), 409)
        self.assertTrue(Category.objects.filter(pk=self.second.pk).exists())

    def test_delete_blocks_recycled_products_under_a_missing_legacy_descendant(self):
        product = Product.objects.create(name='旧下级回收', product_domain='自制设备', level_two='一级', category='已删除的旧下级', category_node=None, deleted_at=timezone.now())
        preview = self.body(self.request('categories/deletion-preview/?categoryId=FIRST'))
        self.assertEqual((preview['productCount'], preview['recycledProductCount']), (1, 1))
        self.body(self.delete_first(), 409)
        self.assertTrue(Category.objects.filter(pk=self.first.pk).exists())
        product.refresh_from_db()
        self.assertIsNone(product.category_node_id)
        self.assertEqual(product.category, '已删除的旧下级')

    def test_retired_field_switches_cannot_disable_fields_when_saving_permissions(self):
        views.save_domain_field_config({'自制设备': []})
        self.assertEqual(Config.objects.get(key='default').items, {})
        self.assertTrue(all(views.domain_field_config_payload()['enabledByDomain']['自制设备'].values()))

    def test_delete_blocks_descendant_media_even_without_products(self):
        self.third.introduction_media = {'videos': [{'id': 'test', 'title': '保留介绍'}]}; self.third.save()
        self.body(self.delete_first(), 409)
        self.third.refresh_from_db(); self.assertEqual(self.third.introduction_media['videos'][0]['title'], '保留介绍')

    def test_empty_category_can_be_deleted_without_recreating_defaults(self):
        self.body(self.delete_first())
        self.assertEqual(Category.objects.count(), 1)

    def test_old_client_cannot_recreate_defaults_or_request_automatic_transfer(self):
        data = self.body(self.request('categories/'))
        payload = {'revision': data['revision'], 'items': deepcopy(data['items']), 'categoryMaxDepth': 4, 'categoryDeleteMode': 'moveToDefault'}
        self.body(self.request('categories/', 'PUT', payload), 409)
        payload['categoryDeleteMode'] = 'blockInUse'
        payload['items'][0]['children'].append({'id': 'BAD', 'name': '默认分类'})
        self.body(self.request('categories/', 'PUT', payload), 400)
