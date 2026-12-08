"""Domain-scoped uploads must not remove another module's referenced files."""
import json
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone

from .domains.api import dispatch
from .domains.context import current_domain, storage_scope
from .file_access import product_archive_file_root
from .file_cleanup import cleanup_orphaned_archive_files, stored_file_references
from .models import ProductArchiveCategory as Category, ProductArchiveCertificate as Certificate, ProductArchiveProduct as Product
from .test_support import AdminRequestFactory


@skipUnless(connection.vendor == 'postgresql', 'Uses physically isolated module schemas')
class DomainFileCleanupTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        settings = override_settings(BASE_DIR=Path(directory.name))
        settings.enable()
        self.addCleanup(settings.disable)
        self.keep_paths = set()
        for slug, name in [('self-equipment', '自制设备'), ('self-furniture', '自制家具')]:
            with storage_scope(slug):
                image = f'product_images/{slug}.png'
                video = f'product_videos/{slug}.mp4'
                Product.objects.create(name='附件引用产品', product_domain=name,
                                       deleted_at=timezone.now() if slug == 'self-furniture' else None,
                                       payload={'imageData': self.url(image), 'introductionVideo': {'url': self.url(video)}})
                root = Category.objects.get(parent__isnull=True)
                category_video = f'category_media/{root.pk}/{"a" * 32}.mp4'
                category_file = f'category_media/{root.pk}/{"b" * 32}.pdf'
                root.introduction_media = {'videos': [{'id': 'a' * 32, 'path': category_video}],
                                           'files': [{'id': 'b' * 32, 'path': category_file}]}
                root.save(update_fields=['introduction_media'])
                self.keep_paths.update([image, video, category_video, category_file])
        shared_preview = 'certificate_attachments/shared-preview.pdf'
        shared_payload = 'certificate_attachments/shared-payload.pdf'
        # An unbound certificate is now owned by the product domain in which
        # it is created; the legacy public view rejects ambiguous unbound
        # writes after the certificate split.
        with storage_scope('self-equipment'):
            Certificate.objects.create(code='SHARED-CLEANUP', name='共享资料', preview_url=self.url(shared_preview),
                                       payload={'previewUrl': self.url(shared_payload)})
        self.keep_paths.update([shared_preview, shared_payload])
        self.orphan = 'product_videos/unused.mp4'
        old_time = time.time() - 48 * 60 * 60
        for relative_path in self.keep_paths | {self.orphan}:
            path = product_archive_file_root() / relative_path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(relative_path.encode())
            os.utime(path, (old_time, old_time))

    @staticmethod
    def url(path):
        return '/files/product_archive/' + path

    def test_cleanup_reads_all_domains_and_shared_materials_then_restores_the_callers_scope(self):
        with storage_scope('self-equipment'):
            with connection.cursor() as cursor:
                cursor.execute('SHOW search_path')
                before_path = cursor.fetchone()[0]
            self.assertTrue(self.keep_paths.issubset(stored_file_references()))
            self.assertEqual(current_domain(), 'self-equipment')
            with connection.cursor() as cursor:
                cursor.execute('SHOW search_path')
                self.assertEqual(cursor.fetchone()[0], before_path)
            self.assertEqual(cleanup_orphaned_archive_files(dry_run=True), [self.orphan])
            self.assertTrue((product_archive_file_root() / self.orphan).exists())
            self.assertEqual(cleanup_orphaned_archive_files(), [self.orphan])
        self.assertFalse((product_archive_file_root() / self.orphan).exists())
        for path in self.keep_paths:
            self.assertEqual((product_archive_file_root() / path).read_bytes(), path.encode())

    def test_upload_cleanup_keeps_other_domain_recycled_products_and_category_media(self):
        uploaded = SimpleUploadedFile('intro.mp4', b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 80, content_type='video/mp4')
        request = AdminRequestFactory().post('/api/product-archive/domains/self-equipment/files/upload/',
                                             {'kind': 'product-video', 'file': uploaded})

        response = dispatch(request, 'self-equipment', 'files/upload/')

        self.assertEqual(response.status_code, 201, response.content[:1000])
        data = json.loads(response.content)
        self.assertTrue((product_archive_file_root() / data['item']['relativePath']).exists())
        self.assertFalse((product_archive_file_root() / self.orphan).exists())
        for path in self.keep_paths:
            self.assertEqual((product_archive_file_root() / path).read_bytes(), path.encode())
