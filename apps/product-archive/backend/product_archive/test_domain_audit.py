"""Full routing regressions against the migrated PostgreSQL storage."""
import json
from unittest import skipUnless
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.urls import resolve

from . import views, price_workflow
from .domains.context import permission_scope, storage_scope
from .domains.middleware import DomainCompatibilityMiddleware
from .models import (
    ProductArchiveProduct as Product,
    ProductArchiveProductParameter as Copy,
    ProductArchiveParameter as Parameter,
    ProductArchivePriceWorkflowSettings as WorkflowSettings,
    ProductArchiveFieldPermissionGroup as Group,
    ProductArchiveCategory as Category,
    ProductArchivePriceChangeSettings as ChangeSettings,
    ProductArchivePriceChangeFlow as Flow,
    ProductArchiveHistory as History,
)
from .test_support import AdminRequestFactory, set_business_identity


@skipUnless(connection.vendor == 'postgresql', 'Requires migrated PostgreSQL')
class DomainAuditTests(TestCase):
    def setUp(self):
        self.factory = AdminRequestFactory()
        self.products = {}
        for slug, name in [('self-equipment', '自制设备'), ('services', '服务产品')]:
            with storage_scope(slug):
                self.products[slug] = Product.objects.create(
                    name=name, product_domain=name, kingdee_code='AUDIT-'+slug,
                    payload={'priceInfo': {'bomPrice': 100, 'a1Approved': 200}},
                )
        self.org = patch.object(views, 'get_auth_organization_snapshot', return_value=([], [], 1))
        self.org.start()
        self.addCleanup(self.org.stop)

    def request(self, path, method='GET', data=None, user=None):
        request = self.factory.generic(method, '/api/product-archive/' + path,
            data=json.dumps(data or {}), content_type='application/json')
        if user:
            set_business_identity(request, user)
        def handle(req):
            match = resolve(req.path)
            return match.func(req, *match.args, **match.kwargs)
        return DomainCompatibilityMiddleware(handle)(request)

    def body(self, response, status=200):
        self.assertEqual(response.status_code, status, response.content[:1000])
        return json.loads(response.content)

    def test_oversized_legacy_id_returns_not_found_without_database_error(self):
        for resource in ('products', 'categories', 'price-change-flows', 'price-change-products'):
            with self.subTest(resource=resource):
                suffix = 'media/' if resource == 'categories' else ''
                self.body(self.request(f'{resource}/{"9" * 100}/{suffix}'), 404)
        self.body(self.request(f'products/{"9" * 5000}/'), 404)
        self.body(self.request(f'products/{"0" * 5000}{self.products["services"].pk}/'), 404)

    def test_malformed_nonfinite_and_deep_json_are_rejected_before_routing(self):
        for raw in ('{', '[]', '{"amount": NaN}', '{"amount": Infinity}', '{"nested":'+('['*1100)+(']'*1100)+'}'):
            request = self.factory.post('/api/product-archive/products/', data=raw, content_type='application/json')
            self.body(DomainCompatibilityMiddleware(views.products)(request), 400)
        self.assertEqual(Product.objects.count(), 2)

    def test_category_key_alias_enforces_the_same_domain_permission_as_id(self):
        with storage_scope('services'):
            root = Category.objects.get(parent__isnull=True)
            second = Category.objects.create(key='AUDIT-SECOND', name='二级', parent=root, level=2)
            third = Category.objects.create(key='AUDIT-THIRD', name='三级', parent=second, level=3)
        self.body(self.request(f'categories/{third.pk}/media/', user='DENIED'), 403)
        self.body(self.request('categories/by-key/AUDIT-THIRD/media/', user='DENIED'), 403)
        response = self.request('categories/by-key/AUDIT-THIRD/media/')
        self.body(response)
        self.assertEqual(response.get('X-Product-Domain'), 'services')

    def test_legacy_review_routes_to_product_domain(self):
        product = self.products['self-equipment']
        saved = self.body(self.request(f'products/{product.pk}/price-modification/', 'PATCH', {
            'revision': '', 'productRevision': views.item_revision(product), 'priceInfo': {'bomPrice': 120},
        }))['modification']
        response = self.request(f'price-workflow/review/{product.pk}/', 'POST', {
            'stage': 'modification', 'action': 'include', 'revision': saved['revision'],
            'productRevision': views.item_revision(product),
        })
        self.body(response)
        self.assertEqual(response['X-Product-Domain'], 'self-equipment')

    def test_legacy_settings_with_explicit_domain_read_local_configuration(self):
        with storage_scope('services'):
            WorkflowSettings.objects.update_or_create(pk=1, defaults={'owners': {'approval': [{'id': 'LOCAL', 'name': 'LOCAL'}]}})
        response = self.request('price-workflow/settings/?productDomain=服务产品')
        self.body(response)
        self.assertEqual(response.get('X-Product-Domain'), 'services')

    def test_legacy_batch_infers_one_domain_and_rejects_mixed_domains(self):
        from .price_workflow_scopes import person_scopes
        self.org.stop()
        self.org = patch.object(views, 'get_auth_organization_snapshot', return_value=([], [{'userId': 'OWNER', 'name': 'OWNER'}], 1))
        self.org.start()
        self.addCleanup(self.org.stop)
        with storage_scope('self-equipment'):
            Group.objects.create(name='发起人', scopes={'employees': [{'id': 'OWNER'}]},
                field_permissions={key: 'edit' for key in views.product_field_keys()})
            ChangeSettings.objects.create(pk=1, scopes={'initiation': person_scopes([{'id': 'OWNER'}])})
        first, second = self.products.values()
        entry = lambda product: {'productId': product.pk, 'productRevision': views.item_revision(product), 'priceInfo': {'bomPrice': 150}}
        before = Flow.objects.count()
        self.body(self.request('price-change-flows/', 'POST', {'products': [entry(first), entry(second)]}, user='OWNER'), 409)
        self.assertEqual(Flow.objects.count(), before)
        response = self.request('price-change-flows/', 'POST', {'products': [entry(first)]}, user='OWNER')
        self.body(response, 201)
        self.assertEqual(response.get('X-Product-Domain'), 'self-equipment')
        # Public-module admin plus read-only product visibility must not turn
        # a nonparticipant into a price-flow administrator via the old list.
        Group.objects.create(name='系统管理员', scopes={'employees': [{'id': 'SHARED-ADMIN'}]})
        with storage_scope('self-equipment'):
            Group.objects.create(name='只读产品', scopes={'employees': [{'id': 'SHARED-ADMIN'}]}, field_permissions={'name': 'readonly'})
        for path in ('price-change-flows/', 'price-change-products/?stage=initiation'):
            self.assertEqual(self.body(self.request(path, user='SHARED-ADMIN'))['items'], [])
        with storage_scope('self-equipment'):
            Group.objects.create(name='系统管理员', scopes={'employees': [{'id': 'LOCAL-ADMIN'}]})
        for path in ('price-change-flows/', 'price-change-products/?stage=initiation'):
            self.assertEqual(len(self.body(self.request(path, user='LOCAL-ADMIN'))['items']), 1)

    def test_workflow_cache_is_restored_across_permission_scopes(self):
        with storage_scope('self-equipment'):
            first = WorkflowSettings.objects.create(pk=1, owners={'approval': ['A']})
        with storage_scope('services'):
            WorkflowSettings.objects.create(pk=1, owners={'approval': ['B']})
        request = self.factory.get('/')
        with permission_scope(request, 'self-equipment'):
            self.assertEqual(price_workflow.workflow_settings(request).owners, first.owners)
            with permission_scope(request, 'services'):
                self.assertEqual(price_workflow.workflow_settings(request).owners, {'approval': ['B']})
            self.assertEqual(price_workflow.workflow_settings(request).owners, first.owners)
        self.assertFalse(hasattr(request, '_price_workflow_settings'))

    def test_legacy_listing_uses_current_local_field_permissions(self):
        Group.objects.create(name='旧权限', scopes={'employees': [{'id': 'READER'}]}, field_permissions={'name': 'edit', 'model': 'edit'})
        with storage_scope('self-equipment'):
            Group.objects.create(name='本域只读', scopes={'employees': [{'id': 'READER'}]}, field_permissions={'name': 'readonly'})
        response = self.body(self.request('products/', user='READER'))
        self.assertEqual([row['id'] for row in response['items']], [self.products['self-equipment'].pk])
        self.assertNotIn('model', response['items'][0])
        self.body(self.request(f'products/{self.products["services"].pk}/', user='READER'), 403)

    def test_shared_admin_does_not_bypass_revoked_product_history_and_file_access(self):
        Group.objects.create(name='系统管理员', scopes={'employees': [{'id': 'SHARED-ADMIN'}]})
        product = self.products['services']
        Product.objects.filter(pk=product.pk).update(payload={'imageData': '/files/product_archive/product_images/audit-secret.png'})
        History.objects.create(code='AUDIT-HISTORY', target_type='product', target_id=str(product.pk), action='编辑', payload={'summary': '不得泄露的价格'})
        result = self.body(self.request('history/?targetType=product', user='SHARED-ADMIN'))
        self.assertEqual(result['items'], [])
        request = set_business_identity(self.factory.get('/'), 'SHARED-ADMIN')
        self.assertFalse(views.product_archive_file_reference_access_allowed(request, 'product_images/audit-secret.png'))
        with storage_scope('services'):
            Group.objects.create(name='可见产品', scopes={'employees': [{'id': 'SHARED-ADMIN'}]}, field_permissions={'name': 'readonly'})
        result = self.body(self.request('history/?targetType=product', user='SHARED-ADMIN'))
        self.assertEqual(len(result['items']), 1)
        self.assertEqual(result['items'][0]['summary'], '编辑')
        History.objects.create(code='AUDIT-SHARED-HISTORY', target_type='configuration', target_id='shared', action='编辑公共配置', payload={'summary': '公共配置详情'})
        shared = self.body(self.request('history/?targetType=configuration', user='SHARED-ADMIN'))
        self.assertEqual(shared['items'][0]['summary'], '公共配置详情')

    def test_parameter_promotion_and_bindings_stay_within_domain(self):
        product = self.products['self-equipment']
        with storage_scope('self-equipment'):
            copy = Copy.objects.create(code='AUDIT-UNIQUE', product=product, bid='B', tender='T', payload={'scope': 'unique'})
            same_domain = Product.objects.create(name='设备二', product_domain='自制设备')
        promoted = self.body(self.request('domains/self-equipment/product-parameters/AUDIT-UNIQUE/promote/', 'POST', {'revision': views.item_revision(copy)}))
        source = promoted['sharedParameter']['id']
        response = self.request(f'parameters/{source}/')
        self.assertEqual(response['X-Product-Domain'], 'self-equipment')
        self.assertEqual(self.body(response)['item']['bid'], 'B')
        self.body(self.request(f'domains/services/parameters/{source}/'), 404)
        external = self.products['services']
        self.body(self.request('domains/services/product-parameter-bindings/', 'POST', {
            'productId': external.pk, 'productRevision': views.item_revision(external),
            'parameters': [{'id': 'AUDIT-FOREIGN-COPY', 'sourceParameterId': source, 'bid': 'B', 'tender': 'T'}],
        }), 400)
        bound = self.body(self.request('product-parameter-bindings/', 'POST', {
            'productId': same_domain.pk, 'productRevision': views.item_revision(same_domain),
            'parameters': [{'id': 'AUDIT-SHARED-COPY', 'sourceParameterId': source, 'bid': 'B', 'tender': 'T'}],
        }), 201)
        self.assertEqual(Copy.objects.filter(source_parameter_id=source).count(), 2)
        self.assertEqual(Parameter.objects.filter(code=source).count(), 1)
        self.assertEqual(bound['items'][0]['productId'], same_domain.pk)

    def test_template_create_edit_and_permissions_are_local(self):
        payload = {'id': 'AUDIT-TEMPLATE', 'bid': '自制投标参数', 'tender': '自制招标参数'}
        self.body(self.request('parameters/', 'POST', payload), 409)
        created = self.body(self.request('domains/self-equipment/parameters/', 'POST', payload), 201)['item']
        updated = self.body(self.request('parameters/AUDIT-TEMPLATE/', 'PATCH', {
            'revision': created['revision'], 'bid': '更新后的投标参数',
        }))['item']
        self.assertEqual(updated['bid'], '更新后的投标参数')
        other = {'id': 'SERVICE-TEMPLATE', 'bid': '服务投标参数', 'tender': '服务招标参数'}
        self.body(self.request('parameters/', 'POST', {**other, 'productDomain': '服务产品'}), 201)
        Group.objects.create(name='参数只读', scopes={'employees': [{'id': 'READER'}]}, field_permissions={'parameterInfo': 'readonly'})
        with storage_scope('self-equipment'):
            Group.objects.create(name='域内成员', scopes={'employees': [{'id': 'READER'}]}, field_permissions={'name': 'readonly'})
        self.body(self.request('parameters/SERVICE-TEMPLATE/', user='READER'), 403)
        for path in ('parameters/', 'domains/self-equipment/parameters/'):
            result = self.body(self.request(path, user='READER'))
            self.assertEqual([item['id'] for item in result['items']], [created['id']])
        self.body(self.request('parameters/AUDIT-TEMPLATE/', 'PATCH', {'revision': updated['revision'], 'bid': '无权修改'}, user='READER'), 403)

    def test_legacy_template_binding_infers_one_domain_and_requires_scope_when_unbound(self):
        product = self.products['self-equipment']
        other = self.products['services']
        revisions = {str(item.pk): views.item_revision(item) for item in self.products.values()}
        payload = {
            'parameter': {'id': 'AUDIT-LEGACY-TEMPLATE', 'bid': 'B', 'tender': 'T'},
            'productRevisions': revisions,
        }
        self.body(self.request('parameter-bindings/', 'POST', {**payload, 'productIds': []}), 409)
        self.body(self.request('parameter-bindings/', 'POST', {**payload, 'productIds': [product.pk, other.pk]}), 403)
        self.assertFalse(Parameter.objects.filter(code='AUDIT-LEGACY-TEMPLATE').exists())
        response = self.request('parameter-bindings/', 'POST', {**payload, 'productIds': [product.pk]})
        self.assertEqual(response['X-Product-Domain'], 'self-equipment')
        self.assertEqual(self.body(response, 201)['item']['id'], 'AUDIT-LEGACY-TEMPLATE')
        unbound = {'id': 'AUDIT-UNBOUND-TEMPLATE', 'bid': 'B', 'tender': 'T'}
        response = self.request('parameter-bindings/', 'POST', {
            'parameter': unbound, 'productDomain': '服务产品', 'productIds': [], 'productRevisions': {},
        })
        self.assertEqual(response['X-Product-Domain'], 'services')
        self.assertEqual(self.body(response, 201)['item']['productIds'], [])

    def test_template_and_product_parameter_codes_cannot_overlap_across_domains(self):
        product = self.products['self-equipment']
        with storage_scope('self-equipment'):
            Parameter.objects.create(code='AUDIT-TEMPLATE', bid='原模板')
            Copy.objects.create(code='AUDIT-COPY', product=product, bid='原产品参数')
        self.body(self.request('domains/services/parameters/', 'POST', {
            'id': 'AUDIT-COPY', 'bid': 'B', 'tender': 'T',
        }), 409)
        external = self.products['services']
        self.body(self.request('domains/services/product-parameter-bindings/', 'POST', {
            'productId': external.pk, 'productRevision': views.item_revision(external),
            'parameters': [{'id': 'AUDIT-TEMPLATE', 'bid': 'B', 'tender': 'T'}],
        }), 409)
        generated_code = f'AUDIT-TEMPLATE__{product.pk}'
        with storage_scope('services'):
            Copy.objects.create(code=generated_code, product=external)
        with storage_scope('self-equipment'):
            self.assertEqual(views.product_parameter_copy_code('AUDIT-TEMPLATE', product.pk), f'{generated_code}-1')
        self.assertEqual(Parameter.objects.get(code='AUDIT-TEMPLATE').bid, '原模板')
        self.assertEqual(Copy.objects.get(code='AUDIT-COPY').bid, '原产品参数')

    def test_move_before_category_delete_and_recycle_restore_preserve_domain_and_parameters(self):
        prefix = 'domains/self-equipment/'
        tree = self.body(self.request(prefix+'categories/'))
        tree['items'][0]['children'].insert(0, {'id': 'AUDIT-BRANCH', 'name': '待删除分类', 'children': [
            {'id': 'AUDIT-LEAF', 'name': '二级分类', 'children': []},
        ]})
        tree['items'][0]['children'].append({'id': 'AUDIT-TARGET', 'name': '手动移入分类', 'children': []})
        self.body(self.request(prefix+'categories/', 'PUT', tree))
        created = []
        for label in ('在用', '回收'):
            created.append(self.body(self.request(prefix+'products/', 'POST', {
                'name': label, 'productDomain': '自制设备', 'levelTwo': '待删除分类', 'category': '二级分类',
            }), 201)['item'])
        active, recycled = created
        self.body(self.request(prefix+'product-parameter-bindings/', 'POST', {
            'productId': recycled['id'], 'productRevision': recycled['revision'],
            'parameters': [{'id': 'AUDIT-RESTORE-PARAM', 'bid': '保留参数', 'tender': '保留参数'}],
        }), 201)
        detail_path = prefix+f'products/{recycled["id"]}/'
        recycled = self.body(self.request(detail_path))['item']
        self.body(self.request(detail_path, 'DELETE', {'revision': recycled['revision']}))
        preview = self.body(self.request(prefix+'categories/deletion-preview/?categoryId=AUDIT-BRANCH'))
        self.assertEqual(preview['productCount'], 2)
        tree = self.body(self.request(prefix+'categories/'))
        tree['items'][0]['children'] = [row for row in tree['items'][0]['children'] if row['id'] != 'AUDIT-BRANCH']
        self.body(self.request(prefix+'categories/', 'PUT', tree), 409)
        target = {'productDomain': '自制设备', 'levelTwo': '手动移入分类', 'category': ''}
        self.body(self.request(prefix+f'products/{active["id"]}/', 'PATCH', {**target, 'revision': active['revision']}))
        recycled = self.body(self.request(detail_path))['item']
        self.body(self.request(detail_path, 'POST', {
            'revision': recycled['revision'], 'restore': True, 'categoryPath': target,
        }))
        self.body(self.request(prefix+'categories/', 'PUT', tree))
        self.assertEqual(Copy.objects.get(code='AUDIT-RESTORE-PARAM').product_id, recycled['id'])
        for pk in (active['id'], recycled['id']):
            product = Product.objects.get(pk=pk)
            self.assertEqual(product.product_domain, '自制设备')
            self.assertEqual(product.category_node.name, '手动移入分类')
            self.assertIsNone(product.deleted_at)
        self.assertEqual(Product.objects.filter(product_domain='服务产品').count(), 1)
