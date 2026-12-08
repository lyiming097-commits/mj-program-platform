"""PostgreSQL regressions for external callers across the physical split."""
import json
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.http import StreamingHttpResponse
from django.test import RequestFactory, TestCase, override_settings
from django.urls import resolve
from django.utils import timezone

from . import internal_catalog as catalog, views
from .domains import DOMAIN_MODULES, parameter_storage
from .domains.api import dispatch
from .domains.context import current_domain, storage_scope
from .domains.middleware import DomainCompatibilityMiddleware
from .models import (
    ProductArchiveCategory as Category,
    ProductArchiveCertificate as Certificate,
    ProductArchiveCertificateProduct as CertificateLink,
    ProductArchiveFieldDefinition as Field,
    ProductArchiveHistory as History,
    ProductArchiveInternalProductCreateRequest as CreateRequest,
    ProductArchiveParameter as Parameter,
    ProductArchivePriceFactorDefault as Factors,
    ProductArchiveProduct as Product,
    ProductArchiveProductOptionalGroup as OptionalGroup,
    ProductArchiveProductOptionalItem as OptionalItem,
    ProductArchiveProductParameter as ParameterCopy,
)
from .test_support import AdminRequestFactory


@skipUnless(connection.vendor == 'postgresql', 'Requires physical PostgreSQL domain tables')
@override_settings(PRODUCT_ARCHIVE_PRODUCT_CREATE_ALLOWED_SERVICES=('maijie-mall-backend',))
class DomainIntegrationTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.auth = patch.object(catalog, 'validate_internal_service_request', return_value={
            'serviceName': 'maijie-mall-backend', 'appId': 'maijie-mall',
        })
        self.validate = self.auth.start()
        self.addCleanup(self.auth.stop)
        for slug, name, _ in DOMAIN_MODULES:
            with storage_scope(slug):
                root = Category.objects.get(parent__isnull=True)
                second = Category.objects.create(key=f'{slug}-SECOND', name='二级', parent=root, level=2)
                Category.objects.create(key=f'{slug}-THIRD', name='三级', parent=second, level=3)
                Factors.objects.update_or_create(key='default', defaults={'a1_factor': Decimal('.37')})
        Factors.objects.update_or_create(key='default', defaults={'a1_factor': Decimal('.89')})

    def payload(self, domain='自制设备', code='PROMOTED'):
        # Contract emitted by maijie-mall's temporary product promotion client.
        return {'schemaVersion': 1, 'product': {
            'kingdeeCode': code, 'name': '临时产品转正', 'shortName': '转正产品',
            'model': 'PROMOTION', 'brand': '迈杰', 'unit': '台',
            'productDomain': domain, 'levelTwo': '二级', 'category': '三级',
            'status': '在售', 'lifecycle': '成熟产品', 'configInfo': '标准配置',
            'packageInfo': '纸箱', 'packageSize': {}, 'grossWeight': '', 'optionalProductIds': [],
        }, 'parameters': {'unique': [], 'shared': []}}

    def post(self, payload, key='promotion', images=None):
        if images is None:
            request = self.factory.post('/api/internal/product-catalog/products/',
                json.dumps(payload), content_type='application/json', HTTP_IDEMPOTENCY_KEY=key)
        else:
            request = self.factory.post('/api/internal/product-catalog/products/', {
                'payload': json.dumps(payload),
                'images': [SimpleUploadedFile(name, body, content_type='image/png') for name, body in images],
            }, HTTP_IDEMPOTENCY_KEY=key)
        response = catalog.product_catalog_products(request)
        self.assertIsNone(current_domain())
        return response.status_code, json.loads(response.content)

    def test_promotion_uses_each_domains_configuration_and_preserves_external_ids(self):
        for slug, name, _ in DOMAIN_MODULES:
            with self.subTest(domain=name):
                status, data = self.post(self.payload(name, slug), key=slug)
                self.assertEqual(status, 201, data)
                self.validate.assert_called_with(self.validate.call_args.args[0],
                    allowed_services=('maijie-mall-backend',))
                product = Product.objects.get(pk=data['product']['id'])
                self.assertEqual(product.payload['priceInfo']['a1Factor'], .37)
                with storage_scope(slug):
                    self.assertTrue(Product.objects.filter(pk=product.pk).exists())
                    self.assertTrue(History.objects.filter(target_type='product', target_id=str(product.pk)).exists())
                detail = catalog.product_catalog_product_detail(self.factory.get('/'), product.pk)
                self.assertEqual(detail.status_code, 200)
                self.assertEqual(json.loads(detail.content)['item']['id'], product.pk)

    def test_custom_fields_are_validated_against_the_selected_module(self):
        with storage_scope('self-equipment'):
            Field.objects.create(key='customFields.voltage', label='电压')
        payload = self.payload()
        payload['product']['customFields'] = {'voltage': '220V'}
        status, data = self.post(payload)
        self.assertEqual(status, 201, data)
        self.assertEqual(data['product']['customFields']['voltage'], '220V')
        payload['product'].update(productDomain='自制家具', kingdeeCode='OTHER')
        status, data = self.post(payload, key='other')
        self.assertEqual((status, data['code']), (400, 'UNKNOWN_CUSTOM_FIELD'))

    def test_parameters_images_optional_links_and_replay_are_atomic(self):
        option = Product.objects.create(name='选配', product_domain='自制设备')
        with storage_scope('self-equipment'):
            Parameter.objects.create(code='SHARED', bid='共享投标', tender='共享招标', scheme='共享方案')
        payload = self.payload()
        payload['product']['optionalProductIds'] = [option.pk]
        payload['parameters'] = {'unique': [{'code': 'PROMOTED-PARAM', 'bid': '投标', 'tender': '招标', 'scheme': '方案'}],
                                 'shared': [{'sourceParameterId': 'SHARED'}]}
        images = [('front.png', b'\x89PNG\r\n\x1a\nfront')]
        with TemporaryDirectory() as directory, override_settings(BASE_DIR=Path(directory)):
            status, first = self.post(payload, images=images)
            self.assertEqual(status, 201, first)
            status, replay = self.post(payload, images=images)
            self.assertEqual(status, 200, replay)
            self.assertTrue(replay['idempotent'])
            self.assertEqual(first['product'], replay['product'])
            self.assertEqual(len([p for p in Path(directory).rglob('*') if p.is_file()]), 1)
            with storage_scope('self-equipment'):
                product = Product.objects.get(pk=first['product']['id'])
                self.assertEqual(ParameterCopy.objects.filter(product=product).count(), 2)
                self.assertEqual(History.objects.filter(target_type='parameter').count(), 2)
                self.assertEqual(first['product']['optionalProductIds'], [option.pk])
            changed = deepcopy(payload)
            changed['product']['productDomain'] = '自制家具'
            status, conflict = self.post(changed, images=images)
            self.assertEqual((status, conflict['code']), (409, 'IDEMPOTENCY_CONFLICT'))
            self.assertEqual(CreateRequest.objects.count(), 1)

    def test_catalog_detail_reads_physical_parameters_and_keeps_legacy_bindings(self):
        with storage_scope('self-equipment'):
            product = Product.objects.create(
                name='目录详情', product_domain='自制设备',
                payload={'parameterOrder': ['DETAIL-OLD-COPY', 'DETAIL-COPY']},
            )
            option = Product.objects.create(name='选配', product_domain='自制设备')
            legacy_product = Product.objects.create(name='历史关联', product_domain='自制设备')
            template = Parameter.objects.create(
                code='DETAIL-TEMPLATE', payload={'productIds': [option.pk]},
            )
            Parameter.objects.create(code='DETAIL-OLD-TEMPLATE')
            group = OptionalGroup.objects.create(product=product, name='支架')
            OptionalItem.objects.create(group=group, option_product=option)

        ParameterCopy.objects.create(
            code='DETAIL-OLD-BINDING', source_parameter_id=template.code,
            payload={'productId': str(legacy_product.pk)},
        )
        ParameterCopy.objects.create(
            code='DETAIL-DELETED-BINDING', source_parameter_id=template.code,
            payload={'productId': '12345'}, deleted_at=timezone.now(),
        )
        with storage_scope('self-equipment'):
            ParameterCopy.objects.create(code='DETAIL-COPY', product=product, source_parameter=template)
            ParameterCopy.objects.create(
                code='DETAIL-OLD-COPY', product=product, payload={'sourceParameterId': 'DETAIL-OLD-TEMPLATE'},
            )
        with storage_scope('self-equipment'):
            certificate = Certificate.objects.create(
                code='DETAIL-CERTIFICATE', name='本域证书', owner_product_id=product.pk, product_ids=[product.pk],
            )
            CertificateLink.objects.create(certificate=certificate, product=product, is_owner=True)

        path = f'/api/internal/product-catalog/products/{product.pk}/detail/'
        with patch.object(parameter_storage, 'installed', return_value=False):
            legacy_response = catalog.product_catalog_product_detail(self.factory.get(path), product.pk)

        scopes = []

        def record_parameter_query(execute, sql, params, many, context):
            if 'FROM "product_archive_product_parameter"' in sql or 'FROM "product_archive_parameter"' in sql:
                scopes.append(current_domain())
            return execute(sql, params, many, context)

        with connection.execute_wrapper(record_parameter_query):
            response = catalog.product_catalog_product_detail(self.factory.get(path), product.pk)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(scopes, ['self-equipment'] * 3)
        self.assertIsNone(current_domain())
        self.assertEqual(json.loads(response.content), json.loads(legacy_response.content))
        detail = json.loads(response.content)['item']
        self.assertEqual([row['id'] for row in detail['parameterRows']], [
            'DETAIL-TEMPLATE', 'DETAIL-OLD-TEMPLATE', 'DETAIL-OLD-COPY', 'DETAIL-COPY',
        ])
        self.assertEqual(detail['parameterRows'][0]['productIds'], [option.pk, legacy_product.pk, product.pk])
        self.assertEqual(detail['optionalGroups'][0]['items'][0]['productId'], option.pk)
        self.assertEqual(detail['related']['certificates'][0]['id'], 'DETAIL-CERTIFICATE')

    def test_catalog_detail_reads_certificate_copy_from_product_domain_only(self):
        """商城详情必须读取产品所属域的证书副本，不能混用同编号证书。"""
        with storage_scope('self-equipment'):
            self_product = Product.objects.create(name='自制设备证书产品', product_domain='自制设备')
            self_certificate = Certificate.objects.create(
                code='DOMAIN-CERT-SAME-CODE', name='自制设备证书',
                owner_product_id=self_product.pk, product_ids=[self_product.pk],
            )
            CertificateLink.objects.create(
                certificate=self_certificate, product=self_product, is_owner=True,
            )
        with storage_scope('self-furniture'):
            furniture_product = Product.objects.create(name='自制家具证书产品', product_domain='自制家具')
            furniture_certificate = Certificate.objects.create(
                code='DOMAIN-CERT-SAME-CODE', name='自制家具证书',
                owner_product_id=furniture_product.pk, product_ids=[furniture_product.pk],
            )
            CertificateLink.objects.create(
                certificate=furniture_certificate, product=furniture_product, is_owner=True,
            )

        self_path = f'/api/internal/product-catalog/products/{self_product.pk}/detail/'
        furniture_path = f'/api/internal/product-catalog/products/{furniture_product.pk}/detail/'
        self_detail = json.loads(
            catalog.product_catalog_product_detail(self.factory.get(self_path), self_product.pk).content
        )['item']
        furniture_detail = json.loads(
            catalog.product_catalog_product_detail(self.factory.get(furniture_path), furniture_product.pk).content
        )['item']
        self.assertEqual(
            [(row['id'], row['name']) for row in self_detail['related']['certificates']],
            [('DOMAIN-CERT-SAME-CODE', '自制设备证书')],
        )
        self.assertEqual(
            [(row['id'], row['name']) for row in furniture_detail['related']['certificates']],
            [('DOMAIN-CERT-SAME-CODE', '自制家具证书')],
        )

    def test_domain_certificate_lists_and_bindings_are_isolated(self):
        """域内证书列表/绑定只操作当前产品域，不能跨域绑定。"""
        with storage_scope('self-equipment'):
            self_product = Product.objects.create(name='证书域产品', product_domain='自制设备')
        with storage_scope('self-furniture'):
            furniture_product = Product.objects.create(name='另一证书域产品', product_domain='自制家具')

        admin_factory = AdminRequestFactory()
        create_request = admin_factory.post(
            '/api/product-archive/domains/self-equipment/certificates/',
            json.dumps({
                'id': 'DOMAIN-CERT-API', 'name': '域内证书', 'type': '检测报告',
                'previewUrl': 'https://example.com/certificate.pdf',
                'previewFileName': 'certificate.pdf', 'previewFileType': 'application/pdf',
                'productIds': [self_product.pk], 'ownerProductId': self_product.pk,
            }), content_type='application/json',
        )
        created = dispatch(create_request, 'self-equipment', 'certificates/')
        self.assertEqual(created.status_code, 201, created.content)

        def certificate_list(slug):
            request = admin_factory.get(f'/api/product-archive/domains/{slug}/certificates/')
            response = dispatch(request, slug, 'certificates/')
            self.assertEqual(response.status_code, 200, response.content)
            return json.loads(response.content)['items']

        self.assertEqual([row['id'] for row in certificate_list('self-equipment')], ['DOMAIN-CERT-API'])
        self.assertEqual(certificate_list('self-furniture'), [])

        cross_domain_request = admin_factory.post(
            '/api/product-archive/domains/self-furniture/certificate-bindings/',
            json.dumps({
                'productId': furniture_product.pk,
                'productRevision': views.item_revision(furniture_product),
                'certificateIds': ['DOMAIN-CERT-API'],
                'certificateRevisions': {
                    'DOMAIN-CERT-API': json.loads(created.content)['item']['revision'],
                },
            }), content_type='application/json',
        )
        cross_domain = dispatch(cross_domain_request, 'self-furniture', 'certificate-bindings/')
        self.assertIn(cross_domain.status_code, (400, 404, 409), cross_domain.content)
        with storage_scope('self-equipment'):
            self.assertEqual(
                list(CertificateLink.objects.filter(certificate_id='DOMAIN-CERT-API').values_list('product_id', flat=True)),
                [self_product.pk],
            )

    def test_legacy_certificate_create_routes_multiple_products_in_same_domain(self):
        with storage_scope('self-equipment'):
            first = Product.objects.create(name='同域证书产品1', product_domain='自制设备')
            second = Product.objects.create(name='同域证书产品2', product_domain='自制设备')

        def resolved(request):
            match = resolve(request.path)
            return match.func(request, *match.args, **match.kwargs)

        request = AdminRequestFactory().post(
            '/api/product-archive/certificates/',
            json.dumps({
                'id': 'SAME-DOMAIN-CERT', 'name': '同域证书', 'type': '检测报告',
                'previewUrl': 'https://example.com/same-domain.pdf',
                'previewFileName': 'same-domain.pdf', 'previewFileType': 'application/pdf',
                'productIds': [first.pk, second.pk], 'ownerProductId': first.pk,
            }), content_type='application/json',
        )
        response = DomainCompatibilityMiddleware(resolved)(request)
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response['X-Product-Domain'], 'self-equipment')
        with storage_scope('self-equipment'):
            certificate = Certificate.objects.get(code='SAME-DOMAIN-CERT')
            self.assertEqual(views.certificate_product_id_list(certificate), [str(first.pk), str(second.pk)])

    def test_successful_promotion_replays_after_module_configuration_changes(self):
        with storage_scope('self-equipment'):
            field = Field.objects.create(key='customFields.voltage', label='电压')
        payload = self.payload()
        payload['product']['customFields'] = {'voltage': '220V'}
        status, first = self.post(payload)
        self.assertEqual(status, 201, first)
        with storage_scope('self-equipment'):
            Field.objects.filter(pk=field.pk).update(enabled=False)
            Category.objects.filter(level=3, name='三级').update(name='改名后的分类')
        status, replay = self.post(payload)
        self.assertEqual(status, 200, replay)
        self.assertTrue(replay['idempotent'])
        self.assertEqual(replay['product'], first['product'])
        self.assertEqual(Product.objects.count(), 1)
        status, fresh = self.post(payload, key='new-invalid-request')
        self.assertEqual((status, fresh['code']), (400, 'UNKNOWN_CUSTOM_FIELD'))

    def test_global_code_conflicts_do_not_overwrite_other_modules(self):
        existing = Product.objects.create(name='既有产品', kingdee_code='PROMOTED', product_domain='自制家具')
        status, data = self.post(self.payload())
        self.assertEqual((status, data['code']), (409, 'KINGDEE_CODE_CONFLICT'))
        self.assertEqual(data['details']['productId'], existing.pk)
        existing.refresh_from_db()
        self.assertEqual(existing.name, '既有产品')
        self.assertFalse(CreateRequest.objects.exists())

    def test_global_parameter_codes_cannot_overwrite_another_domain(self):
        other = Product.objects.create(name='其他产品', product_domain='自制家具')
        ParameterCopy.objects.create(product=other, code='TAKEN', bid='保留内容')
        payload = self.payload()
        payload['parameters']['unique'] = [{'code': 'TAKEN', 'bid': '投标', 'tender': '招标', 'scheme': '方案'}]
        status, data = self.post(payload)
        self.assertEqual((status, data['code']), (409, 'PARAMETER_CODE_CONFLICT'))
        self.assertEqual(ParameterCopy.objects.get(code='TAKEN').bid, '保留内容')
        self.assertFalse(Product.objects.filter(kingdee_code='PROMOTED').exists())

    def test_failure_cleans_up_products_identity_parameters_files_and_request(self):
        payload = self.payload()
        payload['parameters']['unique'] = [{'code': 'ROLLBACK', 'bid': '投标', 'tender': '招标', 'scheme': '方案'}]
        payload['parameters']['shared'] = [{'sourceParameterId': 'MISSING'}]
        with TemporaryDirectory() as directory, override_settings(BASE_DIR=Path(directory)):
            status, data = self.post(payload, images=[('front.png', b'\x89PNG\r\n\x1a\nfront')])
            self.assertEqual((status, data['code']), (404, 'SHARED_PARAMETER_NOT_FOUND'))
            self.assertFalse(Product.objects.exists())
            self.assertFalse(ParameterCopy.objects.exists())
            self.assertFalse(CreateRequest.objects.exists())
            self.assertFalse(History.objects.exists())
            self.assertFalse(any(p.is_file() for p in Path(directory).rglob('*')))

    def test_cross_domain_optional_links_return_validation_error_without_residue(self):
        other = Product.objects.create(name='其他域选配', product_domain='自制家具')
        payload = self.payload()
        payload['product']['optionalProductIds'] = [other.pk]
        status, data = self.post(payload)
        self.assertEqual(status, 400, data)
        self.assertFalse(Product.objects.filter(kingdee_code='PROMOTED').exists())
        self.assertFalse(CreateRequest.objects.exists())

    def test_unknown_or_default_domain_cannot_create_new_module(self):
        for domain in ('不存在', '默认分类', '', None, []):
            status, data = self.post(self.payload(domain))
            self.assertEqual(status, 400, data)
        self.assertFalse(Product.objects.exists())

    def test_malformed_module_configuration_returns_400(self):
        for body in ({'groups': None}, {'groups': {}}, {'domainFieldConfig': {'enabledByDomain': None}},
                     {'groups': [{'domainFieldPermissions': None}]}):
            request = AdminRequestFactory().put('/', json.dumps(body), content_type='application/json')
            response = dispatch(request, 'self-equipment', 'product-field-permissions/')
            self.assertEqual(response.status_code, 400, response.content)

    def test_shared_parameter_binding_history_remains_visible_in_owning_domain(self):
        product = Product.objects.create(name='公共参材绑定', product_domain='自制家具')
        request = AdminRequestFactory().post('/', json.dumps({
            'productId': product.pk, 'productRevision': views.item_revision(product),
            'parameters': [{'id': 'PUBLIC-BIND', 'bid': '投标', 'tender': '招标', 'scheme': '方案'}],
        }), content_type='application/json')
        response = views.product_parameter_bindings(request)
        self.assertEqual(response.status_code, 201, response.content)
        with storage_scope('self-furniture'):
            self.assertTrue(ParameterCopy.objects.filter(code='PUBLIC-BIND').exists())
            self.assertTrue(History.objects.filter(target_type='parameter', target_id='PUBLIC-BIND').exists())

    def test_streaming_download_is_lazy_scoped_and_closes_resources(self):
        seen, closed = [], []
        def chunks():
            try:
                for _ in range(2):
                    seen.append(current_domain())
                    yield Category.objects.get(parent__isnull=True).name.encode()
            finally:
                closed.append(True)
        original = StreamingHttpResponse(chunks(), status=206, content_type='application/octet-stream')
        original['Content-Range'] = 'bytes 0-23/48'
        match = SimpleNamespace(func=lambda request: original, args=(), kwargs={})
        with patch('product_archive.domains.api.resolve', return_value=match):
            result = dispatch(AdminRequestFactory().get('/'), 'self-furniture', 'products/1/image/')
        self.assertTrue(result.streaming)
        self.assertEqual(seen, [], 'Downloads must not be buffered in memory before sending')
        self.assertEqual(result.status_code, 206)
        self.assertEqual(result['Content-Range'], 'bytes 0-23/48')
        iterator = iter(result.streaming_content)
        self.assertEqual(next(iterator), '自制家具'.encode())
        self.assertIsNone(current_domain())
        self.assertEqual(seen, ['self-furniture'])
        # RequestFactory does not open a real request/connection lifecycle.
        with patch('django.http.response.signals.request_finished.send'):
            result.close()  # Client disconnect before the next chunk.
        self.assertEqual(closed, [True])
        self.assertIsNone(current_domain())

    def test_catalog_and_procurement_pages_cover_all_modules_and_recycled_records(self):
        from .internal_products import product_catalog_products_sync
        from django.utils import timezone
        created = []
        for index, (slug, name, _) in enumerate(DOMAIN_MODULES):
            status, data = self.post(self.payload(name, slug), key=slug)
            self.assertEqual(status, 201, data)
            product = Product.objects.get(pk=data['product']['id'])
            created.append(product.pk)
            if index == 0:
                Product.objects.filter(pk=product.pk).update(deleted_at=timezone.now())
        catalog_ids = []
        for page in range(1, 5):
            response = catalog.product_catalog_products(self.factory.get('/', {'page': page, 'pageSize': 2}))
            self.assertEqual(response.status_code, 200, response.content)
            data = json.loads(response.content)
            catalog_ids.extend(row['id'] for row in data['items'])
        self.assertEqual(set(catalog_ids), set(created[1:]))
        self.assertEqual(len(catalog_ids), len(set(catalog_ids)))
        categories = catalog.product_catalog_categories(self.factory.get('/'))
        self.assertEqual(categories.status_code, 200)
        roots = [row for row in json.loads(categories.content)['items'] if row['level'] == 1]
        self.assertEqual({row['name'] for row in roots}, {name for _, name, _ in DOMAIN_MODULES})
        synced, query = [], {'limit': 2}
        while True:
            response = product_catalog_products_sync(self.factory.get('/', query))
            self.assertEqual(response.status_code, 200, response.content)
            data = json.loads(response.content)
            synced.extend(data['items'])
            if not data['nextCursor']:
                break
            query = {'limit': 2, 'cursor': data['nextCursor'], 'syncUntil': data['syncUntil']}
        self.assertEqual([row['id'] for row in synced], sorted(created))
        self.assertTrue(synced[0]['deleted'])
        self.assertEqual({row['categoryPath'][0]['name'] for row in synced}, {name for _, name, _ in DOMAIN_MODULES})

    def test_internal_authentication_is_required_before_any_writes(self):
        from product_identity.service_auth import validate_internal_service_request
        self.validate.side_effect = validate_internal_service_request
        status, data = self.post(self.payload())
        self.assertEqual((status, data['code']), (403, 'MISSING_INTERNAL_CREDENTIALS'))
        self.assertFalse(Product.objects.exists())
        self.assertFalse(CreateRequest.objects.exists())
