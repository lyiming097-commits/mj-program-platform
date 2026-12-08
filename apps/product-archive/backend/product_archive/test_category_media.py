import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import JsonResponse
from django.test import Client, TestCase, override_settings

from product_identity.service_auth import InternalServiceAuthError

from . import internal_catalog, views
from .file_access import product_archive_file_root, signed_file_url
from .file_cleanup import cleanup_orphaned_archive_files, stored_file_references
from .models import ProductArchiveCategory


class CategoryMediaTests(TestCase):
    def setUp(self):
        self.temp_dir = TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        settings_override = override_settings(BASE_DIR=Path(self.temp_dir.name))
        settings_override.enable()
        self.addCleanup(settings_override.disable)
        self.client = Client(HTTP_SEC_FETCH_SITE="same-origin")
        self.client.cookies["mj_auth_token"] = "test-token"
        auth_patch = patch("product_identity.middleware.introspect_auth_token", return_value={
            "ok": True, "userId": "media-admin", "name": "Admin", "actorUserId": "media-admin",
            "isProxying": False, "canUseSystemAdmin": True,
        })
        auth_patch.start()
        self.addCleanup(auth_patch.stop)
        self.root = ProductArchiveCategory.objects.create(key="domain", name="设备", level=1)
        self.parent = ProductArchiveCategory.objects.create(key="series", name="讲台", level=2, parent=self.root)
        self.category = ProductArchiveCategory.objects.create(key="series-A", name="讲台A", level=3, parent=self.parent)
        self.url = "/api/product-archive/categories/by-key/series-A/media/"

    def upload(self, kind="file", file=None, revision=None):
        current = self.client.get(self.url).json()
        return self.client.post(self.url, {
            "kind": kind,
            "revision": revision if revision is not None else current["revision"],
            "file": file or SimpleUploadedFile("intro.pdf", b"%PDF-1.7\ncontent", content_type="application/pdf"),
        })

    def test_category_file_persists_and_catalog_exports_stable_authenticated_url(self):
        response = self.upload()
        self.assertEqual(response.status_code, 200)
        file_item = response.json()["files"][0]
        self.assertEqual(file_item["url"], f"/api/product-archive/categories/{self.category.pk}/media/files/{file_item['id']}/")
        self.assertNotIn("token=", file_item["url"])
        self.assertEqual(self.client.get(file_item["url"]).status_code, 200)
        catalog_row = next(row for row in internal_catalog._catalog_category_rows() if row["category_c"] == "讲台A")
        self.assertEqual(catalog_row["introductionFiles"], [{"name": "intro.pdf", "url": file_item["url"]}])

        self.category.refresh_from_db()
        stored = self.category.introduction_media["files"][0]["path"]
        self.assertEqual(views.product_archive_file_reference_access_allowed(None, stored), False)
        self.assertEqual(self.client.get(signed_file_url(stored)).status_code, 403)
        self.assertEqual(self.client.get(f"/api/product-archive/categories/{self.category.pk}/media/files/guess/").status_code, 404)
        self.assertNotIn(stored, cleanup_orphaned_archive_files(older_than_seconds=0, dry_run=True))
        self.assertIn(stored, stored_file_references())

        self.category.name = "讲台新版"
        self.category.save(update_fields=["name", "updated_at"])
        self.assertEqual(self.client.get(file_item["url"]).status_code, 200)
        self.assertEqual(self.client.get(self.url).json()["files"][0]["url"], file_item["url"])

        deleted = self.client.delete(self.url, data=json.dumps({
            "kind": "file", "id": file_item["id"], "revision": self.client.get(self.url).json()["revision"],
        }), content_type="application/json")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.client.get(file_item["url"]).status_code, 404)
        self.assertNotIn(stored, stored_file_references())
        self.assertEqual(product_archive_file_root().joinpath(stored).read_bytes(), b"%PDF-1.7\ncontent")

    def test_video_range_and_replacement(self):
        mp4 = b"\x00\x00\x00\x18ftypisom" + b"x" * 128
        response = self.upload("video", SimpleUploadedFile("intro.mp4", mp4, content_type="video/mp4"))
        self.assertEqual(response.status_code, 200)
        url = response.json()["video"]["url"]
        self.assertEqual(url, f"/api/product-archive/categories/{self.category.pk}/media/video/")
        self.assertEqual(self.client.get(url, HTTP_RANGE="bytes=0-11").status_code, 206)
        self.assertEqual(self.client.get(url, HTTP_RANGE="bytes=0-11")["Content-Range"], f"bytes 0-11/{len(mp4)}")
        row = next(row for row in internal_catalog._catalog_category_rows() if row["category_c"] == "讲台A")
        self.assertEqual(row["introductionVideoUrl"], url)
        self.assertEqual(self.client.delete(self.url, data=json.dumps({
            "kind": "video", "revision": response.json()["revision"],
        }), content_type="application/json").status_code, 200)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_validates_permissions_content_revision_and_category_scope(self):
        first = self.client.get(self.url).json()["revision"]
        with patch("product_archive.views.require_product_archive_permission_admin", return_value=JsonResponse({"ok": False}, status=403)):
            self.assertEqual(self.upload(revision=first).status_code, 403)
            self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.upload(file=SimpleUploadedFile("bad.pdf", b"not a pdf"), revision=first).status_code, 400)
        self.assertEqual(self.upload(revision=first).status_code, 200)
        self.assertEqual(self.upload(revision=first).status_code, 409)
        root_media = self.client.get("/api/product-archive/categories/by-key/domain/media/")
        self.assertEqual(root_media.status_code, 200)
        self.assertEqual(root_media.json()["files"], [])
        self.assertEqual(self.client.get("/api/product-archive/categories/987654/media/video/").status_code, 404)
        self.client.cookies.pop("mj_auth_token")
        self.assertEqual(self.client.get(f"/api/product-archive/categories/{self.category.pk}/media/files/guess/").status_code, 401)

    def test_tree_save_does_not_erase_category_media(self):
        response = self.upload()
        self.assertEqual(response.status_code, 200)
        views.synchronize_category_records([{"id": "domain", "name": "设备", "children": [{
            "id": "series", "name": "讲台", "children": [{"id": "series-A", "name": "新版讲台"}],
        }]}])
        self.category.refresh_from_db()
        self.assertEqual(self.category.name, "新版讲台")
        self.assertEqual(len(self.category.introduction_media["files"]), 1)

    def test_internal_category_api_lists_and_reads_media_with_service_credentials(self):
        saved_file = self.upload().json()["files"][0]
        video_bytes = b"\x00\x00\x00\x18ftypisom" + b"v" * 32
        saved_video = self.upload("video", SimpleUploadedFile("intro.mp4", video_bytes, content_type="video/mp4")).json()["video"]
        self.client.cookies.pop("mj_auth_token")
        root_url = "/api/internal/product-catalog/categories/"
        with patch("product_archive.internal_catalog.validate_internal_service_request", return_value={
            "serviceName": "maijie-mall-backend", "appId": "maijie-mall",
        }) as authorized:
            first = self.client.get(root_url, {"page": 1, "pageSize": 2}).json()
            self.assertEqual(first["total"], 3)
            self.assertEqual([item["level"] for item in first["items"]], [1, 2])
            listing = self.client.get(root_url, {"level": 3}).json()
            self.assertEqual([item["id"] for item in listing["items"]], [self.category.pk])
            self.assertEqual(listing["items"][0]["parentId"], self.parent.pk)
            self.assertEqual(listing["items"][0]["key"], self.category.key)
            detail_url = f"{root_url}{self.category.pk}/"
            detail = self.client.get(detail_url).json()["item"]
            self.assertEqual(detail["introductionVideoUrl"], saved_video["url"])
            self.assertEqual(detail["introductionFiles"][0]["url"], saved_file["url"])
            video_service_url = detail["introductionVideo"]["serviceUrl"]
            file_service_url = detail["introductionFiles"][0]["serviceUrl"]
            streamed_video = self.client.get(video_service_url, HTTP_RANGE="bytes=0-11")
            self.assertEqual(streamed_video.status_code, 206)
            self.assertEqual(b"".join(streamed_video.streaming_content), video_bytes[:12])
            streamed_file = self.client.get(file_service_url)
            self.assertEqual(streamed_file.status_code, 200)
            self.assertEqual(b"".join(streamed_file.streaming_content), b"%PDF-1.7\ncontent")
            self.assertEqual(self.client.get(f"{root_url}987654/").status_code, 404)
            self.assertEqual(self.client.get(root_url, {"level": 5}).status_code, 400)
            self.assertEqual(self.client.post(detail_url).status_code, 405)
            self.assertTrue(authorized.called)

            self.category.introduction_media = {}
            self.category.save(update_fields=["introduction_media", "updated_at"])
            self.assertEqual(self.client.get(video_service_url).status_code, 404)
            self.assertEqual(self.client.get(file_service_url).status_code, 404)

    def test_internal_category_api_rejects_unverified_service(self):
        self.client.cookies.pop("mj_auth_token")
        with patch("product_archive.internal_catalog.validate_internal_service_request", side_effect=InternalServiceAuthError(
            "rejected", 403, "INTERNAL_SERVICE_FORBIDDEN",
        )):
            for url in (
                "/api/internal/product-catalog/categories/",
                f"/api/internal/product-catalog/categories/{self.category.pk}/",
                f"/api/internal/product-catalog/categories/{self.category.pk}/media/video/",
            ):
                with self.subTest(url=url):
                    response = self.client.get(url)
                    self.assertEqual(response.status_code, 403)
                    self.assertEqual(response.json()["code"], "INTERNAL_SERVICE_FORBIDDEN")

    def upload_video(self, name="demo.mp4", **extra):
        return self.client.post(self.url, {
            "kind": "video", "revision": self.client.get(self.url).json()["revision"],
            "file": SimpleUploadedFile(name, b"\x00\x00\x00\x18ftypisom" + b"v" * 128, content_type="video/mp4"),
            **extra,
        })

    def patch_videos(self, videos, revision=None):
        return self.client.patch(self.url, data=json.dumps({
            "revision": revision or self.client.get(self.url).json()["revision"], "videos": videos,
        }), content_type="application/json")

    def test_playlist_metadata_order_catalog_and_stable_streams(self):
        for name in ["overview.mp4", "operation.mp4", "maintenance.mp4"]:
            self.assertEqual(self.upload_video(name).status_code, 200)
        original = self.client.get(self.url).json()["videos"]
        rows = [{"id": item["id"], "title": f"标题{index}", "body": "第一行\n<b>正文原文</b>"}
                for index, item in enumerate(reversed(original))]
        response = self.patch_videos(rows)
        self.assertEqual(response.status_code, 200)
        saved = response.json()["videos"]
        self.assertEqual([item["id"] for item in saved], [row["id"] for row in rows])
        self.assertEqual(saved[0]["url"], original[-1]["url"])
        self.assertEqual(saved[0]["body"], "第一行\n<b>正文原文</b>")
        exported = next(row for row in internal_catalog._catalog_category_rows() if row["category_c"] == "讲台A")
        self.assertEqual(exported["introductionVideos"], [
            {"title": item["title"], "body": item["body"], "url": item["url"]} for item in saved
        ])
        for item in original:
            self.assertEqual(self.client.get(item["url"], HTTP_RANGE="bytes=0-11").status_code, 206)
            self.assertEqual(self.client.head(item["url"])["Content-Length"], "140")
        with patch("product_archive.internal_catalog.validate_internal_service_request", return_value={"serviceName": "maijie-mall-backend"}):
            detail = self.client.get(f"/api/internal/product-catalog/categories/{self.category.pk}/").json()["item"]
            self.assertEqual(detail["introductionVideos"][0]["url"], saved[0]["url"])
            self.assertEqual(self.client.get(detail["introductionVideos"][0]["serviceUrl"], HTTP_RANGE="bytes=0-11").status_code, 206)
        self.category.refresh_from_db()
        for item in self.category.introduction_media["videos"]:
            self.assertIn(item["path"], stored_file_references())

    def test_delete_one_video_leaves_other_items_and_revokes_old_url(self):
        self.upload_video("first.mp4")
        response = self.upload_video("second.mp4")
        first, second = response.json()["videos"]
        self.assertEqual(self.client.delete(self.url, data=json.dumps({
            "kind": "video", "revision": response.json()["revision"],
        }), content_type="application/json").status_code, 400)
        self.category.refresh_from_db()
        removed_path = self.category.introduction_media["videos"][0]["path"]
        deleted = self.client.delete(self.url, data=json.dumps({
            "kind": "video", "id": first["id"], "revision": response.json()["revision"],
        }), content_type="application/json")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual([row["id"] for row in deleted.json()["videos"]], [second["id"]])
        self.assertEqual(self.client.get(first["url"]).status_code, 404)
        self.assertEqual(self.client.get(second["url"]).status_code, 200)
        self.assertNotIn(removed_path, stored_file_references())
        self.assertTrue(product_archive_file_root().joinpath(removed_path).exists())

    def test_replacement_keeps_metadata_and_order_but_revokes_old_file(self):
        self.upload_video("first.mp4")
        videos = self.upload_video("second.mp4").json()["videos"]
        self.patch_videos([{"id": row["id"], "title": "原有标题", "body": "原有正文"} for row in videos])
        replaced = self.upload_video("replacement.mp4", id=videos[0]["id"])
        self.assertEqual(replaced.status_code, 200)
        self.assertEqual(replaced.json()["videos"][0]["title"], "原有标题")
        self.assertEqual(replaced.json()["videos"][0]["body"], "原有正文")
        self.assertEqual(replaced.json()["videos"][1]["id"], videos[1]["id"])
        self.assertEqual(self.client.get(videos[0]["url"]).status_code, 404)

    def test_legacy_video_is_preserved_on_first_playlist_write(self):
        self.upload_video("legacy.mp4")
        self.category.refresh_from_db()
        original = self.category.introduction_media["videos"][0]
        self.category.introduction_media = {"video": original, "files": []}
        self.category.save(update_fields=["introduction_media", "updated_at"])
        read = self.client.get(self.url).json()
        self.assertEqual(read["videos"][0]["id"], original["id"])
        response = self.upload_video("new.mp4")
        self.assertEqual(len(response.json()["videos"]), 2)
        self.assertEqual(response.json()["videos"][0]["id"], original["id"])
        self.assertEqual(self.client.get(read["video"]["url"]).status_code, 200)

    def test_playlist_validation_revision_and_permissions(self):
        videos = self.upload_video().json()["videos"]
        row = {"id": videos[0]["id"], "title": "新标题", "body": "正文"}
        revision = self.client.get(self.url).json()["revision"]
        for invalid in [[{**row, "title": " "}], [{**row, "body": []}], [{**row, "title": "x" * 201}], [], [row, row]]:
            self.assertIn(self.patch_videos(invalid).status_code, {400, 409})
        with patch("product_archive.views.require_product_archive_permission_admin", return_value=JsonResponse({"ok": False}, status=403)):
            self.assertEqual(self.patch_videos([row]).status_code, 403)
            self.assertEqual(self.client.get(videos[0]["url"]).status_code, 200)
        self.assertEqual(self.patch_videos([row], revision).status_code, 200)
        self.assertEqual(self.patch_videos([row], revision).status_code, 409)
        self.client.cookies.pop("mj_auth_token")
        self.assertEqual(self.client.get(videos[0]["url"]).status_code, 401)

    def test_playlist_limit_and_unknown_video(self):
        videos = self.upload_video().json()["videos"]
        self.assertEqual(self.upload_video(id="nonexistent").status_code, 404)
        self.assertEqual(self.client.get(videos[0]["url"].replace(videos[0]["id"], "unknown")).status_code, 404)
        self.category.refresh_from_db()
        item = self.category.introduction_media["videos"][0]
        self.category.introduction_media["videos"] = [
            {**item, "id": f"{index:032x}", "path": f"category_media/{self.category.pk}/{index:032x}.mp4"}
            for index in range(12)
        ]
        self.category.save(update_fields=["introduction_media", "updated_at"])
        self.assertEqual(self.upload_video().status_code, 400)
