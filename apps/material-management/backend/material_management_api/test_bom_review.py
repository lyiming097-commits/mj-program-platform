"""Regression cases found while reviewing the independent BOM migration."""
import json
import hashlib
from datetime import timedelta
from io import StringIO, BytesIO
from unittest.mock import patch

from django.utils import timezone
from django.test import TestCase
from django.core.management import call_command
from django.core.management.base import CommandError

from .bom import api, domain, support, internal, transfer
from .bom.models import ProductArchiveBomGroup, ProductArchiveProduct, ProductArchiveProductBomCombination
from .models import AppConfigurationRevision
from . import test_bom_migration as migration_tests


class BomReviewTests(TestCase):
    setUp = migration_tests.MigratedBomTests.setUp
    request = migration_tests.MigratedBomTests.request
    node = migration_tests.MigratedBomTests.node
    create_bom = migration_tests.MigratedBomTests.create_bom
    def test_product_list_revision_can_create_bom_for_new_master_product(self):
        self.access.return_value = {102: {'id': 102, 'name': '新产品', 'revision': 'master-revision'}}
        response = self.request(api.products)
        row = json.loads(response.content)['items'][0]
        result = self.request(api.endpoint(domain.standard_bom), 'post', {
            'productId': 102, 'productRevision': row['revision'], 'nodes': [self.node()],
        })
        self.assertEqual(result.status_code, 201, result.content)

    def test_directory_read_does_not_invalidate_open_bom_editor(self):
        self.create_bom()
        before = self.product.updated_at
        self.access.return_value[101]['revision'] = 'changed-product-master'
        self.request(api.products)
        self.product.refresh_from_db()
        self.assertEqual(self.product.updated_at, before)

    def test_new_master_product_can_be_opened_without_loading_list_first(self):
        self.access.return_value[102] = {'id': 102, 'name': '新产品', 'revision': 'master-revision'}
        response = self.request(api.endpoint(domain.standard_bom), 'get', {'productId': 102})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(ProductArchiveProduct.objects.filter(pk=102).exists())

    def test_combo_edit_conflict_and_delete_on_postgresql(self):
        self.create_bom()
        group = ProductArchiveBomGroup.objects.create(name='装配组')
        result = self.request(api.endpoint(domain.product_bom_combinations), 'post', {
            'productId': 101, 'productRevision': domain.item_revision(self.product),
            'bomGroupId': str(group.pk), 'name': '组合', 'items': [{'materialId': 201, 'quantity': '1'}],
        })
        data = json.loads(result.content)
        payload = {'productRevision': data['product']['revision'], 'revision': data['item']['revision'],
                   'bomGroupId': str(group.pk), 'name': '修改后组合', 'items': [{'materialId': 201, 'quantity': '0.125'}]}
        endpoint = api.endpoint(domain.product_bom_combination_detail)
        result = self.request(endpoint, 'patch', payload, data['item']['id'])
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(self.request(endpoint, 'patch', payload, data['item']['id']).status_code, 409)
        data = json.loads(result.content)
        combo = data['product']['bomCombinationRows'][0]
        result = self.request(endpoint, 'delete', {
            'productRevision': data['product']['revision'], 'revision': combo['revision'],
        }, combo['id'])
        self.assertEqual(result.status_code, 200, result.content)
        self.assertFalse(ProductArchiveProductBomCombination.objects.exists())

    def test_stale_expiry_read_cannot_erase_new_confirmation(self):
        self.material.drawing_confirmed = True
        self.material.drawing_confirmed_at = timezone.now() - timedelta(days=400)
        self.material.save()
        type(self.material).objects.filter(pk=self.material.pk).update(drawing_confirmed_at=timezone.now())
        domain.expire_bom_confirmations(self.material)
        self.material.refresh_from_db()
        self.assertTrue(self.material.drawing_confirmed)

    def test_malformed_directory_returns_service_error(self):
        request = self.factory.get('/', HTTP_AUTHORIZATION='Bearer test')
        # Bypass the fixture's directory mock to exercise the wire decoder.
        with patch('material_management_api.bom.support.urlopen') as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = b'{"items":[{"id":"broken"}]}'
            with self.assertRaises(support.ProductDirectoryUnavailable):
                self.directory_fetch(request)

    # Saved before setUp replaces the function with the directory fixture.
    directory_fetch = staticmethod(support.fetch_product_references)

    def test_export_metadata_uses_authorized_current_fields(self):
        from openpyxl import load_workbook
        from urllib.parse import unquote
        self.create_bom()
        self.access.return_value[101] = {'id': 101, 'name': '新名称'}
        response = self.request(api.endpoint(domain.standard_bom_export), 'get', {'productId': 101})
        self.assertEqual(response.status_code, 200)
        self.assertIn('新名称', unquote(response['Content-Disposition']))
        self.assertNotIn('P1', response['Content-Disposition'])
        book = load_workbook(BytesIO(response.content))
        self.assertIn('新名称', book.properties.title)
        self.assertNotIn('P1', book.properties.title)

    def test_combo_limit_does_not_silently_drop_rows(self):
        with self.assertRaisesMessage(ValueError, '最多包含200种物料'):
            domain.normalize_product_bom_combination_payload({'name': '组合', 'items': [
                {'materialId': i + 1, 'quantity': '1'} for i in range(201)
            ]})

    def test_permission_read_cannot_change_unactivated_snapshot(self):
        AppConfigurationRevision.objects.filter(key='bom:write-owner').update(revision=1)
        response = self.request(api.endpoint(domain.bom_permissions))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(domain.ProductArchiveBomPermission.objects.exists())

    def test_subject_can_expand_after_identity_only_lookup(self):
        request = self.factory.get('/')
        request.auth_user_id = 'user'
        support.request_product_archive_subject(request)
        subject = support.request_product_archive_subject(request, include_departments=True)
        self.assertIn('2', subject['departmentIds'])
        self.assertTrue(support.permission_scopes_match_subject(
            {'departments': [{'id': '2', 'includeSubDepartments': True}]},
            {'userId': 'user', 'departmentIds': {'2'}, 'ancestorDepartmentIds': {'1'}},
        ))


class BomRevocationTests(TestCase):
    def setUp(self):
        self.frozen_at = timezone.now().isoformat()
        self.payload = {'schema': 'bom-module-transfer-v1', **{key: [] for key in transfer.COLLECTIONS},
                        'sourceFrozenAt': self.frozen_at}
        self.raw = json.dumps(self.payload).encode()
        self.digest = hashlib.sha256(self.raw).hexdigest()
        self.factory = migration_tests.RequestFactory()
        self.auth = patch('material_management_api.bom.internal.validate_internal_service_request', return_value={}).start()
        self.addCleanup(patch.stopall)

    def revoke(self):
        return internal.revoke_freeze(self.factory.post('/', json.dumps({'sourceFrozenAt': self.frozen_at}), content_type='application/json'))

    def activate(self):
        with patch('pathlib.Path.read_bytes', return_value=self.raw):
            call_command('activate_bom_module', 'unused-snapshot', sha256=self.digest, stdout=StringIO())

    def test_revoke_before_import_blocks_late_snapshot_activation(self):
        self.assertEqual(self.revoke().status_code, 200)
        transfer.transfer(self.payload, self.digest, apply=True)
        with self.assertRaisesMessage(CommandError, '冻结已撤销'):
            self.activate()
        self.assertFalse(support.bom_writes_active())

    def test_active_database_cannot_be_revoked(self):
        transfer.transfer(self.payload, self.digest, apply=True)
        self.activate()
        self.assertEqual(self.revoke().status_code, 409)
        self.assertTrue(support.bom_writes_active())


    def test_revocation_does_not_block_a_later_freeze(self):
        self.assertEqual(self.revoke().status_code, 200)
        self.payload['sourceFrozenAt'] = (timezone.now() + timedelta(seconds=1)).isoformat()
        self.raw = json.dumps(self.payload).encode()
        self.digest = hashlib.sha256(self.raw).hexdigest()
        transfer.transfer(self.payload, self.digest, apply=True)
        self.activate()
        self.assertTrue(support.bom_writes_active())


from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from threading import Event
from unittest import skipUnless
from django.db import connection, connections
from django.test import TransactionTestCase


@skipUnless(connection.vendor == 'postgresql', 'PostgreSQL locks are required')
class BomRevocationConcurrencyTests(TransactionTestCase):
    def test_revocation_waits_for_activation_and_cannot_reopen_source(self):
        frozen_at = timezone.now().isoformat()
        payload = {'schema': 'bom-module-transfer-v1', **{key: [] for key in transfer.COLLECTIONS},
                   'sourceFrozenAt': frozen_at}
        raw = json.dumps(payload).encode()
        digest = hashlib.sha256(raw).hexdigest()
        # TransactionTestCase flush removes seeded settings; recreate the import lock.
        from .models import CatalogSettings
        CatalogSettings.objects.get_or_create(pk=1)
        transfer.transfer(payload, digest, apply=True)
        verifying, release, revoking = Event(), Event(), Event()

        def verify(prepared):
            verifying.set()
            if not release.wait(5):
                raise RuntimeError('test coordination timeout')
            return transfer.verify_rows(prepared)

        def activate():
            try:
                with patch('pathlib.Path.read_bytes', return_value=raw), patch(
                    'material_management_api.management.commands.activate_bom_module.verify_rows', side_effect=verify
                ):
                    call_command('activate_bom_module', 'unused-snapshot', sha256=digest, stdout=StringIO())
            finally:
                connections.close_all()

        def revoke():
            try:
                revoking.set()
                with patch('material_management_api.bom.internal.validate_internal_service_request', return_value={}):
                    return internal.revoke_freeze(migration_tests.RequestFactory().post(
                        '/', json.dumps({'sourceFrozenAt': frozen_at}), content_type='application/json'
                    )).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            active = pool.submit(activate)
            try:
                self.assertTrue(verifying.wait(5))
                revoked = pool.submit(revoke)
                self.assertTrue(revoking.wait(5))
                with self.assertRaises(FutureTimeout):
                    revoked.result(timeout=0.1)
            finally:
                release.set()
            active.result(timeout=5)
            self.assertEqual(revoked.result(timeout=5), 409)
        self.assertTrue(support.bom_writes_active())

