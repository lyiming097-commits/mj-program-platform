"""Run against PostgreSQL: schema routing, actual APIs and authorization boundaries."""
import json
from copy import deepcopy
from unittest import skipUnless
from unittest.mock import patch
from django.db import connection, transaction, DatabaseError, IntegrityError
from django.test import TestCase
from django.urls import resolve
from . import views, bom_split
from .domains import DOMAIN_MODULES
from .domains.api import dispatch, module_list
from .domains.context import storage_scope, permission_scope, current_domain
from .domains.middleware import DomainCompatibilityMiddleware
from .models import (
    ProductArchiveProduct as Product, ProductArchiveCategory as Category,
    ProductArchiveFieldPermissionGroup as Group, ProductArchiveFieldDefinition as Field,
    ProductArchivePriceFactorDefault as Factors, ProductArchiveProductListPreference as Preference,
    ProductArchiveProductParameter as ParameterCopy, ProductArchiveParameter as Parameter,
    ProductArchiveCertificate as Certificate, ProductArchiveCertificateProduct as CertificateLink,
    ProductArchiveConfigurationRevision as Revision, ProductArchivePriceChangeFlow as Flow,
    ProductArchivePriceChangeSettings as PriceSettings, ProductArchiveHistory as History,
    ProductArchiveCommodity as Commodity, ProductArchiveCommodityProduct as CommodityBinding,
)
from .test_support import AdminRequestFactory, set_business_identity
from .price_workflow_scopes import person_scopes


@skipUnless(connection.vendor == 'postgresql', 'Physical domain separation requires PostgreSQL')
class IndependentDomainTests(TestCase):
    def setUp(self):
        self.factory = AdminRequestFactory()
        self.people = [{'userId': key, 'name': key, 'departmentIds': ['D']} for key in ('A', 'B', 'OWNER', 'FIRST', 'SECOND')]
        snapshot = ([{'deptId': 'D', 'id': 'D', 'name': '测试部门'}], self.people, 7)
        self.org = patch.object(views, 'get_auth_organization_snapshot', return_value=snapshot)
        self.org.start(); self.addCleanup(self.org.stop)
        self.products = {}
        for slug, name, _ in DOMAIN_MODULES:
            with storage_scope(slug):
                self.products[slug] = Product.objects.create(name=name+'测试', product_domain=name, kingdee_code='TEST-'+slug,
                    payload={'priceInfo': {'bomPrice': 100, 'a1Approved': 250}, 'imageData': '/product-archive-files/test/shared.png'})

    def request(self, resource, data=None, method='GET', user=None, slug='self-equipment', status=200):
        path = f'/api/product-archive/domains/{slug}/{resource}'
        request = self.factory.generic(method, path, data=json.dumps(data or {}), content_type='application/json')
        if user: set_business_identity(request, user)
        response = dispatch(request, slug, resource)
        self.assertEqual(response.status_code, status, response.content[:2000])
        return json.loads(response.content)

    def test_all_domains_are_fixed_and_tables_are_physical(self):
        result = json.loads(module_list(self.factory.get('/')).content)
        self.assertEqual([item['id'] for item in result['items']], [r[0] for r in DOMAIN_MODULES])
        for slug, name, schema in DOMAIN_MODULES:
            with storage_scope(slug), connection.cursor() as cursor:
                cursor.execute('SELECT tableoid::regclass::text FROM product_archive_product')
                self.assertTrue(cursor.fetchone()[0].endswith('product_archive_product'))
                self.assertEqual(Product.objects.count(), 1)
                self.assertEqual(list(Category.objects.filter(parent__isnull=True).values_list('name', flat=True)), [name])
                self.assertFalse(Category.objects.filter(parent__isnull=True, name='默认分类').exists())
            result = self.request('bootstrap/', slug=slug)
            self.assertEqual({item['productDomain'] for item in result['products']}, {name})
        self.assertEqual(Product.objects.count(), 8)

    def test_public_compatibility_crud_ids_unique_and_local_isolation(self):
        created = Product.objects.create(name='旧调用新增', product_domain='自制设备', kingdee_code='COMPAT')
        Product.objects.filter(pk=created.pk).update(name='兼容更新')
        with transaction.atomic():
            self.assertEqual(Product.objects.select_for_update().get(pk=created.pk).name, '兼容更新')
        with storage_scope('self-equipment'):
            self.assertEqual(Product.objects.get(pk=created.pk).name, '兼容更新')
            local = Product.objects.create(name='域内新增', product_domain='自制设备')
        self.assertTrue(Product.objects.filter(pk=local.pk).exists())
        with storage_scope('partner-equipment'):
            self.assertFalse(Product.objects.filter(pk=created.pk).exists())
            with self.assertRaises(IntegrityError), transaction.atomic():
                Product.objects.create(name='重复编号', product_domain='合作设备', kingdee_code='COMPAT')
            with self.assertRaises(IntegrityError), transaction.atomic():
                Product.objects.create(name='错域', product_domain='自制设备')
        Product.objects.filter(pk=created.pk).delete()
        self.assertFalse(Product.objects.filter(pk=created.pk).exists())
        self.assertTrue(Product.objects.filter(pk=local.pk).exists())

    def test_scoped_api_create_edit_recycle_restore_and_cross_domain_rejection(self):
        result = self.request('products/', {'name': '新增服务', 'productDomain': '服务产品', 'model': 'TEST'}, 'POST', slug='services', status=201)
        item = result['item']; path = f'products/{item["id"]}/'
        self.request(path, slug='self-equipment', status=404)
        self.request(path, {'productDomain': '自制设备', 'revision': item['revision']}, 'PATCH', slug='services', status=403)
        updated = self.request(path, {**item, 'name': '修改后服务'}, 'PATCH', slug='services')['item']
        self.request(path, {'revision': item['revision'], 'name': '过期覆盖'}, 'PATCH', slug='services', status=409)
        self.request(path, {'revision': updated['revision']}, 'DELETE', slug='services')
        deleted = self.request(path, slug='services')['item']
        self.request(path, {'revision': deleted['revision'], 'restore': True}, 'POST', slug='services')
        self.assertIsNone(Product.objects.get(pk=item['id']).deleted_at)

    def test_commodity_storage_keeps_legacy_urls_and_rejects_cross_domain_bindings(self):
        self_product = self.products['self-equipment']
        partner = self.products['partner-equipment']
        with storage_scope('self-equipment'):
            alternate = Product.objects.create(name='另一款自制设备', product_domain='自制设备')

        def legacy(request):
            def resolved(request):
                match = resolve(request.path)
                return match.func(request, *match.args, **match.kwargs)
            return DomainCompatibilityMiddleware(resolved)(request)

        root = '/api/product-archive/commodities/'
        mixed = {'name': '混合产品', 'shortName': '混合', 'productIds': [self_product.pk, partner.pk]}
        response = legacy(self.factory.post(root, mixed, content_type='application/json'))
        self.assertEqual(response.status_code, 400, response.content)

        payload = {
            'name': '独立商品', 'shortName': '独立', 'productIds': [self_product.pk, alternate.pk],
            'fields': [{'key': 'size', 'name': '屏幕', 'options': [{'key': 'large', 'label': '大屏'}]}],
            'productValues': {str(product.pk): {'size': 'large'} for product in (self_product, alternate)},
        }
        response = legacy(self.factory.post(root, payload, content_type='application/json'))
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response['X-Product-Domain'], 'self-equipment')
        item = json.loads(response.content)['item']
        commodity_id = item['id']
        path = f'commodities/{commodity_id}/'
        self.request(path, slug='partner-equipment', status=404)
        self.assertEqual([row['id'] for row in self.request('commodities/')['items']], [commodity_id])
        self.assertEqual(json.loads(legacy(self.factory.get(root)).content)['items'][0]['id'], commodity_id)
        response = legacy(self.factory.get(root + f'{commodity_id}/'))
        self.assertEqual(response['X-Product-Domain'], 'self-equipment')
        self.assertEqual(json.loads(response.content)['item']['id'], commodity_id)

        updated = self.request(path, {'name': '更新名称', 'revision': item['revision']}, 'PATCH')['item']
        self.assertEqual(updated['name'], '更新名称')
        self.assertEqual(updated['products'][0]['commodityValues'], {'size': 'large'})
        remaining = self.request(path, {'productIds': [alternate.pk], 'revision': updated['revision']}, 'PATCH')['item']
        self.assertEqual(remaining['representativeProductId'], alternate.pk)
        self.assertEqual(remaining['products'][0]['commodityValues'], {'size': 'large'})

        with storage_scope('self-equipment'), connection.cursor() as cursor:
            cursor.execute('SELECT tableoid = %s::regclass FROM product_archive_commodity WHERE id = %s',
                           ['pa_self_equipment.product_archive_commodity', commodity_id])
            self.assertEqual(cursor.fetchone(), (True,))
            with self.assertRaises(IntegrityError), transaction.atomic():
                CommodityBinding.objects.create(commodity_id=commodity_id, product=partner)
                cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')

        old_client = Commodity.objects.create(name='旧公共入口', short_name='旧入口', representative_product=partner)
        Commodity.objects.filter(pk=old_client.pk).update(name='旧公共入口更新')
        with storage_scope('partner-equipment'):
            self.assertEqual(Commodity.objects.get(pk=old_client.pk).name, '旧公共入口更新')
        Commodity.objects.filter(pk=old_client.pk).delete()
        with storage_scope('partner-equipment'):
            self.assertFalse(Commodity.objects.filter(pk=old_client.pk).exists())

    def test_shared_admin_cannot_read_legacy_commodities_in_an_inaccessible_domain(self):
        Group.objects.create(name='系统管理员', scopes={'employees': [{'id': 'A'}]})
        with storage_scope('self-equipment'):
            commodity = Commodity.objects.create(name='自制商品', short_name='自制')
            CommodityBinding.objects.create(commodity=commodity, product=self.products['self-equipment'])
        with storage_scope('partner-equipment'):
            hidden = Commodity.objects.create(name='合作商品', short_name='合作')
            CommodityBinding.objects.create(commodity=hidden, product=self.products['partner-equipment'], is_active=False)

        self.request('commodities/', user='A', status=403)
        from .commodity_views import commodities
        request = set_business_identity(self.factory.get('/api/product-archive/commodities/'), 'A')
        response = DomainCompatibilityMiddleware(commodities)(request)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(json.loads(response.content)['items'], [])

        with storage_scope('self-equipment'):
            Group.objects.create(name='查看自制产品', scopes={'employees': [{'id': 'A'}]}, field_permissions={'name': 'readonly'})
        request = set_business_identity(self.factory.get('/api/product-archive/commodities/'), 'A')
        response = DomainCompatibilityMiddleware(commodities)(request)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual([item['id'] for item in json.loads(response.content)['items']], [commodity.pk])
        request = set_business_identity(self.factory.get(f'/api/product-archive/commodities/{hidden.pk}/'), 'A')
        response = DomainCompatibilityMiddleware(commodities)(request)
        self.assertEqual(response.status_code, 403, response.content)

    def test_scope_restores_after_database_error_and_nested_scope(self):
        with connection.cursor() as cursor:
            cursor.execute('SHOW search_path'); original = cursor.fetchone()[0]
        with storage_scope('self-equipment'):
            with self.assertRaises(DatabaseError):
                with storage_scope('partner-equipment'), connection.cursor() as cursor:
                    cursor.execute('SELECT 1/0')
            self.assertEqual(current_domain(), 'self-equipment')
            self.assertEqual(Product.objects.count(), 1)
        self.assertIsNone(current_domain())
        with connection.cursor() as cursor:
            cursor.execute('SHOW search_path'); self.assertEqual(cursor.fetchone()[0], original)

    def test_parallel_connections_keep_their_own_domain(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connections
        barrier = Barrier(len(DOMAIN_MODULES))
        def read(module):
            slug, name, _ = module
            try:
                with storage_scope(slug):
                    barrier.wait(timeout=10)
                    found = list(Category.objects.filter(parent__isnull=True).values_list('name', flat=True))
                    self.assertEqual(current_domain(), slug)
                self.assertIsNone(current_domain())
                return found, name
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=len(DOMAIN_MODULES)) as pool:
            for found, expected in pool.map(read, DOMAIN_MODULES):
                self.assertEqual(found, [expected])

    def test_one_domain_can_evolve_without_breaking_public_compatibility(self):
        from .domains.schema import RunDomainSQL
        operation = RunDomainSQL('ALTER TABLE {schema}.product_archive_product ADD COLUMN extra_domain_value text DEFAULT \'local\'',
            'ALTER TABLE {schema}.product_archive_product DROP COLUMN extra_domain_value', domains=['self-equipment'])
        with connection.cursor() as cursor:
            cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
        with connection.schema_editor() as editor:
            operation.database_forwards('product_archive', editor, None, None)
        created = Product.objects.create(name='旧接口仍可新增', product_domain='自制设备')
        Product.objects.filter(pk=created.pk).update(name='旧接口仍可修改')
        with storage_scope('self-equipment'), connection.cursor() as cursor:
            cursor.execute('SELECT extra_domain_value FROM product_archive_product WHERE id=%s', [created.pk])
            self.assertEqual(cursor.fetchone()[0], 'local')
        self.assertEqual(Product.objects.get(pk=created.pk).name, '旧接口仍可修改')
        with connection.schema_editor() as editor:
            operation.database_backwards('product_archive', editor, None, None)

    def test_configuration_fields_categories_preferences_and_revisions_are_independent(self):
        before = self.request('categories/', slug='partner-equipment')
        data = self.request('categories/')
        data['items'][0]['children'].append({'id': 'LOCAL-CHILD', 'name': '专用分类', 'children': []})
        self.request('categories/', data, 'PUT')
        self.assertEqual(before, self.request('categories/', slug='partner-equipment'))
        self.request('categories/', data, 'PUT', status=409)
        for mutate in ('rename', 'delete', 'add'):
            invalid = deepcopy(self.request('categories/'))
            if mutate == 'rename': invalid['items'][0]['name'] = '改名'
            if mutate == 'delete': invalid['items'] = []
            if mutate == 'add': invalid['items'].append({'id': 'X', 'name': '新产品域'})
            self.request('categories/', invalid, 'PUT', status=400)
        with storage_scope('self-equipment'):
            Field.objects.create(key='custom_domain', label='设备专用')
            Factors.objects.update_or_create(key='default', defaults={'a0_factor': '.55'})
            Preference.objects.create(user_id='A', hidden_fields=['model'])
            with self.assertRaises(DatabaseError), transaction.atomic():
                Category.objects.filter(parent__isnull=True).update(name='改名')
        with storage_scope('partner-equipment'):
            self.assertFalse(Field.objects.filter(key='custom_domain').exists())
            self.assertFalse(Preference.objects.filter(user_id='A').exists())
            self.assertFalse(Factors.objects.filter(a0_factor='.55').exists())

    def test_permission_save_is_local_with_version_conflict_and_proxy_boundary(self):
        with storage_scope('self-equipment'):
            Group.objects.create(name='系统管理员', scopes={})
        before = self.request('product-field-permissions/', slug='partner-equipment')
        config = self.request('product-field-permissions/')
        config['groups'].append({'name': '设备成员', 'scopes': {'employees': [{'id': 'A'}]}, 'fieldPermissions': {'name': 'readonly'}, 'domainFieldPermissions': {'自制设备': {'name': 'readonly'}}})
        config['orgRevision'] = 7
        self.request('product-field-permissions/', config, 'PUT')
        self.request('product-field-permissions/', config, 'PUT', status=409)
        self.assertEqual(before, self.request('product-field-permissions/', slug='partner-equipment'))
        self.request('products/', user='A')
        self.request('products/', user='A', slug='partner-equipment', status=403)
        req = set_business_identity(self.factory.get('/'), 'B')
        req.auth_actor_user_id = 'A'; req.auth_is_proxy = True
        self.assertEqual(dispatch(req, 'self-equipment', 'products/').status_code, 403)
        with permission_scope(req, 'self-equipment'):
            self.assertFalse(views.request_is_product_archive_admin(req))
        req.auth_can_use_system_admin = True
        self.assertEqual(dispatch(req, 'partner-equipment', 'products/').status_code, 200)

    def test_parameter_templates_certificates_and_bom_are_local_to_each_domain(self):
        Revision.objects.update_or_create(key=bom_split.OWNER_KEY, defaults={'revision': 3})
        certificates = {}
        for slug, product in self.products.items():
            with storage_scope(slug):
                self.assertEqual(bom_split.owner_state(), 3)
                self.assertFalse(Parameter.objects.exists())
                shared = Parameter.objects.create(code='TEMPLATE-'+slug, bid='本域参数')
                ParameterCopy.objects.create(code='COPY-'+slug, product=product, source_parameter=shared)
                cert = Certificate.objects.create(
                    code='CERT-'+slug, name='本域证书',
                    owner_product_id=product.pk, product_ids=[product.pk],
                )
                CertificateLink.objects.create(certificate=cert, product=product, is_owner=True)
                certificates[slug] = cert
        self.assertEqual(ParameterCopy.objects.filter(source_parameter__isnull=False).count(), 8)
        self.assertEqual(Parameter.objects.count(), 8)
        self.assertEqual(sum(CertificateLink.objects.filter(certificate=cert).count() for cert in certificates.values()), 8)
        for slug, cert in certificates.items():
            with storage_scope(slug):
                self.assertEqual(Certificate.objects.filter(code=cert.code).count(), 1)
                self.assertEqual(CertificateLink.objects.filter(certificate=cert).count(), 1)
        with storage_scope('self-equipment'):
            with self.assertRaises(IntegrityError), transaction.atomic():
                ParameterCopy.objects.create(code='COPY-partner-equipment', product=self.products['self-equipment'])

    def test_legacy_certificate_code_with_multiple_domain_copies_is_rejected(self):
        """公共旧证书 URL 不能在重复编号时随机选中一个产品域副本。"""
        rows = {}
        for slug, name in (('self-equipment', '自制设备'), ('self-furniture', '自制家具')):
            with storage_scope(slug):
                rows[slug] = Certificate.objects.create(code='DUPLICATE-CERT', name=name)

        def resolved(request):
            match = resolve(request.path)
            return match.func(request, *match.args, **match.kwargs)

        request = self.factory.get('/api/product-archive/certificates/DUPLICATE-CERT/')
        response = DomainCompatibilityMiddleware(resolved)(request)
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(json.loads(response.content).get('code'), 'PRODUCT_DOMAIN_REQUIRED')

        # A scoped endpoint remains deterministic and sees only its own copy.
        scoped = self.request('certificates/DUPLICATE-CERT/', slug='self-equipment')
        self.assertEqual(scoped['item']['name'], '自制设备')

    def test_legacy_parameter_rename_and_material_history_keep_their_owners(self):
        historical = Parameter.objects.create(code='UNASSIGNED', bid='投标参数', tender='招标参数')
        with storage_scope('self-equipment'):
            template = Parameter.objects.create(code='LOCAL-TEMPLATE', bid='自制设备参数')
            commodity = Commodity.objects.create(name='自制设备商品', short_name='自制')
        for target_type, target_id, code in (
            ('parameter', template.code, 'HIST-LOCAL-PARAMETER'),
            ('commodity', str(commodity.pk), 'HIST-LOCAL-COMMODITY'),
        ):
            History.objects.create(code=code, target_type=target_type, target_id=target_id, action='旧接口历史')

        def resolved(request):
            match = resolve(request.path)
            return match.func(request, *match.args, **match.kwargs)

        request = self.factory.patch('/api/product-archive/parameters/UNASSIGNED/', {
            'id': 'UNASSIGNED-NEW', 'revision': views.item_revision(historical),
        }, content_type='application/json')
        response = DomainCompatibilityMiddleware(resolved)(request)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(Parameter.objects.filter(code=historical.code).exists())
        self.assertTrue(Parameter.objects.filter(code='UNASSIGNED-NEW').exists())
        with storage_scope('self-equipment'):
            self.assertFalse(Parameter.objects.filter(code='UNASSIGNED-NEW').exists())
            self.assertEqual(set(History.objects.values_list('code', flat=True)), {
                'HIST-LOCAL-PARAMETER', 'HIST-LOCAL-COMMODITY',
            })
        with storage_scope('partner-equipment'):
            self.assertFalse(History.objects.exists())

    def test_domain_parameter_rename_preserves_references_from_historical_shared_copies(self):
        with storage_scope('self-equipment'):
            template = Parameter.objects.create(code='OLD-TEMPLATE', bid='投标参数', tender='招标参数')
        historical = ParameterCopy.objects.create(
            code='HISTORICAL-COPY', source_parameter=template, bid='保留内容',
            payload={'sourceParameterId': template.code, 'historical': True},
        )
        historical_payload_only = ParameterCopy.objects.create(
            code='HISTORICAL-PAYLOAD-ONLY', payload={'sourceParameterId': template.code},
        )

        self.request(f'parameters/{template.code}/', {
            'id': 'NEW-TEMPLATE', 'revision': views.item_revision(template),
        }, 'PATCH')
        connection.check_constraints()
        historical.refresh_from_db()
        historical_payload_only.refresh_from_db()
        self.assertEqual(historical.source_parameter_id, 'NEW-TEMPLATE')
        self.assertEqual(historical.payload, {'sourceParameterId': 'NEW-TEMPLATE', 'historical': True})
        self.assertEqual(historical.bid, '保留内容')
        self.assertIsNone(historical_payload_only.source_parameter_id)
        self.assertEqual(historical_payload_only.payload['sourceParameterId'], 'NEW-TEMPLATE')
        self.assertFalse(Parameter.objects.filter(code=template.code).exists())
        with storage_scope('self-equipment'):
            self.assertFalse(ParameterCopy.objects.filter(pk=historical.pk).exists())

        renamed = Parameter.objects.get(code='NEW-TEMPLATE')
        with patch.object(views, 'record_archive_mutation', side_effect=IntegrityError('模拟历史写入失败')):
            self.request(f'parameters/{renamed.code}/', {
                'id': 'ROLLED-BACK', 'revision': views.item_revision(renamed),
            }, 'PATCH', status=409)
        connection.check_constraints()
        historical.refresh_from_db()
        historical_payload_only.refresh_from_db()
        self.assertEqual(historical.source_parameter_id, renamed.code)
        self.assertEqual(historical_payload_only.payload['sourceParameterId'], renamed.code)
        self.assertTrue(Parameter.objects.filter(code=renamed.code).exists())
        self.assertFalse(Parameter.objects.filter(code='ROLLED-BACK').exists())

        self.request('parameter-bindings/', {
            'originalId': renamed.code,
            'parameter': {'id': 'BATCH-RENAMED', 'revision': views.item_revision(renamed),
                          'bid': renamed.bid, 'tender': renamed.tender},
            'productIds': [], 'productRevisions': {},
        }, 'POST')
        connection.check_constraints()
        historical.refresh_from_db()
        historical_payload_only.refresh_from_db()
        self.assertEqual(historical.source_parameter_id, 'BATCH-RENAMED')
        self.assertEqual(historical_payload_only.payload['sourceParameterId'], 'BATCH-RENAMED')
        self.assertFalse(Parameter.objects.filter(code=renamed.code).exists())

    def test_domain_bootstrap_preserves_external_bom_ownership(self):
        Revision.objects.update_or_create(key=bom_split.OWNER_KEY, defaults={'revision': 3})
        with patch.object(bom_split, 'browser_permissions', return_value={'canView': False, 'canMaintain': False}), \
             patch.object(bom_split, 'browser_product_bom', return_value={'bom': None}):
            for slug, _name, _schema in DOMAIN_MODULES:
                permissions = self.request('bootstrap/', slug=slug)['bomPermissionSettings']
                self.assertIs(permissions['externalManagement'], True)
                self.assertIs(permissions['canView'], False)
                self.assertIs(permissions['canMaintain'], False)

    def test_shared_module_permissions_cannot_be_granted_by_domain_admin(self):
        with storage_scope('self-equipment'):
            Group.objects.create(name='系统管理员', scopes={'employees': [{'id': 'A'}]})
        request = set_business_identity(self.factory.get('/'), 'A')
        with permission_scope(request, 'self-equipment'):
            self.assertTrue(views.request_is_product_archive_admin(request))
            self.assertEqual(views.effective_product_field_permissions(request, '自制设备')['parameterInfo'], 'hidden')
        Group.objects.create(name='公共参材', scopes={'employees': [{'id': 'A'}]}, field_permissions={'parameterInfo': 'edit'})
        views.invalidate_request_product_permission_context(request)
        with permission_scope(request, 'self-equipment'):
            self.assertEqual(views.effective_product_field_permissions(request, '自制设备')['parameterInfo'], 'edit')
        with permission_scope(request, 'partner-equipment'):
            self.assertFalse(views.request_is_product_archive_admin(request))

    def test_shared_parameter_rebinding_moves_the_copy_and_retains_identity(self):
        item = ParameterCopy.objects.create(code='UNBOUND-COPY', bid='保留内容')
        ParameterCopy.objects.filter(pk=item.pk).update(product=self.products['self-equipment'])
        with storage_scope('self-equipment'):
            self.assertEqual(ParameterCopy.objects.get(pk=item.pk).bid, '保留内容')
        ParameterCopy.objects.filter(pk=item.pk).update(product=self.products['partner-equipment'])
        with storage_scope('self-equipment'):
            self.assertFalse(ParameterCopy.objects.filter(pk=item.pk).exists())
        with storage_scope('partner-equipment'):
            self.assertEqual(ParameterCopy.objects.get(pk=item.pk).code, 'UNBOUND-COPY')

    def test_legacy_copy_first_assignment_checks_target_permissions_and_source_owner(self):
        Group.objects.create(name='系统管理员', scopes={'employees': [{'id': 'A'}, {'id': 'B'}]})
        with storage_scope('self-equipment'):
            template = Parameter.objects.create(code='SELF-SOURCE')
            Group.objects.create(
                name='本域参数维护', scopes={'employees': [{'id': 'A'}]},
                field_permissions={'name': 'readonly', 'parameterInfo': 'edit'},
            )
        source_copy = ParameterCopy.objects.create(
            code='LEGACY-WITH-SOURCE', source_parameter=template, bid='投标参数', tender='招标参数',
        )
        standalone = ParameterCopy.objects.create(code='LEGACY-STANDALONE', bid='投标参数', tender='招标参数')
        already_related = ParameterCopy.objects.create(
            code='LEGACY-RELATED', bid='投标参数', tender='招标参数',
            payload={'productIds': [self.products['partner-equipment'].pk]},
        )

        def resolved(request):
            match = resolve(request.path)
            return match.func(request, **match.kwargs)

        def assign(copy, slug, status, user=None):
            request = self.factory.patch(f'/api/product-archive/product-parameters/{copy.code}/', {
                'productId': self.products[slug].pk,
                'revision': views.item_revision(copy),
            }, content_type='application/json')
            if user:
                set_business_identity(request, user)
            response = DomainCompatibilityMiddleware(resolved)(request)
            self.assertEqual(response.status_code, status, response.content)
            copy.refresh_from_db()

        assign(source_copy, 'partner-equipment', 403)
        assign(source_copy, 'self-equipment', 403, user='B')
        assign(already_related, 'self-equipment', 403)
        self.assertIsNone(source_copy.product_id)
        assign(source_copy, 'self-equipment', 200, user='A')
        assign(source_copy, 'partner-equipment', 403)
        assign(standalone, 'partner-equipment', 200)
        connection.check_constraints()
        with storage_scope('self-equipment'):
            self.assertEqual(ParameterCopy.objects.get(pk=source_copy.pk).source_parameter_id, template.code)
        with storage_scope('partner-equipment'):
            self.assertEqual(ParameterCopy.objects.get(pk=standalone.pk).code, standalone.code)
            self.assertFalse(ParameterCopy.objects.filter(pk=source_copy.pk).exists())

    def test_price_flow_and_history_are_local_and_foreign_products_are_rejected(self):
        with storage_scope('self-equipment'):
            PriceSettings.objects.create(pk=1, scopes={stage: person_scopes([{'id': user, 'name': user}]) for stage, user in [('initiation','OWNER'),('first','FIRST'),('second','SECOND')]})
            Group.objects.create(name='流程成员', scopes={'employees': [{'id': row['userId']} for row in self.people]}, field_permissions={key: 'edit' for key in views.product_field_keys()})
        product = self.products['self-equipment']
        payload = {'title': '设备价格调整', 'reason': '测试', 'products': [{'productId': product.pk, 'productRevision': views.item_revision(product), 'priceInfo': {'bomPrice': 120}}]}
        flow = self.request('price-change-flows/', payload, 'POST', user='OWNER', status=201)['flow']
        self.request(f'price-change-flows/{flow["id"]}/', slug='partner-equipment', status=404)
        for action, user in [('submit','OWNER'),('approve','FIRST'),('approve','SECOND')]:
            flow = self.request(f'price-change-flows/{flow["id"]}/actions/', {'revision': flow['revision'], 'action': action, 'settingsRevision': 1}, 'POST', user=user)['flow']
        self.assertEqual(flow['status'], 'published')
        self.assertTrue(History.objects.filter(target_id=str(product.pk)).exists())
        foreign = self.products['partner-equipment']
        payload['products'][0].update(productId=foreign.pk, productRevision=views.item_revision(foreign))
        self.request('price-change-flows/', payload, 'POST', user='OWNER', status=409)
        with storage_scope('self-equipment'):
            with self.assertRaises(DatabaseError), transaction.atomic():
                Flow.objects.create(title='越域', initiator_id='A', products=[{'productId': foreign.pk}])
        self.assertEqual(Product.objects.get(pk=foreign.pk).payload['priceInfo']['bomPrice'], 100)

    def test_legacy_url_routes_by_id_and_unscoped_configuration_writes_are_blocked(self):
        def handle(req):
            match = resolve(req.path)
            return match.func(req, **match.kwargs)
        middleware = DomainCompatibilityMiddleware(handle)
        product = self.products['partner-equipment']
        response = middleware(self.factory.get(f'/api/product-archive/products/{product.pk}/'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['X-Product-Domain'], 'partner-equipment')
        response = middleware(self.factory.put('/api/product-archive/categories/', '{}', content_type='application/json'))
        self.assertEqual(response.status_code, 409)

    @patch('product_archive.internal_catalog.validate_internal_service_request', return_value={'serviceName': 'maijie-mall-backend'})
    def test_external_price_catalog_and_procurement_ids_remain_compatible(self, auth):
        from .internal_prices import product_price_lookup
        from .internal_products import product_catalog_products_sync
        from .internal_catalog import product_catalog_product_detail
        codes = [product.kingdee_code for product in self.products.values()]
        response = product_price_lookup(self.factory.post('/', json.dumps({'kingdeeCodes': codes}), content_type='application/json'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual({r['kingdee_code'] for r in json.loads(response.content)['items']}, set(codes))
        product = self.products['self-equipment']
        response = product_catalog_product_detail(self.factory.get('/'), product.pk)
        self.assertEqual(response.status_code, 200, response.content)
        auth.return_value = {'serviceName': 'procurement-management-backend'}
        data = json.loads(product_catalog_products_sync(self.factory.get('/')).content)
        self.assertEqual({r['id'] for r in data['items']}, {p.pk for p in self.products.values()})
