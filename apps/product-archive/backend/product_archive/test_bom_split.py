import json
from io import StringIO
from unittest.mock import patch
from django.core.management import call_command
from django.core.management.base import CommandError
from django.http import JsonResponse
from django.test import TestCase, RequestFactory
from . import bom_split
from .models import ProductArchiveConfigurationRevision, ProductArchiveBaseBomMaterial, ProductArchiveProduct
from .management.commands.export_bom_module import exact_json


class BomSplitTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.state = ProductArchiveConfigurationRevision.objects.create(key=bom_split.OWNER_KEY, revision=1)

    def test_frozen_write_never_reaches_old_view(self):
        self.state.revision = 2; self.state.save()
        view = lambda request: self.fail('旧写入不应执行')
        response = bom_split.route(view)(self.factory.patch('/api/product-archive/standard-bom/', '{}', content_type='application/json'))
        self.assertEqual(response.status_code, 503)
        response = bom_split.route(lambda request: JsonResponse({'ok': True}))(self.factory.get('/api/product-archive/base-bom/'))
        self.assertEqual(response.status_code, 200)

    def test_external_route_preserves_request_and_moves_path(self):
        self.state.revision = 3; self.state.save()
        request = self.factory.patch('/api/product-archive/base-bom/42/?q=x', '{}', content_type='application/json', HTTP_AUTHORIZATION='Bearer caller')
        with patch.object(bom_split, 'relay', return_value=JsonResponse({'ok': True})) as relay:
            response = bom_split.route(lambda request: self.fail('禁止旧库写入'))(request)
        relay.assert_called_once_with(request, '/api/material-management/base-bom/42/')
        self.assertEqual(response.status_code, 200)

    def test_activation_requires_matching_freeze_and_ready_target(self):
        call_command('bom_module_cutover', 'freeze', stdout=StringIO())
        self.state.refresh_from_db()
        with patch.object(bom_split, 'internal_request', return_value={'ok': True, 'digest': 'a'*64, 'active': True, 'sourceFrozenAt': 'wrong'}):
            with self.assertRaises(CommandError):call_command('bom_module_cutover', 'activate', sha256='a'*64, stdout=StringIO())
        self.state.refresh_from_db(); self.assertEqual(self.state.revision, 2)
        with patch.object(bom_split, 'internal_request', return_value={'ok': True, 'digest': 'a'*64, 'active': True, 'sourceFrozenAt': self.state.updated_at.isoformat()}):
            call_command('bom_module_cutover', 'activate', sha256='a'*64, stdout=StringIO())
        self.state.refresh_from_db(); self.assertEqual(self.state.revision, 3)
        with self.assertRaises(CommandError):call_command('bom_module_cutover', 'cancel-freeze', stdout=StringIO())

    def test_cancel_freeze_rejects_target_that_already_accepts_writes(self):
        self.state.revision=2;self.state.save()
        with patch.object(bom_split, 'internal_request', return_value={'ok': True, 'active': True}):
            with self.assertRaises(CommandError):call_command('bom_module_cutover','cancel-freeze',stdout=StringIO())
        self.state.refresh_from_db();self.assertEqual(self.state.revision,2)

    def test_cancel_freeze_requires_durable_revocation_of_this_freeze(self):
        self.state.revision=2;self.state.save()
        frozen_at = self.state.updated_at.isoformat()
        with patch.object(bom_split, 'internal_request', return_value={'ok': True, 'revoked': True, 'sourceFrozenAt': frozen_at}) as revoke:
            call_command('bom_module_cutover', 'cancel-freeze', stdout=StringIO())
        revoke.assert_called_once_with('revoke-freeze/', data={'sourceFrozenAt': frozen_at})
        self.state.refresh_from_db();self.assertEqual(self.state.revision,1)

    def test_failed_revocation_keeps_source_frozen(self):
        self.state.revision=2;self.state.save()
        with patch.object(bom_split, 'internal_request', side_effect=bom_split.BomServiceUnavailable('服务不可用')):
            with self.assertRaises(CommandError):call_command('bom_module_cutover', 'cancel-freeze', stdout=StringIO())
        self.state.refresh_from_db();self.assertEqual(self.state.revision,2)

    def test_expiry_cannot_mutate_frozen_source(self):
        material=ProductArchiveBaseBomMaterial.objects.create(material_code='FROZEN',material_name='冻结物料',drawing_confirmed=True)
        self.state.revision=2;self.state.save()
        bom_split.persist_expired_confirmation(ProductArchiveBaseBomMaterial,material.pk,'drawing_confirmed',False)
        material.refresh_from_db();self.assertTrue(material.drawing_confirmed)

    def test_directory_keeps_product_and_field_authorization_without_bom_reads(self):
        product=ProductArchiveProduct.objects.create(name='可见产品',model='A',product_domain='自制设备')
        ProductArchiveProduct.objects.create(name='不可见产品',model='B',product_domain='自制设备')
        request=self.factory.get('/api/product-archive/bom-product-references/');request.auth_user_id='reader'
        with patch('product_archive.views.filter_product_queryset_by_managed_domains',return_value=ProductArchiveProduct.objects.filter(pk=product.pk)), patch('product_archive.views.product_field_permissions_for_item',return_value={'visible':True}), patch('product_archive.views.product_directory_to_dict',return_value={'id':product.pk,'name':'可见产品'}) as serialize, patch.object(bom_split,'internal_boms',side_effect=AssertionError('目录不能读取BOM')):
            response=bom_split.product_references(request)
        self.assertEqual(json.loads(response.content)['items'],[{'id':product.pk,'name':'可见产品'}])
        self.assertEqual(serialize.call_args.kwargs['field_permissions'],{'visible':True})
        self.assertEqual(bom_split.product_references(self.factory.get('/')).status_code,401)

    def test_service_failure_is_explicit_503(self):
        response=bom_split.BomServiceErrorMiddleware(lambda r:None).process_exception(self.factory.get('/'),bom_split.BomServiceUnavailable('服务不可用'))
        self.assertEqual(response.status_code,503)

    def test_snapshot_preserves_timestamp_microseconds(self):
        from datetime import datetime,timezone
        self.assertEqual(exact_json(datetime(2026,12,1,1,2,3,123456,tzinfo=timezone.utc)),'2026-12-01T01:02:03.123456+00:00')

    def test_relay_preserves_identity_body_and_cookie_origin_evidence(self):
        request=self.factory.patch('/api/product-archive/base-bom/42/?q=x', '{"revision":"old"}',content_type='application/json',HTTP_COOKIE='platform_session=caller',HTTP_ORIGIN='https://oa.hzmaijie.com:4433',HTTP_REFERER='https://oa.hzmaijie.com:4433/product-archive/',HTTP_SEC_FETCH_SITE='same-origin')
        with patch('urllib.request.urlopen') as open_url:
            upstream=open_url.return_value
            upstream.read.return_value=b'{"ok":false,"error":"conflict"}'
            upstream.code=409;upstream.headers={'Content-Type':'application/json'}
            response=bom_split.relay(request,'/api/material-management/base-bom/42/')
        outgoing=open_url.call_args.args[0]
        headers={key.lower():value for key,value in outgoing.header_items()}
        self.assertEqual(headers['cookie'],'platform_session=caller')
        self.assertEqual(headers['sec-fetch-site'],'same-origin')
        self.assertEqual(headers['origin'],'https://oa.hzmaijie.com:4433')
        self.assertNotIn('authorization',headers)
        self.assertTrue(outgoing.full_url.endswith('/api/material-management/base-bom/42/?q=x'))
        self.assertEqual(outgoing.data,request.body);self.assertEqual(response.status_code,409)


from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from threading import Event
from unittest import skipUnless
from django.db import connection, close_old_connections, connections
from django.test import TransactionTestCase


@skipUnless(connection.vendor == 'postgresql', 'Row-lock cutover is verified on isolated PostgreSQL')
class BomFreezeConcurrencyTests(TransactionTestCase):
    def test_freeze_waits_for_inflight_mutation(self):
        ProductArchiveConfigurationRevision.objects.create(key=bom_split.OWNER_KEY,revision=1)
        entered,release,freezing=Event(),Event(),Event()
        def write():
            close_old_connections()
            try:
                def view(request):
                    entered.set()
                    if not release.wait(5):raise RuntimeError('test coordination timeout')
                    ProductArchiveBaseBomMaterial.objects.create(material_code='IN-FLIGHT',material_name='已提交写入')
                    return JsonResponse({'ok':True})
                return bom_split.route(view)(RequestFactory().post('/api/product-archive/base-bom/')).status_code
            finally:connections.close_all()
        def freeze():
            close_old_connections()
            try:
                freezing.set();call_command('bom_module_cutover','freeze',stdout=StringIO())
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            save=pool.submit(write)
            try:
                self.assertTrue(entered.wait(5))
                cutoff=pool.submit(freeze);self.assertTrue(freezing.wait(5))
                with self.assertRaises(FutureTimeout):cutoff.result(timeout=0.1)
            finally:release.set()
            self.assertEqual(save.result(timeout=5),200);cutoff.result(timeout=5)
        self.assertEqual(bom_split.owner_state(),2)
        self.assertTrue(ProductArchiveBaseBomMaterial.objects.filter(material_code='IN-FLIGHT').exists())
        denied=bom_split.route(lambda request:self.fail('冻结后不能写入'))(RequestFactory().post('/api/product-archive/base-bom/'))
        self.assertEqual(denied.status_code,503)
