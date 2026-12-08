"""Migration and compatibility cases beyond the initial module-settings audit."""
import json
from copy import deepcopy
from unittest import skipUnless
from unittest.mock import patch

from django.apps import apps
from django.db import connection, transaction
from django.test import TestCase
from django.urls import resolve
from django.utils import timezone

from . import views
from .domains.context import storage_scope
from .domains.middleware import DomainCompatibilityMiddleware
from .domains.settings_v2 import migrate_domain
from .models import (
    ProductArchiveCategory as Category,
    ProductArchiveConfigurationRevision as Revision,
    ProductArchiveDomainFieldConfig as Config,
    ProductArchiveFieldDefinition as Field,
    ProductArchiveFieldPermissionGroup as Group,
    ProductArchiveHistory as History,
    ProductArchiveProduct as Product,
)
from .test_support import AdminRequestFactory


@skipUnless(connection.vendor == 'postgresql', 'Uses physically isolated module schemas')
class ModuleSettingsEdgeCasesTests(TestCase):
    def setUp(self):
        self.factory = AdminRequestFactory()
        scope = storage_scope('self-equipment')
        scope.__enter__()
        self.addCleanup(scope.__exit__, None, None, None)
        self.root = Category.objects.get(parent__isnull=True)
        self.first = Category.objects.create(key='EDGE-FIRST', name='一级', parent=self.root, level=2)
        org = patch.object(views, 'get_auth_organization_snapshot', return_value=([], [], 1))
        org.start()
        self.addCleanup(org.stop)

    def request(self, path, method='GET', data=None):
        request = self.factory.generic(method, '/api/product-archive/domains/self-equipment/' + path,
                                       data=json.dumps(data or {}), content_type='application/json')

        def handle(req):
            match = resolve(req.path)
            return match.func(req, *match.args, **match.kwargs)

        return DomainCompatibilityMiddleware(handle)(request)

    def body(self, response, status=200):
        self.assertEqual(response.status_code, status, response.content[:1000])
        return json.loads(response.content)

    def test_merge_duplicate_normal_descendants_keeps_target_ids_and_product_history(self):
        kept_second = Category.objects.create(key='KEPT-SECOND', name='二级', parent=self.first, level=3)
        kept_third = Category.objects.create(key='KEPT-THIRD', name='三级', parent=kept_second, level=4)
        default = Category.objects.create(key='EDGE-DEFAULT', name='默认分类', parent=self.root, level=2)
        source_second = Category.objects.create(key='MERGE-SECOND', name='二级', parent=default, level=3)
        source_third = Category.objects.create(key='MERGE-THIRD', name='三级', parent=source_second, level=4)
        historical = {'productDomain': '自制设备', 'levelTwo': '默认分类', 'category': '二级', 'levelFour': '三级'}
        product = Product.objects.create(name='合并分支产品', product_domain='自制设备', level_two='默认分类',
                                         category='二级', level_four='三级', category_node=source_third,
                                         payload={**historical, 'savedSnapshot': deepcopy(historical)})
        old_history = History.objects.create(code='KEEP-HISTORY', target_type='product', target_id=str(product.pk),
                                            action='历史快照', payload={'after': deepcopy(historical)})

        result = migrate_domain(apps, connection.alias)

        self.assertEqual(result, {'removedCategories': 3, 'movedProducts': 1})
        self.assertFalse(Category.objects.filter(pk__in=[default.pk, source_second.pk, source_third.pk]).exists())
        self.assertTrue(Category.objects.filter(pk=kept_second.pk, key='KEPT-SECOND').exists())
        product.refresh_from_db()
        self.assertEqual(product.category_node_id, kept_third.pk)
        self.assertEqual((product.level_two, product.category, product.level_four), ('一级', '二级', '三级'))
        self.assertEqual(product.payload['savedSnapshot'], historical)
        old_history.refresh_from_db()
        self.assertEqual(old_history.payload, {'after': historical})
        migration_history = History.objects.get(action='取消默认分类并迁移归属', target_id=str(product.pk))
        self.assertEqual(migration_history.payload['before'], historical)
        self.assertEqual(migration_history.payload['after']['levelTwo'], '一级')

    def test_fallback_parent_and_promoted_child_restore_recycled_products(self):
        default = Category.objects.create(key='EDGE-DEFAULT', name='默认分类', parent=self.first, level=3)
        child = Category.objects.create(key='PROMOTED-CHILD', name='正常下级', parent=default, level=4)
        products = [
            Product.objects.create(name='停在父级', product_domain='自制设备', level_two='一级', category='默认分类',
                                   category_node=None, deleted_at=timezone.now()),
            Product.objects.create(name='保留下级', product_domain='自制设备', level_two='一级', category='默认分类',
                                   level_four='正常下级', category_node=child, deleted_at=timezone.now()),
        ]

        migrate_domain(apps, connection.alias)

        child.refresh_from_db()
        self.assertEqual((child.parent_id, child.level), (self.first.pk, 3))
        expected = [(self.first.pk, '', ''), (child.pk, '正常下级', '')]
        for product, category_values in zip(products, expected):
            product.refresh_from_db()
            self.assertEqual((product.category_node_id, product.category, product.level_four), category_values)
            self.body(self.request(f'products/{product.pk}/', 'POST', {'restore': True, 'revision': views.item_revision(product)}))
            product.refresh_from_db()
            self.assertIsNone(product.deleted_at)
            self.assertEqual((product.category_node_id, product.category, product.level_four), category_values)

    def test_merge_case_insensitive_names_produces_a_tree_that_can_still_be_saved(self):
        target = Category.objects.create(key='UPPERCASE', name='HDMI', parent=self.first, level=3)
        default = Category.objects.create(key='EDGE-DEFAULT', name='默认分类', parent=self.root, level=2)
        source = Category.objects.create(key='LOWERCASE', name='hdmi', parent=default, level=3)
        product = Product.objects.create(name='大小写合并', product_domain='自制设备', level_two='默认分类',
                                         category='hdmi', category_node=source)

        migrate_domain(apps, connection.alias)

        product.refresh_from_db()
        self.assertEqual((product.category_node_id, product.category), (target.pk, 'HDMI'))
        self.assertFalse(Category.objects.filter(pk=source.pk).exists())
        tree = self.body(self.request('categories/'))
        self.body(self.request('categories/', 'PUT', {
            'items': tree['items'], 'revision': tree['revision'], 'categoryMaxDepth': 4,
            'categoryDeleteMode': 'blockInUse',
        }))

    def test_existing_normal_fk_repairs_stale_default_category_cache(self):
        historical = {'productDomain': '自制设备', 'levelTwo': '默认分类', 'category': '', 'levelFour': ''}
        product = Product.objects.create(name='旧缓存产品', product_domain='自制设备', level_two='默认分类',
                                         category_node=self.first, payload={**historical, 'savedSnapshot': historical})

        result = migrate_domain(apps, connection.alias)

        self.assertEqual(result['movedProducts'], 1)
        product.refresh_from_db()
        self.assertEqual((product.category_node_id, product.level_two, product.category, product.level_four),
                         (self.first.pk, '一级', '', ''))
        self.assertEqual(product.payload['levelTwo'], '一级')
        self.assertEqual(product.payload['savedSnapshot'], historical)
        self.body(self.request(f'products/{product.pk}/', 'PATCH', {
            'revision': views.item_revision(product), 'name': '修复缓存后可编辑',
        }))

    def test_migration_error_rolls_back_changed_categories_and_product_paths(self):
        self.first.sort_order = 7
        self.first.save(update_fields=['sort_order'])
        Product.objects.create(name='无法解析的旧路径', product_domain='自制设备', level_two='已删除的分类',
                               category='默认分类', category_node=None, deleted_at=timezone.now())
        models = (Category, Product, Config, History, Revision)
        before = {model: list(model.objects.order_by('pk').values()) for model in models}

        with self.assertRaisesRegex(ValueError, '默认分类路径无法解析'):
            with transaction.atomic():
                migrate_domain(apps, connection.alias)

        for model in models:
            self.assertEqual(list(model.objects.order_by('pk').values()), before[model])

    def test_old_client_field_switches_do_not_hide_new_fields_or_change_readonly_acl(self):
        Group.objects.create(name=views.PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME, scopes={}, field_permissions={'name': 'edit'})
        readonly = Group.objects.create(name='保留只读', scopes={}, field_permissions={'name': 'readonly'},
                                        payload={'domainFieldPermissions': {'自制设备': {'name': 'readonly'}}})
        migrate_domain(apps, connection.alias)
        field = Field.objects.create(key='customFields.newAfterMigration', label='后续新增字段', enabled=True)
        settings = self.body(self.request('product-field-permissions/'))
        self.assertTrue(settings['domainFieldConfig']['enabledByDomain']['自制设备'][field.key])
        payload = {key: settings[key] for key in ('fields', 'groups', 'revision')}
        payload['domainFieldConfig'] = {'enabledByDomain': {'自制设备': []}}

        result = self.body(self.request('product-field-permissions/', 'PUT', payload))

        self.assertEqual(Config.objects.get(key='default').items, {})
        self.assertTrue(result['domainFieldConfig']['enabledByDomain']['自制设备'][field.key])
        saved_readonly = Group.objects.get(name=readonly.name)
        self.assertEqual(saved_readonly.field_permissions['name'], 'readonly')
        self.assertEqual(saved_readonly.payload['domainFieldPermissions']['自制设备']['name'], 'readonly')
        field.refresh_from_db()
        self.assertTrue(field.enabled)

    def test_permission_revision_rejects_a_stale_client_without_restoring_old_groups(self):
        Group.objects.create(name=views.PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME, scopes={}, field_permissions={'name': 'edit'})
        old = Group.objects.create(name='旧授权组', scopes={}, field_permissions={'name': 'edit'})
        settings = self.body(self.request('product-field-permissions/'))
        payload = {key: settings[key] for key in ('fields', 'groups', 'revision')}
        with transaction.atomic():
            state = views.lock_configuration_state(views.PRODUCT_PERMISSION_CONFIGURATION_KEY)
            old.delete()
            views.advance_configuration_revision(state)

        self.body(self.request('product-field-permissions/', 'PUT', payload), 409)

        self.assertFalse(Group.objects.filter(name='旧授权组').exists())
