from __future__ import annotations

import json
import io
import zipfile
from datetime import date, datetime, timedelta
from threading import Event, Thread
from unittest import skipUnless
from unittest.mock import MagicMock, patch

from django.core.management import call_command
from django.db import close_old_connections, connection
from django.http import JsonResponse
from django.test import RequestFactory, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from . import attachment_text, content_fetch, lecai, org_client, permissions, views
from .models import (
    AppConfigurationRevision,
    AppExampleHistory,
    AppExampleRecord,
    AppPermissionRule,
    ProcurementAnnouncement,
    ProcurementSourceGroup,
)
from .org_client import AuthOrgClientError, AuthOrgRevisionChanged
from .platform import SameOriginWriteMiddleware


class AppPlatformTests(TestCase):
    def test_health_endpoints_are_public(self):
        for path in (
            "/api/health/",
            "/api/health/live",
            "/api/health/ready",
            "/api/procurement-intelligence/health/",
            "/api/procurement-intelligence/health/live",
            "/api/procurement-intelligence/health/ready",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.json()["ok"])

    def test_readiness_reports_database_failure(self):
        for path in ("/api/health/ready", "/api/procurement-intelligence/health/ready"):
            with self.subTest(path=path):
                with patch(
                    "procurement_intelligence_api.views.connection.cursor",
                    side_effect=RuntimeError("database unavailable"),
                ):
                    response = self.client.get(path)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json()["code"], "DATABASE_UNAVAILABLE")

    def test_app_health_public_paths_are_exact(self):
        response = self.client.get("/api/procurement-intelligence/health/ready/extra")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "MISSING_AUTH_TOKEN")

    def test_example_table_requires_login(self):
        response = self.client.get("/api/procurement-intelligence/examples/table")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "MISSING_AUTH_TOKEN")

    def test_cross_origin_write_is_blocked(self):
        middleware = SameOriginWriteMiddleware(lambda _request: JsonResponse({"ok": True}))
        request = RequestFactory().post(
            "/api/procurement-intelligence/session/",
            HTTP_HOST="platform.example.test",
            HTTP_ORIGIN="https://other.example.test",
            HTTP_SEC_FETCH_SITE="cross-site",
        )
        response = middleware(request)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(json.loads(response.content)["code"], "CROSS_ORIGIN_WRITE_BLOCKED")

    def test_matching_local_origin_is_allowed(self):
        middleware = SameOriginWriteMiddleware(lambda _request: JsonResponse({"ok": True}))
        request = RequestFactory().post(
            "/api/procurement-intelligence/source-groups",
            HTTP_HOST="localhost:8000",
            HTTP_ORIGIN="http://localhost:8000",
            HTTP_SEC_FETCH_SITE="same-origin",
        )
        response = middleware(request)
        self.assertEqual(response.status_code, 200)

    @override_settings(
        ALLOWED_HOSTS=["testserver", "oa.hzmaijie.com"],
        CSRF_TRUSTED_ORIGINS=["https://oa.hzmaijie.com"],
    )
    def test_public_https_origin_is_allowed_behind_http_gateway(self):
        middleware = SameOriginWriteMiddleware(lambda _request: JsonResponse({"ok": True}))
        request = RequestFactory().post(
            "/api/procurement-intelligence/source-groups",
            HTTP_HOST="oa.hzmaijie.com",
            HTTP_ORIGIN="https://oa.hzmaijie.com",
            HTTP_SEC_FETCH_SITE="same-origin",
        )
        response = middleware(request)
        self.assertEqual(response.status_code, 200)


class LecaiContentTests(TestCase):
    def test_normalize_text_preserves_block_boundaries_and_removes_scripts(self):
        value = "<p>采购&nbsp;<strong>正文</strong></p><script>ignore()</script><div>第二行</div>"
        self.assertEqual(lecai.normalize_text(value), "采购 正文\n第二行")

    def test_flatten_item_uses_longest_available_body(self):
        summary = lecai.flatten_item({
            "announcementTitle": "测试公告",
            "annContentHighLight": "关键词片段",
            "content": "列表返回的较长正文摘要",
        }, {"name": "学校"})
        self.assertEqual(summary["content"], "列表返回的较长正文摘要")
        self.assertFalse(summary["_content_is_full"])

        detail = lecai.flatten_item({
            "announcementTitle": "测试公告",
            "content": "详情正文",
            "wxContent": "详情接口返回的完整公告正文",
        }, {"name": "学校"}, content_is_full=True)
        self.assertEqual(detail["content"], "详情接口返回的完整公告正文")
        self.assertTrue(detail["_content_is_full"])

    def test_private_font_content_is_decoded_before_normalization(self):
        encoded = "\uf18b购\uf204\uf4fb\uf509：欧\uf8ad\uf29a\uf084\uf14e\uf18b购\uf5d6\uf8b4"
        self.assertEqual(lecai.clean_value(encoded), "采购商名称：欧冶工业品采购组织")

    def test_verified_private_font_corrections_are_applied(self):
        encoded = (
            "\uf2d7况 系\uf1ac 技\uf067 医\uf0a3 \uf801审 安\uf105 无\uf5b4 "
            "\uf67d钢 说\uf51f \uf517宝武 损\uf811 \uf34f照 \uf34f据 \uf34c须 "
            "\uf110付 \uf6f3提供 车\uf4d9 机\uf88a 防\uf88b"
        )
        self.assertEqual(
            lecai.clean_value(encoded),
            "情况 系统 技术 医院 评审 安全 无法 太钢 说明 由宝武 损坏 "
            "依照 依据 必须 支付 未提供 车辆 机构 防护",
        )

    def test_unresolved_private_font_content_is_preserved_but_not_complete(self):
        encoded = "采购\ue001公告"
        flattened = lecai.flatten_item({
            "announcementTitle": "测试公告",
            "content": encoded,
        }, {"name": "学校"}, content_is_full=True)
        self.assertEqual(flattened["content"], encoded)
        self.assertTrue(flattened["_content_has_unresolved_private_chars"])
        self.assertFalse(flattened["_content_is_full"])
        self.assertEqual(flattened["_source_content_raw"], encoded)

    def test_build_item_marks_detail_content_complete(self):
        from .management.commands.sync_lecai_procurement import _build_item

        now = timezone.now()
        item = _build_item({
            "announcementId": "detail-1",
            "announcementTitle": "完整正文测试",
            "firstAnnTypeName": "采购公告",
            "content": "完整正文",
            "_content_is_full": True,
        }, now)
        self.assertIsNotNone(item)
        self.assertTrue(item.content_is_full)
        self.assertEqual(item.content, "完整正文")
        self.assertEqual(item.content_fetched_at, now)

    def test_build_item_does_not_store_list_preview_as_body(self):
        from .management.commands.sync_lecai_procurement import _build_item

        item = _build_item({
            "announcementId": "preview-1",
            "announcementTitle": "列表内容测试",
            "firstAnnTypeName": "采购公告",
            "content": "列表接口返回的内容片段",
        }, timezone.now())
        self.assertIsNotNone(item)
        self.assertEqual(item.content, "")
        self.assertFalse(item.content_is_full)

    def test_build_item_rejects_unresolved_private_font_content(self):
        from .management.commands.sync_lecai_procurement import _build_item

        item = _build_item({
            "announcementId": "detail-private-font",
            "announcementTitle": "未解码正文测试",
            "firstAnnTypeName": "采购公告",
            "content": "采购\ue001公告",
            "_source_content_raw": "采购\ue001公告",
            "_content_is_full": True,
        }, timezone.now())
        self.assertIsNotNone(item)
        self.assertFalse(item.content_is_full)
        self.assertIsNone(item.content_fetched_at)
        self.assertEqual(item.source_content_raw, "采购\ue001公告")

    def test_announcement_id_collapses_repeated_bid_prefixes(self):
        from .management.commands.sync_lecai_procurement import _announcement_id

        self.assertEqual(
            _announcement_id({"announcementId": "BIDBIDBID1101000036200750"}),
            "BID1101000036200750",
        )

    def test_announcement_id_hashes_pathologically_long_source_id(self):
        from .management.commands.sync_lecai_procurement import _announcement_id

        announcement_id = _announcement_id({"announcementId": "x" * 200})

        self.assertTrue(announcement_id.startswith("lecai_"))
        self.assertLessEqual(len(announcement_id), 128)

    def test_build_item_bounds_short_database_fields(self):
        from .management.commands.sync_lecai_procurement import _build_item

        item = _build_item({
            "announcementId": "bounded-fields",
            "announcementTitle": "超长字段测试",
            "firstAnnTypeName": "采购公告",
            "projectCode": "P" * 200,
            "purchaseWayName": "W" * 200,
            "secondAnnTypeName": "S" * 100,
            "provinceFlagName": "省" * 200,
            "cityFlagName": "市" * 200,
        }, timezone.now())

        self.assertEqual(len(item.project_code), 128)
        self.assertEqual(len(item.purchase_way_name), 128)
        self.assertEqual(len(item.second_ann_type_name), 64)
        self.assertEqual(len(item.province_name), 128)
        self.assertEqual(len(item.city_name), 128)

    def test_list_sync_relogs_only_after_auth_expiry(self):
        from .management.commands.sync_lecai_procurement import _subscription_items_with_auth_retry

        client = MagicMock()
        client.subscription_items.side_effect = [
            lecai.LecaiError("/api/list: 未登录"),
            {"data": []},
        ]

        payload, did_relogin = _subscription_items_with_auth_retry(
            client,
            lecai.Credentials("user", "password"),
            {"curPage": 3},
        )

        self.assertEqual(payload, {"data": []})
        self.assertTrue(did_relogin)
        client.login.assert_called_once_with(lecai.Credentials("user", "password"))
        self.assertEqual(client.subscription_items.call_count, 2)

    def test_list_resync_preserves_partial_content_for_later_backfill(self):
        from .management.commands.sync_lecai_procurement import _restore_existing_content

        item = ProcurementAnnouncement(announcement_id="partial-1")
        restored_full = _restore_existing_content(
            item,
            ("已经抓取到的部分正文", None, "原始正文", False),
        )

        self.assertFalse(restored_full)
        self.assertEqual(item.content, "已经抓取到的部分正文")
        self.assertEqual(item.source_content_raw, "原始正文")
        self.assertFalse(item.content_is_full)

    def test_content_backfill_persists_each_result_immediately(self):
        from .management.commands.backfill_procurement_content import _persist_content_result

        item = ProcurementAnnouncement.objects.create(
            announcement_id="incremental-content-1",
            title="逐条保存测试",
        )
        _persist_content_result(
            item,
            raw_content="乐采原始内容",
            content="已经抓取到的正文",
            content_complete=True,
        )

        item.refresh_from_db()
        self.assertEqual(item.source_content_raw, "乐采原始内容")
        self.assertEqual(item.content, "已经抓取到的正文")
        self.assertTrue(item.content_is_full)
        self.assertIsNotNone(item.content_fetched_at)

    def test_random_content_backfill_delay_stays_within_bounds(self):
        from .management.commands.backfill_procurement_content import _random_sleep_seconds

        with patch(
            "procurement_intelligence_api.management.commands.backfill_procurement_content.random.uniform",
            return_value=17.5,
        ) as uniform:
            self.assertEqual(_random_sleep_seconds(10, 30), 17.5)
        uniform.assert_called_once_with(10, 30)

    def test_scheduled_content_backfill_stops_after_beijing_date_changes(self):
        from .management.commands.backfill_procurement_content import _local_date_changed

        current_timezone = timezone.get_current_timezone()
        same_day = timezone.make_aware(datetime(2026, 9, 2, 23, 59, 59), current_timezone)
        next_day = timezone.make_aware(datetime(2026, 9, 3, 0, 0, 1), current_timezone)

        self.assertFalse(_local_date_changed(date(2026, 9, 2), same_day))
        self.assertTrue(_local_date_changed(date(2026, 9, 2), next_day))

    def test_content_backfill_relogs_only_after_auth_expiry(self):
        from .management.commands.backfill_procurement_content import _fetch_detail_with_auth_retry

        detail_browser = MagicMock()
        detail_browser.announcement_detail.side_effect = [
            lecai.LecaiError("/api/detail: 未登录"),
            {"content": "重新登录后取得正文"},
        ]

        detail, did_relogin = _fetch_detail_with_auth_retry(detail_browser, "announcement-1")

        self.assertEqual(detail["content"], "重新登录后取得正文")
        self.assertTrue(did_relogin)
        detail_browser.relogin.assert_called_once_with()
        self.assertEqual(detail_browser.announcement_detail.call_count, 2)

    def test_content_backfill_does_not_relog_for_normal_fetch_failure(self):
        from .management.commands.backfill_procurement_content import _fetch_detail_with_auth_retry

        detail_browser = MagicMock()
        detail_browser.announcement_detail.side_effect = lecai.LecaiError("乐采详情没有返回正文")

        with self.assertRaises(lecai.LecaiError):
            _fetch_detail_with_auth_retry(detail_browser, "announcement-2")
        detail_browser.relogin.assert_not_called()

    def test_content_backfill_marks_session_unavailable_when_relogin_fails(self):
        from .management.commands.backfill_procurement_content import (
            LecaiDetailSessionUnavailable,
            _fetch_detail_with_auth_retry,
        )

        detail_browser = MagicMock()
        detail_browser.announcement_detail.side_effect = lecai.LecaiError("未登录")
        detail_browser.relogin.side_effect = lecai.LecaiError("登录接口超时")

        with self.assertRaises(LecaiDetailSessionUnavailable):
            _fetch_detail_with_auth_retry(detail_browser, "announcement-3")
        detail_browser.relogin.assert_called_once_with()
        detail_browser.announcement_detail.assert_called_once_with("announcement-3")

    def test_released_date_filter_uses_beijing_calendar_date(self):
        from .management.commands.sync_lecai_procurement import (
            _datetime_or_none,
            _released_date_decision,
            _target_released_date,
        )

        target = _target_released_date("2026-08-05")
        self.assertEqual(target, date(2026, 8, 5))
        self.assertEqual(
            _released_date_decision(_datetime_or_none("2026-08-05 23:59:59"), target),
            (True, False),
        )
        self.assertEqual(
            _released_date_decision(_datetime_or_none("2026-08-04 23:59:59"), target),
            (False, True),
        )
        with self.assertRaises(ValueError):
            _target_released_date("2026/08/05")

    def test_source_content_requires_minimum_length_and_decoded_text(self):
        html = "<html><body><article><h1>采购公告</h1><p>" + ("完整正文内容。" * 80) + "</p></article></body></html>"
        content = content_fetch.extract_source_text(html, "https://example.com/notice")
        self.assertTrue(content_fetch.is_complete_source_content(content))
        self.assertFalse(content_fetch.is_complete_source_content("平台操作提示。" * 40))
        self.assertFalse(content_fetch.is_complete_source_content("内容太短"))
        self.assertFalse(content_fetch.is_complete_source_content("采购\ue001正文" * 200))

    def test_source_content_rejects_javascript_instead_of_treating_length_as_body(self):
        script = """
        (function () {
          var arr = location.href.split("?");
          var scriptEle = document.createElement("script");
          document.write("loading");
          console.log(arr);
        })();
        """ * 10
        self.assertFalse(content_fetch.is_complete_source_content(script))

    def test_xizang_source_uses_project_detail_api(self):
        title = "拉萨市森林防火项目中标结果公告"
        body = "<p>项目编号：GZFCG2026-34738</p><p>" + ("真实公告正文。" * 100) + "</p>"
        page = "<script>var pc = 'GZFCG2026-34738';</script>"
        fetcher = content_fetch.PublicSourceFetcher()
        response = {
            "code": 200,
            "data": {
                "listData": [{
                    "title": title,
                    "publishTime": "2026-08-11 18:29:23",
                    "txt": body,
                }],
            },
        }
        with patch.object(fetcher, "_post_public_json", return_value=response) as post:
            result = fetcher._fetch_xizang(
                "https://ggzy.xizang.gov.cn/jyxxzcgs/1333027.jhtml",
                title,
                page,
            )
        self.assertIn("真实公告正文", result.content)
        post.assert_called_once_with(
            "https://ggzy.xizang.gov.cn/personalitySearch/initDetailbyProjectCode",
            {"projectCode": "GZFCG2026-34738", "path": "jyxxzcgs", "sId": 22},
        )

    def test_source_url_repairs_notice_parameter_corrupted_by_html_unescape(self):
        self.assertEqual(
            content_fetch.repair_source_url(
                "https://example.com/detail?schemeId=1¬iceId=2&amp;noticeType=1"
            ),
            "https://example.com/detail?schemeId=1&noticeId=2&noticeType=1",
        )

    def test_multiple_lecai_source_urls_are_split_and_deduplicated(self):
        primary = "https://example.com/notice/1"
        secondary = "https://example.org/notice/1"
        self.assertEqual(
            content_fetch.extract_source_urls(
                primary,
                f"{primary},{secondary}",
                json.dumps([secondary]),
            ),
            [primary, secondary],
        )

    def test_source_page_attachment_links_are_extracted(self):
        document = """
        <html><body>
          <a href="/files/notice.pdf">采购文件</a>
          <a href="https://files.example.test/statement.pdf">声明函</a>
          <a href="https://source.example.test/original.html">原文链接地址</a>
          <a href="javascript:void(0)">忽略</a>
        </body></html>
        """
        attachments = content_fetch.extract_source_attachments(
            document,
            "https://www.example.test/notices/1",
        )
        self.assertEqual(
            [(item.name, item.url) for item in attachments],
            [
                ("采购文件", "https://www.example.test/files/notice.pdf"),
                ("声明函", "https://files.example.test/statement.pdf"),
            ],
        )

    def test_liaoning_source_uses_exact_title_and_resolves_attachment(self):
        title = "大连交通大学2026年数据库采购项目（002包）单一来源公示"
        body = "<p>" + ("完整公告正文。" * 100) + "</p>"
        document = body + """
        <a href="javascript:void(0)"
           onclick="downloadFile('/download.do?method=getFile&amp;fileName=files/proof.pdf&amp;orginFileName=论证材料.pdf')">
          论证材料.pdf
        </a>
        """
        fetcher = content_fetch.PublicSourceFetcher()
        responses = [
            {
                "data": {
                    "data": [
                        {
                            "title": title + "（其他）",
                            "infoTypeCode": "1008",
                            "contentExt": "错误正文",
                        },
                        {
                            "title": title,
                            "infoTypeCode": "1008",
                            "releaseDate": "2026-08-04",
                            "contentExt": document,
                        },
                    ],
                },
            },
            {"data": "https://files.example.test/proof.pdf?token=1"},
        ]
        with patch(
            "procurement_intelligence_api.content_fetch.validate_public_url",
            side_effect=lambda value: value,
        ), patch.object(fetcher, "_post_public_json", side_effect=responses):
            result = fetcher._fetch_liaoning(
                "http://www.ccgp-liaoning.gov.cn/portalDetails?infoId=old&infoTypeCode=1008",
                title,
            )
        self.assertIn("完整公告正文", result.content)
        self.assertEqual(len(result.attachments), 1)
        self.assertEqual(result.attachments[0].name, "论证材料.pdf")
        self.assertEqual(
            result.attachments[0].url,
            "https://files.example.test/proof.pdf?token=1",
        )

    def test_attachment_references_are_parsed_and_deduplicated(self):
        detail = {
            "fileUrlInfoList": [{
                "urlName": "需求公示.pdf",
                "url": "https://files.example.test/notice.pdf",
            }],
            "fileUrl": json.dumps([{
                "urlName": "重复附件.pdf",
                "bidUrl": "https://files.example.test/notice.pdf",
            }]),
        }
        references = attachment_text.extract_attachment_references(detail)
        self.assertEqual(len(references), 1)
        self.assertEqual(references[0].name, "需求公示.pdf")

    def test_docx_attachment_text_is_extracted(self):
        document = attachment_text.Document()
        document.add_paragraph("无人机足球竞赛系统")
        output = io.BytesIO()
        document.save(output)
        result = attachment_text.extract_document_text("需求.docx", output.getvalue())
        self.assertTrue(result.complete)
        self.assertIn("无人机足球竞赛系统", result.text)

    def test_pdf_checkbox_private_glyphs_are_normalized(self):
        result = attachment_text._bounded_result("\uf0fe不组织 \uf0a8组织", [])
        self.assertTrue(result.complete)
        self.assertEqual(result.text, "☑不组织 ☐组织")

    def test_zip_attachment_extracts_text_and_rejects_unsafe_paths(self):
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            archive.writestr("需求/设备清单.txt", "无人机实训设备清单")
        result = attachment_text.extract_document_text("附件.zip", output.getvalue())
        self.assertTrue(result.complete)
        self.assertIn("无人机实训设备清单", result.text)

        unsafe = io.BytesIO()
        with zipfile.ZipFile(unsafe, "w") as archive:
            archive.writestr("../越界.txt", "不应读取")
        result = attachment_text.extract_document_text("附件.zip", unsafe.getvalue())
        self.assertFalse(result.complete)
        self.assertIn("不安全", result.errors[0])

    def test_failed_attachment_is_reported_in_merged_body(self):
        detail = {"fileUrlInfoList": [{
            "urlName": "未知格式.bin",
            "url": "https://files.example.test/unknown.bin",
        }]}
        with patch(
            "procurement_intelligence_api.attachment_text.download_public_bytes",
            return_value=(b"\x00\x01\x02", "https://files.example.test/unknown.bin", "application/octet-stream"),
        ):
            merged, complete, count, errors = attachment_text.append_attachment_text(
                "网页正文",
                detail,
                attachment_text.AttachmentTextFetcher(),
            )
        self.assertFalse(complete)
        self.assertEqual(count, 1)
        self.assertTrue(errors)
        self.assertIn("附件正文：未知格式.bin", merged)
        self.assertIn("附件文本提取失败", merged)


class ScheduledContentBackfillTests(TransactionTestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.browser = MagicMock()
        credentials = patch.object(lecai, "read_credentials", return_value=lecai.Credentials("user", "pass"))
        detail_browser = patch.object(lecai, "LecaiDetailBrowser")
        self.addCleanup(credentials.stop)
        self.addCleanup(detail_browser.stop)
        credentials.start()
        detail_browser.start().return_value.__enter__.return_value = self.browser

    def run_batch(self, day, limit, **kwargs):
        output = io.StringIO()
        errors = io.StringIO()
        call_command(
            "backfill_procurement_content", empty_only=True, scheduled_date=day,
            limit=limit, sleep=0, stdout=output, stderr=errors, **kwargs,
        )
        return output.getvalue()

    def test_batches_resume_and_retry_empty_failures_on_a_later_day(self):
        now = timezone.now()
        failed = ProcurementAnnouncement.objects.create(announcement_id="failed", released_time=now)
        pending = ProcurementAnnouncement.objects.create(
            announcement_id="pending", released_time=now - timedelta(days=1),
        )
        ProcurementAnnouncement.objects.create(announcement_id="saved", released_time=now, content="已有正文")
        self.browser.announcement_detail.side_effect = [
            lecai.LecaiError("获取失败"), {"content": "本批保存的公告正文"}, {"content": "重试成功的公告正文"},
        ]

        self.assertIn("正文补全批次状态 more", self.run_batch(self.today, 1))
        failed.refresh_from_db()
        self.assertEqual(failed.content_backfill_attempted_on, self.today)
        self.assertEqual(failed.content, "")
        self.assertIn("正文补全批次状态 done", self.run_batch(self.today, 3))
        pending.refresh_from_db()
        self.assertEqual(pending.content, "本批保存的公告正文")
        self.assertEqual(pending.content_backfill_attempted_on, self.today)

        next_day = self.today + timedelta(days=1)
        with patch.object(timezone, "localdate", return_value=next_day):
            self.assertIn("正文补全批次状态 done", self.run_batch(next_day, 3))
        self.assertEqual(
            [args.args[0] for args in self.browser.announcement_detail.call_args_list],
            ["failed", "pending", "failed"],
        )
        failed.refresh_from_db()
        self.assertEqual(failed.content, "重试成功的公告正文")
        self.assertEqual(failed.content_backfill_attempted_on, next_day)

    def test_date_change_keeps_unprocessed_rows_eligible(self):
        first = ProcurementAnnouncement.objects.create(announcement_id="first")
        second = ProcurementAnnouncement.objects.create(announcement_id="second")
        self.browser.announcement_detail.return_value = {"content": "跨日之前保存的公告正文"}
        next_day = self.today + timedelta(days=1)

        with patch.object(timezone, "localdate", side_effect=[self.today, self.today, next_day]):
            self.assertIn("正文补全批次状态 done", self.run_batch(self.today, 2))
        self.browser.announcement_detail.assert_called_once_with("first")
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.content_backfill_attempted_on, self.today)
        self.assertEqual(second.content_backfill_attempted_on, date.min)

    def test_scheduled_batch_preserves_body_written_during_fetch(self):
        item = ProcurementAnnouncement.objects.create(announcement_id="pending")

        def save_body_elsewhere(announcement_id):
            ProcurementAnnouncement.objects.filter(announcement_id=announcement_id).update(content="其他任务已写入正文")
            return {"content": "定时任务获取到的正文"}

        self.browser.announcement_detail.side_effect = save_body_elsewhere
        self.assertIn("正文补全批次状态 done", self.run_batch(self.today, 2))
        item.refresh_from_db()
        self.assertEqual(item.content, "其他任务已写入正文")
        self.assertEqual(item.content_backfill_attempted_on, date.min)


class AppExampleTableTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        AppExampleRecord.objects.all().delete()
        AppExampleRecord.objects.bulk_create([
            AppExampleRecord(
                searchable_choice="华东区域",
                single_choice="启用",
                search_text="重点客户跟进",
                date_field=date(2026, 7, 21),
                multi_choices=["重点", "待跟进"],
            ),
            AppExampleRecord(
                searchable_choice="华南区域",
                single_choice="草稿",
                search_text="渠道资料整理",
                date_field=date(2026, 7, 22),
                multi_choices=["普通", "进行中"],
            ),
            AppExampleRecord(
                searchable_choice="华东区域",
                single_choice="启用",
                search_text="合同资料复核",
                date_field=date(2026, 7, 23),
                multi_choices=["重点", "已完成"],
            ),
            AppExampleRecord(
                searchable_choice="华北区域",
                single_choice="停用",
                search_text="历史资料归档",
                date_field=date(2026, 7, 24),
                multi_choices=["普通", "已完成"],
            ),
        ])

    def get(self, **params):
        return views.example_table(self.factory.get(
            "/api/procurement-intelligence/examples/table",
            data=params,
        ))

    def request(self, method: str, path: str, payload: dict | None = None):
        if method.lower() == "patch":
            request = self.factory.patch(
                path,
                data=json.dumps(payload or {}, ensure_ascii=False),
                content_type="application/json",
            )
        elif method.lower() == "delete":
            request = self.factory.delete(path)
        else:
            request = self.factory.post(
                path,
                data=json.dumps(payload or {}, ensure_ascii=False),
                content_type="application/json",
            )
        request.auth_user_id = "user-1"
        request.auth_user_name = "测试用户"
        return request

    @staticmethod
    def payload(response) -> dict:
        return json.loads(response.content.decode("utf-8"))

    def test_list_is_paginated_and_exposes_filter_options(self):
        response = self.get(page=2, pageSize=2)
        self.assertEqual(response.status_code, 200)
        data = self.payload(response)
        self.assertEqual(data["page"], 2)
        self.assertEqual(data["pageSize"], 2)
        self.assertEqual(data["total"], 4)
        self.assertEqual(data["totalPages"], 2)
        self.assertEqual(
            [item["searchText"] for item in data["items"]],
            ["合同资料复核", "历史资料归档"],
        )
        self.assertEqual(
            data["filterOptions"]["searchableChoices"],
            ["华东区域", "华北区域", "华南区域"],
        )
        self.assertEqual(
            data["filterOptions"]["singleChoices"],
            ["停用", "启用", "草稿"],
        )
        self.assertEqual(
            data["filterOptions"]["multiChoices"],
            ["已完成", "待跟进", "普通", "进行中", "重点"],
        )
        self.assertEqual(data["filterOptions"]["dateYears"], ["2026"])

    def test_all_four_filters_are_applied(self):
        response = self.get(
            searchableChoice="华东区域",
            singleChoice="启用",
            searchText="合同",
            multiChoices="已完成,普通",
        )
        data = self.payload(response)
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["searchText"], "合同资料复核")
        self.assertEqual(data["items"][0]["multiChoices"], ["重点", "已完成"])

    def test_date_filters_are_applied_by_year_month_and_day(self):
        response = self.get(dateYear="2026")
        data = self.payload(response)
        self.assertEqual(data["total"], 4)

        response = self.get(dateYear="2026", dateMonth="7")
        data = self.payload(response)
        self.assertEqual(data["total"], 4)

        response = self.get(dateYear="2026", dateMonth="7", dateDay="23")
        data = self.payload(response)
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["searchText"], "合同资料复核")

        response = self.get(dateYear="2025")
        data = self.payload(response)
        self.assertEqual(data["total"], 0)

    def test_multi_choice_filter_matches_any_selected_value(self):
        response = self.get(multiChoices="待跟进,进行中")
        data = self.payload(response)
        self.assertEqual(data["total"], 2)
        self.assertEqual(
            {item["searchText"] for item in data["items"]},
            {"重点客户跟进", "渠道资料整理"},
        )

    def test_invalid_pagination_values_fall_back_and_clamp(self):
        response = self.get(page="bad", pageSize=1000)
        data = self.payload(response)
        self.assertEqual(data["page"], 1)
        self.assertEqual(data["pageSize"], 100)
        self.assertEqual(len(data["items"]), 4)

    def test_create_record_from_collection(self):
        response = views.example_table(self.request(
            "post",
            "/api/procurement-intelligence/examples/table",
            {
                "searchableChoice": "西南区域",
                "singleChoice": "启用",
                "searchText": "新增客户资料",
                "dateField": "2026-07-26",
                "multiChoices": ["重点", "进行中"],
            },
        ))
        self.assertEqual(response.status_code, 201)
        data = self.payload(response)
        self.assertTrue(data["created"])
        self.assertEqual(data["item"]["searchableChoice"], "西南区域")
        self.assertEqual(data["item"]["dateField"], "2026-07-26")
        self.assertEqual(data["item"]["multiChoices"], ["重点", "进行中"])
        self.assertTrue(AppExampleRecord.objects.filter(search_text="新增客户资料").exists())

    def test_date_field_must_use_iso_date_format(self):
        response = views.example_table(self.request(
            "post",
            "/api/procurement-intelligence/examples/table",
            {
                "searchableChoice": "西南区域",
                "singleChoice": "启用",
                "searchText": "新增客户资料",
                "dateField": "2026/07/26",
            },
        ))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.payload(response)["code"], "INVALID_EXAMPLE_RECORD")

    def test_update_record_saves_history(self):
        record = AppExampleRecord.objects.get(search_text="重点客户跟进")
        response = views.example_table_item(self.request(
            "patch",
            f"/api/procurement-intelligence/examples/table/{record.pk}",
            {
                "searchableChoice": "华东区域",
                "singleChoice": "草稿",
                "searchText": "重点客户跟进更新",
                "dateField": "2026-08-01",
                "multiChoices": ["重点", "进行中"],
            },
        ), record.pk)
        self.assertEqual(response.status_code, 200)
        data = self.payload(response)
        self.assertTrue(data["changed"])
        self.assertEqual(data["item"]["singleChoice"], "草稿")

        record.refresh_from_db()
        self.assertEqual(record.search_text, "重点客户跟进更新")
        self.assertEqual(record.date_field, date(2026, 8, 1))
        history = AppExampleHistory.objects.get(action=AppExampleHistory.ACTION_UPDATE)
        self.assertEqual(history.actor, "测试用户")
        self.assertEqual(history.before_values["searchText"], "重点客户跟进")
        self.assertEqual(history.after_values["searchText"], "重点客户跟进更新")
        self.assertEqual(history.after_values["dateField"], "2026-08-01")

        response = views.example_table_history(self.factory.get(
            "/api/procurement-intelligence/examples/table/history",
            data={"recordId": record.pk},
        ))
        data = self.payload(response)
        self.assertEqual(len(data["items"]), 1)
        self.assertEqual(data["items"][0]["changes"][0]["label"], "单择框")

    def test_delete_moves_record_to_recycle_bin_and_restore_returns_it(self):
        record = AppExampleRecord.objects.get(search_text="渠道资料整理")
        response = views.example_table_item(self.request(
            "delete",
            f"/api/procurement-intelligence/examples/table/{record.pk}",
        ), record.pk)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(self.payload(response)["item"]["deleted"])

        data = self.payload(self.get())
        self.assertEqual(data["total"], 3)
        self.assertNotIn("渠道资料整理", {item["searchText"] for item in data["items"]})

        data = self.payload(self.get(deleted="1"))
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["searchText"], "渠道资料整理")

        response = views.example_table_restore(self.request(
            "post",
            f"/api/procurement-intelligence/examples/table/{record.pk}/restore",
        ), record.pk)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.payload(response)["item"]["deleted"])
        self.assertEqual(self.payload(self.get())["total"], 4)
        self.assertEqual(
            list(AppExampleHistory.objects.values_list("action", flat=True)),
            [
                AppExampleHistory.ACTION_RESTORE,
                AppExampleHistory.ACTION_DELETE,
            ],
        )


class ProcurementAnnouncementTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        now = timezone.now()
        ProcurementAnnouncement.objects.bulk_create([
            ProcurementAnnouncement(
                announcement_id="ann-1",
                title="智慧教室设备采购公告",
                project_name="智慧教室项目",
                purchaser_org_name="第一中学",
                first_ann_type_name="采购公告",
                second_ann_type_name="公开招标公告",
                province_name="浙江省",
                city_name="杭州市",
                subscription_name="学校",
                budget_amount="1200000.00",
                released_time=now,
                source_imported_at=now,
                content="采购智慧黑板、讲台和课桌椅。",
                content_is_full=True,
                content_fetched_at=now,
            ),
            ProcurementAnnouncement(
                announcement_id="ann-2",
                title="教学楼改造采购意向",
                project_name="教学楼改造",
                purchaser_org_name="第二小学",
                first_ann_type_name="采购预告",
                second_ann_type_name="采购意向",
                province_name="江苏省",
                subscription_name="232",
                released_time=now,
                source_imported_at=now,
            ),
        ])

    def test_list_filters_and_returns_counts(self):
        request = self.factory.get("/api/procurement-intelligence/announcements", {
            "search": "智慧黑板",
            "title": "智慧教室",
            "firstAnnType": "采购公告",
            "province": "浙江省",
            "subscriptionName": "学校",
        })
        response = views.procurement_announcements_collection(request)
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["announcementId"], "ann-1")
        self.assertNotIn("contentSummary", data["items"][0])
        self.assertNotIn("contentPreview", data["items"][0])
        self.assertNotIn("content", data["items"][0])
        self.assertEqual(data["summary"]["total"], 2)
        self.assertEqual(data["summary"]["forecast"], 1)
        self.assertEqual(data["summary"]["notice"], 1)
        self.assertEqual(data["filterOptions"]["provinces"], ["江苏省", "浙江省"])
        self.assertEqual(data["filterOptions"]["subscriptionNames"], ["232", "学校"])

        response = views.procurement_announcements_collection(self.factory.get(
            "/api/procurement-intelligence/announcements",
            {"title": "教学楼"},
        ))
        self.assertEqual(json.loads(response.content)["items"][0]["announcementId"], "ann-2")

    def test_list_filters_by_subscription_name(self):
        response = views.procurement_announcements_collection(self.factory.get(
            "/api/procurement-intelligence/announcements",
            {"subscriptionName": "232"},
        ))
        data = json.loads(response.content)
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["announcementId"], "ann-2")
        self.assertEqual(data["items"][0]["subscriptionName"], "232")

    def test_search_matches_metadata_and_verified_full_body(self):
        response = views.procurement_announcements_collection(self.factory.get(
            "/api/procurement-intelligence/announcements",
            {"search": "多媒体设备"},
        ))
        self.assertEqual(json.loads(response.content)["total"], 0)

        response = views.procurement_announcements_collection(self.factory.get(
            "/api/procurement-intelligence/announcements",
            {"search": "智慧黑板"},
        ))
        self.assertEqual(json.loads(response.content)["total"], 1)

        response = views.procurement_announcements_collection(self.factory.get(
            "/api/procurement-intelligence/announcements",
            {"search": "第二小学"},
        ))
        self.assertEqual(json.loads(response.content)["total"], 1)

    def test_detail_includes_full_content(self):
        response = views.procurement_announcement_item(
            self.factory.get("/api/procurement-intelligence/announcements/ann-1"),
            "ann-1",
        )
        self.assertEqual(response.status_code, 200)
        item = json.loads(response.content)["item"]
        self.assertNotIn("contentSummary", item)
        self.assertNotIn("contentPreview", item)
        self.assertEqual(item["content"], "采购智慧黑板、讲台和课桌椅。")
        self.assertTrue(item["contentIsFull"])
        self.assertTrue(item["contentFetchedAt"])

    def test_missing_detail_returns_404(self):
        response = views.procurement_announcement_item(
            self.factory.get("/api/procurement-intelligence/announcements/missing"),
            "missing",
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(json.loads(response.content)["code"], "ANNOUNCEMENT_NOT_FOUND")


class ProcurementSourceGroupTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        now = timezone.now()
        ProcurementAnnouncement.objects.bulk_create([
            ProcurementAnnouncement(
                announcement_id="group-school-1",
                subscription_name="学校",
                title="学校公告一",
                source_imported_at=now,
            ),
            ProcurementAnnouncement(
                announcement_id="group-school-2",
                subscription_name="学校",
                title="学校公告二",
                source_imported_at=now,
            ),
            ProcurementAnnouncement(
                announcement_id="group-medical-1",
                subscription_name="医疗",
                title="医疗公告",
                source_imported_at=now,
            ),
            ProcurementAnnouncement(
                announcement_id="group-empty",
                subscription_name="",
                title="无分组公告",
                source_imported_at=now,
            ),
        ])

    def request(self, method: str, payload: dict | None = None, *, admin: bool = True):
        if method == "get":
            request = self.factory.get("/api/procurement-intelligence/source-groups")
        elif method == "post":
            request = self.factory.post(
                "/api/procurement-intelligence/source-groups",
                data=json.dumps(payload or {}, ensure_ascii=False),
                content_type="application/json",
            )
        else:
            request = self.factory.patch(
                "/api/procurement-intelligence/source-groups",
                data=json.dumps(payload or {}, ensure_ascii=False),
                content_type="application/json",
            )
        request.auth_user_id = "admin-1" if admin else "regular-1"
        request.auth_user_name = request.auth_user_id
        request.auth_actor_user_id = request.auth_user_id
        request.auth_actor_name = request.auth_user_id
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = admin
        return request

    @staticmethod
    def payload(response) -> dict:
        return json.loads(response.content.decode("utf-8"))

    def test_groups_are_deduplicated_and_keys_remain_stable(self):
        first = views.procurement_source_groups(self.request("get"))
        second = views.procurement_source_groups(self.request("get"))
        self.assertEqual(first.status_code, 200)
        first_items = {
            item["subscriptionName"]: item
            for item in self.payload(first)["items"]
        }
        second_items = {
            item["subscriptionName"]: item
            for item in self.payload(second)["items"]
        }
        self.assertEqual(set(first_items), {"学校", "医疗"})
        self.assertEqual(first_items["学校"]["announcementCount"], 2)
        self.assertTrue(first_items["学校"]["apiKey"].startswith("pi_"))
        self.assertEqual(first_items["学校"]["apiKey"], second_items["学校"]["apiKey"])
        self.assertEqual(ProcurementSourceGroup.objects.count(), 2)

    def test_key_rotation_requires_confirmation_request_and_changes_only_one_group(self):
        initial_items = {
            item["subscriptionName"]: item
            for item in self.payload(views.procurement_source_groups(self.request("get")))["items"]
        }
        response = views.procurement_source_groups(self.request("post", {
            "subscriptionName": "学校",
        }))
        self.assertEqual(response.status_code, 200)
        item = self.payload(response)["item"]
        self.assertNotEqual(item["apiKey"], initial_items["学校"]["apiKey"])
        self.assertEqual(item["keyRotatedBy"], "admin-1")
        self.assertTrue(item["keyRotatedAt"])
        self.assertEqual(
            ProcurementSourceGroup.objects.get(subscription_name="医疗").api_key,
            initial_items["医疗"]["apiKey"],
        )

    def test_same_manually_entered_key_can_be_saved_to_multiple_groups(self):
        shared_key = "customer-shared-key"
        for subscription_name in ("学校", "医疗"):
            response = views.procurement_source_groups(self.request("patch", {
                "subscriptionName": subscription_name,
                "apiKey": shared_key,
            }))
            self.assertEqual(response.status_code, 200)
            item = self.payload(response)["item"]
            self.assertEqual(item["apiKey"], shared_key)
            self.assertEqual(item["keyRotatedBy"], "admin-1")

        self.assertEqual(
            ProcurementSourceGroup.objects.filter(api_key=shared_key).count(),
            2,
        )

    def test_manually_entered_key_must_be_nonempty_and_within_field_limit(self):
        for api_key, code in (("  ", "API_KEY_REQUIRED"), ("x" * 129, "API_KEY_TOO_LONG")):
            with self.subTest(code=code):
                response = views.procurement_source_groups(self.request("patch", {
                    "subscriptionName": "学校",
                    "apiKey": api_key,
                }))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.payload(response)["code"], code)

    def test_unknown_group_is_rejected(self):
        response = views.procurement_source_groups(self.request("post", {
            "subscriptionName": "不存在",
        }))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.payload(response)["code"], "SOURCE_GROUP_NOT_FOUND")

    def test_regular_user_cannot_view_or_change_keys(self):
        requests = (
            ("get", None),
            ("post", {"subscriptionName": "学校"}),
            ("patch", {"subscriptionName": "学校", "apiKey": "shared-key"}),
        )
        for method, payload in requests:
            with self.subTest(method=method):
                response = views.procurement_source_groups(self.request(
                    method,
                    payload,
                    admin=False,
                ))
                self.assertEqual(response.status_code, 403)
                self.assertEqual(self.payload(response)["code"], "APP_ADMIN_REQUIRED")


class PublicProcurementAnnouncementTests(TestCase):
    path = "/api/procurement-intelligence/open/v1/announcements"

    def setUp(self):
        shared_key = "shared-customer-key"
        ProcurementSourceGroup.objects.bulk_create([
            ProcurementSourceGroup(subscription_name="学校", api_key=shared_key),
            ProcurementSourceGroup(subscription_name="医疗", api_key=shared_key),
            ProcurementSourceGroup(subscription_name="交通", api_key="other-customer-key"),
        ])
        released_at = timezone.make_aware(datetime(2026, 8, 5, 13, 30, 0))
        ProcurementAnnouncement.objects.bulk_create([
            ProcurementAnnouncement(
                announcement_id="public-school",
                subscription_name="学校",
                title="学校采购公告",
                project_code="SCHOOL-001",
                purchaser_org_name="第一中学",
                first_ann_type_name="采购公告",
                released_time=released_at,
                content="学校公告完整正文",
                content_is_full=True,
                content_fetched_at=released_at,
                source_imported_at=released_at,
            ),
            ProcurementAnnouncement(
                announcement_id="public-medical",
                subscription_name="医疗",
                title="医疗采购公告",
                released_time=released_at,
                content="医疗公告完整正文",
                content_is_full=True,
                source_imported_at=released_at,
            ),
            ProcurementAnnouncement(
                announcement_id="public-traffic",
                subscription_name="交通",
                title="交通采购公告",
                released_time=released_at,
                content="无权访问的正文",
                content_is_full=True,
                source_imported_at=released_at,
            ),
            ProcurementAnnouncement(
                announcement_id="public-next-day",
                subscription_name="学校",
                title="次日采购公告",
                released_time=timezone.make_aware(datetime(2026, 8, 6, 0, 0, 0)),
                content="次日正文",
                content_is_full=True,
                source_imported_at=released_at,
            ),
        ])

    def get(self, *, api_key: str | None = None, requested_date: str | None = "2026-08-05", header="bearer"):
        query = {} if requested_date is None else {"date": requested_date}
        headers = {}
        if api_key is not None:
            if header == "x-api-key":
                headers["HTTP_X_API_KEY"] = api_key
            else:
                headers["HTTP_AUTHORIZATION"] = f"Bearer {api_key}"
        return self.client.get(self.path, query, **headers)

    def test_requires_valid_api_key_without_platform_login(self):
        response = self.get(api_key=None)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "API_KEY_REQUIRED")

        response = self.get(api_key="invalid-key")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "INVALID_API_KEY")

    def test_requires_canonical_date(self):
        for value in (None, "", "2026/08/05", "20260805"):
            with self.subTest(value=value):
                response = self.get(api_key="shared-customer-key", requested_date=value)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["code"], "INVALID_DATE")

    def test_returns_full_daily_snapshot_for_all_groups_assigned_to_key(self):
        response = self.get(api_key="shared-customer-key")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["date"], "2026-08-05")
        self.assertEqual(data["sourceGroups"], ["医疗", "学校"])
        self.assertEqual(data["count"], 2)
        self.assertEqual(
            {item["announcementId"] for item in data["items"]},
            {"public-school", "public-medical"},
        )
        school = next(item for item in data["items"] if item["announcementId"] == "public-school")
        self.assertEqual(school["projectCode"], "SCHOOL-001")
        self.assertEqual(school["content"], "学校公告完整正文")
        self.assertTrue(school["contentIsFull"])
        self.assertTrue(school["createdAt"])
        self.assertNotIn("sourceContentRaw", school)
        self.assertEqual(response.headers["Cache-Control"], "private, no-store")

    def test_same_date_can_be_requested_repeatedly_and_x_api_key_is_supported(self):
        first = self.get(api_key="shared-customer-key", header="x-api-key").json()
        second = self.get(api_key="shared-customer-key", header="x-api-key").json()
        self.assertEqual(first["count"], second["count"])
        self.assertEqual(first["items"], second["items"])

    def test_public_path_exemption_is_exact(self):
        response = self.client.get(f"{self.path}/extra")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "MISSING_AUTH_TOKEN")


class AppPermissionTests(TestCase):
    departments = [
        {"deptId": 1, "name": "总部", "parentDeptId": None},
        {"deptId": 2, "name": "研发部", "parentDeptId": 1},
    ]
    employees = [
        {
            "userId": "user-1",
            "name": "管理员甲",
            "rawName": "管理员甲",
            "status": "在职",
            "accountStatus": "启用",
            "departments": [{"deptId": 2, "name": "研发部"}],
        },
        {
            "userId": "user-2",
            "name": "成员乙",
            "rawName": "成员乙",
            "status": "在职",
            "accountStatus": "启用",
            "departments": [{"deptId": 2, "name": "研发部"}],
        },
    ]

    def setUp(self):
        self.factory = RequestFactory()

    def request(
        self,
        method: str,
        path: str,
        payload: dict | None = None,
        *,
        user_id: str = "system-admin",
        system_admin: bool = True,
        proxy: bool = False,
    ):
        if method.lower() == "get":
            request = self.factory.get(path)
        else:
            request = self.factory.post(
                path,
                data=json.dumps(payload or {}, ensure_ascii=False),
                content_type="application/json",
            )
        request.auth_user_id = user_id
        request.auth_user_name = user_id
        request.auth_actor_user_id = "actor-admin" if proxy else user_id
        request.auth_actor_name = "实际操作人" if proxy else user_id
        request.auth_is_proxy = proxy
        request.auth_can_use_system_admin = system_admin
        return request

    @staticmethod
    def payload(response) -> dict:
        return json.loads(response.content.decode("utf-8"))

    def create_rule(
        self,
        *,
        scope_type: str = AppPermissionRule.SCOPE_EMPLOYEE,
        target_id: str = "user-1",
        target_name: str = "管理员甲",
    ) -> AppPermissionRule:
        return AppPermissionRule.objects.create(
            permission=AppPermissionRule.PERMISSION_ADMIN,
            scope_type=scope_type,
            target_id=target_id,
            target_name=target_name,
        )

    def test_session_exposes_system_and_assigned_admin_permissions(self):
        response = views.session(self.request("get", "/api/procurement-intelligence/session/"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.payload(response)["appPermission"], "admin")
        self.assertTrue(self.payload(response)["canManageApp"])

        self.create_rule()
        response = views.session(self.request(
            "get",
            "/api/procurement-intelligence/session/",
            user_id="user-1",
            system_admin=False,
        ))
        self.assertEqual(self.payload(response)["appPermission"], "admin")
        self.assertTrue(self.payload(response)["canManageApp"])

    def test_proxy_does_not_inherit_system_admin_but_can_use_assigned_permission(self):
        request = self.request(
            "get",
            "/api/procurement-intelligence/session/",
            user_id="user-1",
            system_admin=False,
            proxy=True,
        )
        response = views.session(request)
        self.assertEqual(self.payload(response)["appPermission"], "")
        self.assertFalse(self.payload(response)["canManageApp"])

        self.create_rule()
        response = views.session(request)
        self.assertEqual(self.payload(response)["appPermission"], "admin")
        self.assertTrue(self.payload(response)["canManageApp"])

    def test_department_and_exclusion_rules_are_enforced(self):
        self.create_rule(
            scope_type=AppPermissionRule.SCOPE_DEPARTMENT_WITH_SUB,
            target_id="1",
            target_name="总部",
        )
        with patch.object(
            permissions,
            "get_auth_user_department_scope",
            return_value={
                "directDepartmentIds": {"2"},
                "ancestorDepartmentIds": {"1", "2"},
                "orgRevision": 7,
            },
        ):
            self.assertEqual(permissions.get_user_app_permission("user-2"), "admin")

        self.create_rule(
            scope_type=AppPermissionRule.SCOPE_EXCLUDED_EMPLOYEE,
            target_id="user-2",
            target_name="成员乙",
        )
        with patch.object(permissions, "get_auth_user_department_scope") as get_scope:
            self.assertEqual(permissions.get_user_app_permission("user-2"), "")
        get_scope.assert_not_called()

    def test_regular_user_cannot_read_or_write_permission_configuration(self):
        requests = [
            (views.permissions_collection, self.request(
                "get",
                "/api/procurement-intelligence/permissions",
                user_id="regular",
                system_admin=False,
            )),
            (views.permissions_collection, self.request(
                "post",
                "/api/procurement-intelligence/permissions",
                {"items": [], "revision": "1", "orgRevision": "1"},
                user_id="regular",
                system_admin=False,
            )),
            (views.permission_directory, self.request(
                "get",
                "/api/procurement-intelligence/permissions/directory",
                user_id="regular",
                system_admin=False,
            )),
        ]
        for view, request in requests:
            with self.subTest(path=request.path, method=request.method):
                response = view(request)
                self.assertEqual(response.status_code, 403)
                self.assertEqual(self.payload(response)["code"], "APP_ADMIN_REQUIRED")

    def test_system_admin_can_bootstrap_and_assigned_admin_can_read_rules(self):
        response = views.permissions_collection(self.request(
            "get",
            "/api/procurement-intelligence/permissions",
        ))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.payload(response), {"items": [], "revision": "1"})

        self.create_rule()
        response = views.permissions_collection(self.request(
            "get",
            "/api/procurement-intelligence/permissions",
            user_id="user-1",
            system_admin=False,
        ))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.payload(response)["items"][0]["permission"], "admin")

    def test_directory_uses_auth_snapshot_contract(self):
        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=(self.departments, self.employees, 11),
        ):
            response = views.permission_directory(self.request(
                "get",
                "/api/procurement-intelligence/permissions/directory",
            ))

        self.assertEqual(response.status_code, 200)
        data = self.payload(response)
        self.assertEqual(data["directorySource"], "auth")
        self.assertEqual(data["orgRevision"], 11)
        self.assertEqual(data["roles"], [])
        self.assertEqual(data["departments"][0]["deptId"], 1)
        self.assertEqual(data["departments"][0]["children"][0]["deptId"], 2)
        self.assertEqual([item["userId"] for item in data["employees"]], ["user-1", "user-2"])

    def test_post_atomically_replaces_rules_and_advances_revision(self):
        AppConfigurationRevision.objects.create(key="permissions", revision=1)
        request = self.request(
            "post",
            "/api/procurement-intelligence/permissions",
            {
                "revision": "1",
                "orgRevision": "11",
                "items": [{
                    "permission": "admin",
                    "scopeType": "employee",
                    "targetId": "user-1",
                    "targetName": "伪造名称",
                    "sortOrder": 3,
                }],
            },
        )
        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=(self.departments, self.employees, 11),
        ):
            response = views.permissions_collection(request)

        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertTrue(data["ok"])
        self.assertEqual(data["revision"], "2")
        self.assertEqual(data["orgRevision"], 11)
        self.assertEqual(data["items"][0]["targetName"], "管理员甲")
        rule = AppPermissionRule.objects.get()
        self.assertEqual(rule.created_by, "system-admin")
        self.assertEqual(rule.sort_order, 3)
        self.assertEqual(AppConfigurationRevision.objects.get(key="permissions").revision, 2)

    def test_post_rejects_missing_and_conflicting_revisions_without_changes(self):
        AppConfigurationRevision.objects.create(key="permissions", revision=3)
        original = self.create_rule()
        cases = [
            ({"revision": "3", "items": []}, 400, "ORG_REVISION_REQUIRED"),
            ({"revision": "3", "orgRevision": "10", "items": []}, 409, "ORG_REVISION_CONFLICT"),
            ({"orgRevision": "11", "items": []}, 400, "REVISION_REQUIRED"),
            ({"revision": "2", "orgRevision": "11", "items": []}, 409, "REVISION_CONFLICT"),
        ]
        for payload, status, code in cases:
            with self.subTest(code=code), patch.object(
                views,
                "get_auth_organization_snapshot",
                return_value=(self.departments, self.employees, 11),
            ):
                response = views.permissions_collection(self.request(
                    "post",
                    "/api/procurement-intelligence/permissions",
                    payload,
                ))
            self.assertEqual(response.status_code, status)
            self.assertEqual(self.payload(response)["code"], code)
            self.assertEqual(list(AppPermissionRule.objects.values_list("id", flat=True)), [original.id])
            self.assertEqual(AppConfigurationRevision.objects.get(key="permissions").revision, 3)

    def test_invalid_rules_do_not_partially_replace_existing_configuration(self):
        AppConfigurationRevision.objects.create(key="permissions", revision=1)
        original = self.create_rule()
        inactive_employee = {
            "userId": "inactive-user",
            "name": "离职人员",
            "status": "离职",
            "accountStatus": "停用",
        }
        cases = [
            [{"permission": "user", "scopeType": "employee", "targetId": "user-2"}],
            [{"permission": "admin", "scopeType": "role", "targetId": "1"}],
            [{"permission": "admin", "scopeType": "employee", "targetId": "x" * 65}],
            [{"permission": "admin", "scopeType": "employee", "targetId": "user-2", "targetName": "x" * 256}],
            [{"permission": "admin", "scopeType": "department", "targetId": "not-a-number"}],
            [{"permission": "admin", "scopeType": "employee", "targetId": "missing-user"}],
            [{"permission": "admin", "scopeType": "employee", "targetId": "inactive-user"}],
            [
                {"permission": "admin", "scopeType": "employee", "targetId": "user-2"},
                {"permission": "admin", "scopeType": "employee", "targetId": "user-2"},
            ],
            [{"permission": "admin", "scopeType": "employee", "targetId": "user-2", "sortOrder": -1}],
        ]
        for items in cases:
            with self.subTest(items=items), patch.object(
                views,
                "get_auth_organization_snapshot",
                return_value=(self.departments, [*self.employees, inactive_employee], 11),
            ):
                response = views.permissions_collection(self.request(
                    "post",
                    "/api/procurement-intelligence/permissions",
                    {"revision": "1", "orgRevision": "11", "items": items},
                ))
            self.assertEqual(response.status_code, 400)
            self.assertEqual(self.payload(response)["code"], "INVALID_PERMISSION_RULE")
            self.assertEqual(list(AppPermissionRule.objects.values_list("id", flat=True)), [original.id])
            self.assertEqual(AppConfigurationRevision.objects.get(key="permissions").revision, 1)

    def test_auth_org_failure_is_reported_for_admin_endpoints_and_fails_closed_in_session(self):
        with patch.object(
            views,
            "get_auth_organization_snapshot",
            side_effect=AuthOrgClientError("组织服务不可用", 503),
        ):
            response = views.permission_directory(self.request(
                "get",
                "/api/procurement-intelligence/permissions/directory",
            ))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.payload(response)["code"], "AUTH_ORG_UNAVAILABLE")

        self.create_rule(
            scope_type=AppPermissionRule.SCOPE_DEPARTMENT,
            target_id="2",
            target_name="研发部",
        )
        with patch.object(
            permissions,
            "get_auth_user_department_scope",
            side_effect=AuthOrgClientError("组织服务不可用", 503),
        ):
            response = views.session(self.request(
                "get",
                "/api/procurement-intelligence/session/",
                user_id="user-2",
                system_admin=False,
            ))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.payload(response)["canManageApp"])
        self.assertEqual(self.payload(response)["appPermission"], "")


@skipUnless(connection.vendor == "postgresql", "row-lock regression requires PostgreSQL")
class AppPermissionConcurrencyTests(TransactionTestCase):
    def request(self, method: str, payload: dict | None = None):
        factory = RequestFactory()
        if method == "get":
            request = factory.get("/api/procurement-intelligence/permissions")
        else:
            request = factory.post(
                "/api/procurement-intelligence/permissions",
                data=json.dumps(payload or {}, ensure_ascii=False),
                content_type="application/json",
            )
        request.auth_user_id = "system-admin"
        request.auth_user_name = "system-admin"
        request.auth_actor_user_id = "system-admin"
        request.auth_actor_name = "system-admin"
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = True
        return request

    def test_get_rules_and_revision_are_one_locked_snapshot(self):
        AppConfigurationRevision.objects.create(key="permissions", revision=1)
        AppPermissionRule.objects.create(
            permission="admin",
            scope_type="employee",
            target_id="old-admin",
            target_name="旧管理员",
        )
        departments = [{"deptId": 1, "name": "总部", "parentDeptId": None}]
        employees = [
            {
                "userId": "old-admin",
                "name": "旧管理员",
                "status": "在职",
                "accountStatus": "启用",
            },
            {
                "userId": "new-admin",
                "name": "新管理员",
                "status": "在职",
                "accountStatus": "启用",
            },
        ]
        post_payload = {
            "revision": "1",
            "orgRevision": "8",
            "items": [{
                "permission": "admin",
                "scopeType": "employee",
                "targetId": "new-admin",
                "targetName": "新管理员",
                "sortOrder": 0,
            }],
        }

        read_started = Event()
        release_read = Event()
        post_lock_attempted = Event()
        post_done = Event()
        responses = {}
        errors = []
        original_list = views.list_app_permission_rules
        original_lock = views._lock_configuration_revision

        def delayed_list():
            items = original_list()
            read_started.set()
            if not release_read.wait(5):
                raise TimeoutError("permission snapshot read was not released")
            return items

        def observed_lock(payload):
            post_lock_attempted.set()
            return original_lock(payload)

        def run_get():
            close_old_connections()
            try:
                responses["get"] = views.permissions_collection(self.request("get"))
            except BaseException as exc:
                errors.append(exc)
            finally:
                close_old_connections()
                connection.close()

        def run_post():
            close_old_connections()
            try:
                responses["post"] = views.permissions_collection(self.request("post", post_payload))
            except BaseException as exc:
                errors.append(exc)
            finally:
                post_done.set()
                close_old_connections()
                connection.close()

        get_thread = Thread(target=run_get)
        post_thread = Thread(target=run_post)
        post_started = False
        with (
            patch.object(views, "list_app_permission_rules", side_effect=delayed_list),
            patch.object(views, "_lock_configuration_revision", side_effect=observed_lock),
            patch.object(
                views,
                "get_auth_organization_snapshot",
                return_value=(departments, employees, 8),
            ),
        ):
            get_thread.start()
            read_reached = read_started.wait(5)
            if read_reached:
                post_thread.start()
                post_started = True
            lock_reached = post_lock_attempted.wait(5) if post_started else False
            post_completed_before_release = post_done.wait(1) if lock_reached else False
            release_read.set()
            get_thread.join(5)
            if post_started:
                post_thread.join(5)

        self.assertTrue(read_reached)
        self.assertTrue(lock_reached)
        self.assertFalse(post_completed_before_release)
        self.assertFalse(get_thread.is_alive())
        self.assertFalse(post_thread.is_alive())
        self.assertEqual(errors, [])

        get_data = json.loads(responses["get"].content)
        post_data = json.loads(responses["post"].content)
        self.assertEqual(get_data["revision"], "1")
        self.assertEqual([item["targetId"] for item in get_data["items"]], ["old-admin"])
        self.assertEqual(responses["post"].status_code, 200)
        self.assertEqual(post_data["revision"], "2")
        self.assertEqual(
            list(AppPermissionRule.objects.values_list("target_id", flat=True)),
            ["new-admin"],
        )


class AppOrgClientTests(TestCase):
    def test_user_department_scope_includes_department_ancestors(self):
        with patch.object(org_client, "_post", return_value={
            "ok": True,
            "orgRevision": 9,
            "items": [{
                "userId": "user-1",
                "found": True,
                "matchesFilters": True,
                "departmentIds": [2],
                "departments": [{
                    "deptId": 2,
                    "departmentPath": [{"deptId": 1}, {"deptId": 2}],
                }],
            }],
        }) as post:
            scope = org_client.get_auth_user_department_scope("user-1")

        self.assertEqual(scope["directDepartmentIds"], {"2"})
        self.assertEqual(scope["ancestorDepartmentIds"], {"1", "2"})
        self.assertEqual(scope["orgRevision"], 9)
        post.assert_called_once_with("users/departments", {
            "userIds": ["user-1"],
            "status": "active",
            "accountStatus": "enabled",
            "includeDepartmentPath": True,
            "includeEmployeeProfiles": False,
        })

    def test_snapshot_retries_when_auth_revision_changes(self):
        departments = [{"deptId": 1, "name": "总部"}]
        employees = [{"userId": "user-1", "status": "在职", "accountStatus": "启用"}]
        with patch.object(org_client, "_search_all", side_effect=[
            (departments, 7),
            AuthOrgRevisionChanged("changed", 409),
            (departments, 8),
            (employees, 8),
        ]) as search_all:
            result = org_client.get_auth_organization_snapshot()

        self.assertEqual(result, (departments, employees, 8))
        self.assertEqual(search_all.call_count, 4)
