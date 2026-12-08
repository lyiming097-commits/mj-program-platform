"""Media authorization must be fresh when the write transaction begins."""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection, connections
from django.test import SimpleTestCase, TestCase, override_settings

from . import category_media, views
from .file_access import product_archive_file_root
from .domains.context import storage_scope
from .models import ProductArchiveCategory as Category, ProductArchiveFieldPermissionGroup as Group
from .test_support import AdminRequestFactory, set_business_identity


class MediaWriteAuthorizationTests(TestCase):
    def setUp(self):
        scope = storage_scope('self-equipment') if connection.vendor == 'postgresql' else nullcontext()
        scope.__enter__()
        self.addCleanup(scope.__exit__, None, None, None)

    def test_revoked_admin_cannot_upload_edit_or_delete_using_cached_permission(self):
        root = Category.objects.filter(parent__isnull=True).first()
        category = Category.objects.create(key='MEDIA-AUDIT', name='分类', level=root.level + 1 if root else 1, parent=root)
        video_id = 'a' * 32
        original = {'videos': [{'id': video_id, 'path': f'category_media/{category.pk}/{video_id}.mp4', 'title': '保留视频'}]}
        category.introduction_media = original
        category.save()
        group = Group.objects.create(name='系统管理员', scopes={'employees': [{'id': 'media-admin'}]})
        factory = AdminRequestFactory()
        real_check = views.require_product_archive_permission_admin
        with TemporaryDirectory() as directory, override_settings(BASE_DIR=Path(directory)), patch.object(
                views, 'get_auth_organization_snapshot', return_value=([], [], 1)):
            for method in ['POST', 'PATCH', 'DELETE']:
                with self.subTest(method=method):
                    category.introduction_media = original; category.save()
                    group.scopes = {'employees': [{'id': 'media-admin'}]}; group.save()
                    if method == 'POST':
                        request = factory.post('/', {'kind': 'video', 'revision': category.updated_at.isoformat(),
                            'file': SimpleUploadedFile('intro.mp4', b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 80, content_type='video/mp4')})
                    else:
                        request = factory.generic(method, '/', data=json.dumps({'kind': 'video', 'id': video_id,
                            'revision': category.updated_at.isoformat(), 'videos': [{'id': video_id, 'title': '已撤权修改', 'body': ''}]}), content_type='application/json')
                    set_business_identity(request, 'media-admin')
                    checks = []
                    def revoke_after_initial_check(req):
                        denied = real_check(req)
                        checks.append(denied is None)
                        if len(checks) == 1:
                            self.assertIsNone(denied)
                            group.scopes = {}; group.save()
                        return denied
                    with patch.object(views, 'require_product_archive_permission_admin', side_effect=revoke_after_initial_check):
                        response = category_media.category_media(request, category.pk)
                    self.assertEqual(response.status_code, 403)
                    category.refresh_from_db()
                    self.assertEqual(category.introduction_media, original)
                    self.assertFalse(any(product_archive_file_root().rglob('*.mp4')))


@skipUnless(connection.vendor == 'postgresql', 'Requires PostgreSQL row locks')
class MediaDatabaseAuthorizationTests(SimpleTestCase):
    # The public ORM relations are union views, so Django's table-only flush
    # cannot reset this schema layout. Commit this fixture for the second
    # connection, then remove only the rows this test creates.
    databases = {'default'}

    def test_permission_revoked_while_media_writer_waits_is_checked_after_commit(self):
        def cleanup():
            with storage_scope('self-equipment'):
                Category.objects.filter(key='MEDIA-WAIT').delete()
                Group.objects.filter(pk=group.pk).delete()

        with storage_scope('self-equipment'):
            root = Category.objects.filter(parent__isnull=True).first()
            category = Category.objects.create(key='MEDIA-WAIT', name='等待撤权分类',
                level=root.level + 1 if root else 1, parent=root)
            video_id = 'b' * 32
            original = {'videos': [{'id': video_id, 'path': f'category_media/{category.pk}/{video_id}.mp4', 'title': '原视频'}]}
            category.introduction_media = original
            category.save()
            group = Group.objects.create(name='系统管理员', scopes={'employees': [{'id': 'waiting-admin'}]})
            views.configuration_revision_value(views.PRODUCT_CATEGORY_CONFIGURATION_KEY)
            views.configuration_revision_value(views.PRODUCT_PERMISSION_CONFIGURATION_KEY)
        self.addCleanup(cleanup)
        checked = threading.Event()
        writer_pid = []
        initial_permissions = []
        real_check = views.require_product_archive_permission_admin

        def observed_check(request):
            result = real_check(request)
            initial_permissions.append(result is None)
            checked.set()
            return result

        def write_media():
            try:
                with storage_scope('self-equipment'):
                    with connection.cursor() as cursor:
                        cursor.execute("SET LOCAL lock_timeout = '8s'")
                        cursor.execute('SELECT pg_backend_pid()')
                        writer_pid.append(cursor.fetchone()[0])
                    request = set_business_identity(AdminRequestFactory().patch('/', data=json.dumps({
                        'revision': category.updated_at.isoformat(),
                        'videos': [{'id': video_id, 'title': '撤权后修改', 'body': ''}],
                    }), content_type='application/json'), 'waiting-admin')
                    return category_media.category_media(request, category.pk).status_code
            finally:
                connections.close_all()

        with patch.object(views, 'get_auth_organization_snapshot', return_value=([], [], 1)), patch.object(
                views, 'require_product_archive_permission_admin', side_effect=observed_check), ThreadPoolExecutor(max_workers=1) as pool:
            with storage_scope('self-equipment'):
                views.lock_configuration_state(views.PRODUCT_PERMISSION_CONFIGURATION_KEY)
                pending = pool.submit(write_media)
                self.assertTrue(checked.wait(5), 'media writer must perform its initial permission check')
                self.assertEqual(initial_permissions, [True])
                deadline = time.monotonic() + 5
                blocked = False
                while time.monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute('SELECT EXISTS (SELECT 1 FROM pg_locks WHERE pid = %s AND NOT granted)', writer_pid)
                        blocked = cursor.fetchone()[0]
                    if blocked or pending.done():
                        break
                    time.sleep(.02)
                self.assertTrue(blocked, 'media writer must wait for the permission transaction')
                group.scopes = {}
                group.save(update_fields=['scopes'])
            self.assertEqual(pending.result(timeout=10), 403)
        self.assertEqual(initial_permissions, [True, False])
        with storage_scope('self-equipment'):
            category.refresh_from_db()
            self.assertEqual(category.introduction_media, original)
