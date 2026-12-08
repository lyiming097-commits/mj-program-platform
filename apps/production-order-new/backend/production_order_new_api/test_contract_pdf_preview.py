from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote
from unittest.mock import patch

from django.test import RequestFactory, TestCase, override_settings
from reportlab.platypus import Paragraph as ReportLabParagraph

from .api.crm_parity import crm_parity
from .models import AppConfigurationRevision, SalesOrderLine, SalesOrderRecord
from .services.contract_pdf import build_contract_pdf as render_contract_pdf
from .services.settings import DEFAULT_BY_KEY, ensure_default_settings, update_setting


class LocalContractPdfPreviewTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.preview_directory = TemporaryDirectory()
        self.settings_override = override_settings(
            LOCAL_SALES_RECORDS_ENABLED=True,
            CONTRACT_PDF_PREVIEW_ROOT=Path(self.preview_directory.name),
        )
        self.settings_override.enable()
        self.upstream_patcher = patch(
            "production_order_new_api.api.crm_parity.proxy_crm_parity_request",
        )
        self.upstream = self.upstream_patcher.start()
        AppConfigurationRevision.objects.get_or_create(key="sales-record-cutover-ready")
        self.order = SalesOrderRecord.objects.create(
            project_name="本地智慧教室项目",
            customer_name="本地测试学校",
            order_no="LOCAL-STORED",
            contract_type="标准合同",
            seller_name="杭州迈杰教育科技有限公司",
            signing_date="2026-09-02",
            contract_amount="18000.00",
            owner_user_id="user-1",
            owner_name="本地测试用户",
            details={
                "buyerType": "终端用户",
                "buyerSourceId": "CUSTOMER-1",
                "buyerBusinessInfo": {"fullName": "本地测试学校有限公司"},
            },
            auxiliary_expenses=[],
            crm_company_entity_id="ENTITY-1",
            crm_company_entity_snapshot={
                "fullName": "杭州迈杰教育科技有限公司",
                "taxNumber": "STORED-TAX",
                "bankName": "存储开户行",
                "bankAccount": "12345678",
            },
        )
        SalesOrderLine.objects.create(
            order=self.order,
            crm_product_line_id="LOCAL-LINE-1",
            product_name="本地产品",
            quantity="2.000",
            unit_price="9000.00",
            amount="18000.00",
        )

    def tearDown(self):
        self.upstream_patcher.stop()
        self.settings_override.disable()
        self.preview_directory.cleanup()

    def request(self, method: str, resource: str, payload=None, *, user_id="user-1", query=None):
        path = f"/api/production-order-new/crm-parity/{resource}"
        if method == "POST":
            request = self.factory.post(
                path,
                data=json.dumps(payload or {}, ensure_ascii=False),
                content_type="application/json",
            )
        else:
            request = self.factory.get(path, data=query or {})
        request.auth_user_id = user_id
        request.auth_actor_user_id = user_id
        response = crm_parity(request, resource)
        self.upstream.assert_not_called()
        return response

    @staticmethod
    def payload(response):
        return json.loads(response.content.decode("utf-8"))

    def test_local_uuid_preview_uses_current_draft_and_serves_user_bound_pdf(self):
        generated = {}

        def fake_build(payload, seller):
            generated.update({"payload": payload, "seller": seller})
            return b"%PDF-1.4\nlocal-order-preview"

        draft = {
            "name": "当前草稿项目名",
            "customerName": "当前草稿客户",
            "ourAmount": "999999.00",
            "contractSigningDate": "2026-09-03",
            "contractType": "标准合同",
            "sellerName": "当前草稿乙方",
            "contractDetails": {
                "contractNo": "DRAFT/2026\n01",
                "buyerName": "当前草稿甲方有限公司",
                "amountUppercase": "错误的大写金额",
                "sellerBusinessInfo": {
                    "fullName": "当前草稿乙方有限公司",
                    "taxNumber": "DRAFT-TAX",
                    "bankName": "当前草稿开户行",
                    "bankAccount": "87654321",
                },
                "productLines": [{
                    "id": "line-1",
                    "productName": "智慧黑板",
                    "quantity": 2,
                    "unitPrice": 13000,
                    "amount": 1,
                }],
            },
            "auxiliaryExpenses": [{"name": "运输费用", "payer": "我方承担"}],
        }
        with patch(
            "production_order_new_api.api.contract_pdf_preview.build_contract_pdf",
            side_effect=fake_build,
        ):
            response = self.request(
                "POST",
                f"contracts/{self.order.id}/pdf-preview",
                draft,
            )

        self.assertEqual(response.status_code, 200, self.payload(response))
        preview = self.payload(response)
        self.assertEqual(preview["filename"], "DRAFT-2026-01-合同预览.pdf")
        self.assertEqual(preview["expiresIn"], 600)
        self.assertTrue(preview["previewUrl"].startswith(
            "/api/production-order-new/crm-parity/contract-pdf-previews/",
        ))
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(generated["payload"]["name"], "当前草稿项目名")
        self.assertEqual(generated["payload"]["ourAmount"], 26000)
        self.assertEqual(
            generated["payload"]["contractDetails"]["amountUppercase"],
            "贰万陆仟元整",
        )
        self.assertEqual(
            generated["payload"]["contractDetails"]["productLines"][0]["salePrice"],
            13000,
        )
        self.assertEqual(generated["seller"]["companyName"], "当前草稿乙方有限公司")
        self.assertEqual(generated["seller"]["taxNumber"], "DRAFT-TAX")

        token = unquote(preview["previewUrl"].rsplit("/", 1)[-1])
        forbidden = self.request(
            "GET",
            f"contract-pdf-previews/{token}",
            user_id="user-2",
        )
        self.assertEqual(forbidden.status_code, 403)
        self.assertEqual(self.payload(forbidden)["code"], "CONTRACT_PDF_PREVIEW_FORBIDDEN")

        inline = self.request("GET", f"contract-pdf-previews/{token}")
        self.assertEqual(inline.status_code, 200)
        self.assertEqual(inline["Content-Type"], "application/pdf")
        self.assertIn("inline;", inline["Content-Disposition"])
        self.assertEqual(inline["Cache-Control"], "private, no-store, no-transform")
        self.assertEqual(inline["X-Content-Type-Options"], "nosniff")
        inline_content = b"".join(inline.streaming_content)
        self.assertTrue(inline_content.startswith(b"%PDF-"))
        inline.file_to_stream.close()

        download = self.request(
            "GET",
            f"contract-pdf-previews/{token}",
            query={"download": "1"},
        )
        self.assertEqual(download.status_code, 200)
        self.assertIn("attachment;", download["Content-Disposition"])
        download_content = b"".join(download.streaming_content)
        self.assertEqual(
            download_content,
            inline_content,
            "preview and export must serve the same generated contract PDF",
        )
        download.file_to_stream.close()

    def test_preview_falls_back_to_local_record_and_never_calls_crm(self):
        generated = {}

        def fake_build(payload, seller):
            generated.update({"payload": payload, "seller": seller})
            return b"%PDF-1.4\nfallback"

        with patch(
            "production_order_new_api.api.contract_pdf_preview.build_contract_pdf",
            side_effect=fake_build,
        ):
            response = self.request("POST", f"contracts/{self.order.id}/pdf-preview", {})

        self.assertEqual(response.status_code, 200, self.payload(response))
        self.assertEqual(generated["payload"]["name"], "本地智慧教室项目")
        self.assertEqual(generated["payload"]["contractDetails"]["contractNo"], "LOCAL-STORED")
        self.assertEqual(
            generated["payload"]["contractDetails"]["productLines"][0]["productName"],
            "本地产品",
        )
        self.assertEqual(generated["seller"]["taxNumber"], "STORED-TAX")

    def test_legacy_order_without_snapshot_uses_the_immutable_code_baseline(self):
        ensure_default_settings()
        configured = DEFAULT_BY_KEY["contract_template"].copy()
        configured["sectionTemplates"] = {
            **DEFAULT_BY_KEY["contract_template"]["sectionTemplates"],
            "section6": "后来修改的全局争议条款",
        }
        update_setting("contract_template", configured, actor="模板管理员")
        generated = {}

        def fake_build(payload, seller):
            generated.update({"payload": payload, "seller": seller})
            return b"%PDF-1.4\nlegacy-snapshot"

        with patch(
            "production_order_new_api.api.contract_pdf_preview.build_contract_pdf",
            side_effect=fake_build,
        ):
            response = self.request("POST", f"contracts/{self.order.id}/pdf-preview", {})

        self.assertEqual(response.status_code, 200, self.payload(response))
        snapshot = generated["payload"]["contractDetails"]["templateSnapshot"]
        self.assertEqual(
            snapshot["sectionTemplates"]["section6"],
            DEFAULT_BY_KEY["contract_template"]["sectionTemplates"]["section6"],
        )
        self.assertNotEqual(
            snapshot["sectionTemplates"]["section6"],
            configured["sectionTemplates"]["section6"],
        )

    def test_preview_uses_persisted_template_snapshot_and_rejects_draft_spoofing(self):
        details = dict(self.order.details)
        details["templateSnapshot"] = {
            "version": "SNAPSHOT-1",
            "templateName": "已保存模板",
            "sectionTemplates": {"section6": "已保存的争议条款"},
        }
        self.order.details = details
        self.order.save(update_fields=["details", "updated_at"])
        generated = {}

        def fake_build(payload, seller):
            generated.update({"payload": payload, "seller": seller})
            return b"%PDF-1.4\nsnapshot"

        with patch(
            "production_order_new_api.api.contract_pdf_preview.build_contract_pdf",
            side_effect=fake_build,
        ):
            response = self.request(
                "POST",
                f"contracts/{self.order.id}/pdf-preview",
                {
                    "contractDetails": {
                        "templateSnapshot": {
                            "sectionTemplates": {"section6": "浏览器伪造条款"},
                        },
                    },
                },
            )

        self.assertEqual(response.status_code, 200, self.payload(response))
        snapshot = generated["payload"]["contractDetails"]["templateSnapshot"]
        self.assertEqual(snapshot["version"], "SNAPSHOT-1")
        self.assertEqual(snapshot["sectionTemplates"]["section6"], "已保存的争议条款")
        self.assertNotIn("浏览器伪造条款", str(snapshot))

    def test_read_only_user_cannot_render_a_forged_contract_draft(self):
        generated = {}

        def fake_build(payload, seller):
            generated.update({"payload": payload, "seller": seller})
            return b"%PDF-1.4\nread-only"

        with patch(
            "production_order_new_api.api.contract_pdf_preview.build_contract_pdf",
            side_effect=fake_build,
        ):
            response = self.request(
                "POST",
                f"contracts/{self.order.id}/pdf-preview",
                {
                    "name": "伪造项目",
                    "customerName": "伪造客户",
                    "sellerName": "伪造乙方",
                    "contractDetails": {
                        "contractNo": "FORGED-001",
                        "buyerName": "伪造甲方",
                        "sectionOverrides": {"section6": "伪造争议条款"},
                        "productLines": [{
                            "productName": "伪造产品",
                            "quantity": 1,
                            "salePrice": 1,
                        }],
                    },
                },
                user_id="user-2",
            )

        self.assertEqual(response.status_code, 200, self.payload(response))
        payload = generated["payload"]
        self.assertEqual(payload["name"], "本地智慧教室项目")
        self.assertEqual(payload["customerName"], "本地测试学校")
        self.assertEqual(payload["contractDetails"]["contractNo"], "LOCAL-STORED")
        self.assertEqual(payload["contractDetails"]["productLines"][0]["productName"], "本地产品")
        self.assertNotIn("sectionOverrides", payload["contractDetails"])
        self.assertNotIn("伪造", str(payload))

    def test_locked_order_owner_cannot_render_an_unsaved_contract_draft(self):
        self.order.locked_at = self.order.updated_at
        self.order.save(update_fields=["locked_at", "updated_at"])
        generated = {}

        def fake_build(payload, seller):
            generated.update({"payload": payload, "seller": seller})
            return b"%PDF-1.4\nlocked"

        with patch(
            "production_order_new_api.api.contract_pdf_preview.build_contract_pdf",
            side_effect=fake_build,
        ):
            response = self.request(
                "POST",
                f"contracts/{self.order.id}/pdf-preview",
                {"contractDetails": {"contractNo": "UNSAVED-FORGED"}},
            )

        self.assertEqual(response.status_code, 200, self.payload(response))
        self.assertEqual(
            generated["payload"]["contractDetails"]["contractNo"],
            "LOCAL-STORED",
        )

    def test_preview_rejects_nonstandard_and_unknown_orders_locally(self):
        with patch("production_order_new_api.api.contract_pdf_preview.build_contract_pdf") as build:
            unsupported = self.request(
                "POST",
                f"contracts/{self.order.id}/pdf-preview",
                {"contractType": "非标合同"},
            )
            missing = self.request(
                "POST",
                "contracts/00000000-0000-0000-0000-000000000000/pdf-preview",
                {"contractType": "标准合同"},
            )

        self.assertEqual(unsupported.status_code, 400)
        self.assertEqual(self.payload(unsupported)["code"], "CONTRACT_PDF_TYPE_UNSUPPORTED")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(self.payload(missing)["code"], "ORDER_NOT_FOUND")
        build.assert_not_called()

    def test_preview_uses_manual_amount_from_draft_and_persisted_details(self):
        for persisted in (False, True):
            with self.subTest(persisted=persisted):
                if persisted:
                    self.order.details["contractAmountOverride"] = "15000.50"
                    self.order.contract_amount = "15000.50"
                    self.order.save()
                draft = {} if persisted else {"contractDetails": {"contractAmountOverride": "15000.50"}}
                with patch("production_order_new_api.api.contract_pdf_preview.build_contract_pdf", return_value=b"%PDF-1.4") as build:
                    response = self.request("POST", f"contracts/{self.order.id}/pdf-preview", draft)
                self.assertEqual(response.status_code, 200, self.payload(response))
                payload = build.call_args.args[0]
                self.assertEqual(str(payload["ourAmount"]), "15000.50")
                self.assertEqual(payload["contractDetails"]["amountUppercase"], "壹万伍仟元伍角")
        with patch("production_order_new_api.api.contract_pdf_preview.build_contract_pdf") as build:
            response = self.request("POST", f"contracts/{self.order.id}/pdf-preview", {"contractDetails": {"contractAmountOverride": ""}})
            self.assertEqual(response.status_code, 400)
            build.assert_not_called()

    def test_invalid_preview_token_is_rejected_without_upstream(self):
        response = self.request("GET", "contract-pdf-previews/not-a-valid-token")

        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.payload(response)["code"], "CONTRACT_PDF_PREVIEW_EXPIRED")


class ContractPdfRendererTests(TestCase):
    @staticmethod
    def render_paragraph_text(contract_details):
        paragraph_texts = []

        def capture_paragraph(text, *args, **kwargs):
            paragraph_texts.append(str(text))
            return ReportLabParagraph(text, *args, **kwargs)

        with patch(
            "production_order_new_api.services.contract_pdf.Paragraph",
            side_effect=capture_paragraph,
        ):
            content = render_contract_pdf({"contractDetails": contract_details}, {})

        assert content.startswith(b"%PDF-")
        return "\n".join(paragraph_texts)

    def test_renderer_uses_fulfillment_text_without_old_warranty_or_percentage(self):
        quality = "按确认参数验收。质保18个月，首年上门，之后寄修。"
        payment = "合同生效付20%，到货付50%，验收付25%，一年后付5%。"
        text = self.render_paragraph_text({
            "warrantyStatus": "有", "warrantyYears": 2,
            "sectionOverrides": {"section2": quality},
            "payment": {"mode": "manual", "advancePercent": 30, "manualTerm": payment},
            "delivery": {"leadTimeText": "发货日期：按客户书面通知分两批交付。"},
            "internal": {"reviewNote": "内部说明不外发", "otherNote": "其他内部说明不外发"},
        })
        self.assertIn(quality, text)
        self.assertIn(payment, text)
        self.assertIn("按客户书面通知分两批交付", text)
        self.assertNotIn("质保2年", text)
        self.assertNotIn("30.00%", text)
        self.assertNotIn("内部说明不外发", text)
        self.assertNotIn("其他内部说明不外发", text)

    def test_renderer_uses_manual_amount_for_total_uppercase_and_payment_terms(self):
        text = self.render_paragraph_text({
            "contractAmountOverride": "15000.50",
            "productLines": [{"productName": "产品", "quantity": 2, "salePrice": 9000}],
            "payment": {"mode": "standard", "advancePercent": 30},
        })
        self.assertIn("壹万伍仟元伍角", text)
        self.assertIn("15000.50", text)
        self.assertIn("4500.15", text)
        self.assertIn("10500.35", text)
        self.assertIn("18000", text)

    def test_renderer_produces_a_real_pdf_with_crm_template_payload(self):
        paragraph_texts = []

        def capture_paragraph(text, *args, **kwargs):
            paragraph_texts.append(str(text))
            return ReportLabParagraph(text, *args, **kwargs)

        with patch(
            "production_order_new_api.services.contract_pdf.Paragraph",
            side_effect=capture_paragraph,
        ):
            content = render_contract_pdf({
                "name": "智慧教室项目",
                "customerName": "测试学校",
                "ourAmount": "999999.00",
                "contractSigningDate": "2026-09-02",
                "contractType": "标准合同",
                "signingCompany": "杭州迈杰教育科技有限公司",
                "auxiliaryExpenses": [],
                "contractDetails": {
                    "contractNo": "LOCAL-PDF-001",
                    "buyerName": "测试学校有限公司",
                    "amountUppercase": "错误的大写金额",
                    "productLines": [{
                        "productName": "智慧黑板",
                        "specModel": "86英寸",
                        "unit": "台",
                        "quantity": 1,
                        "unitPrice": 18000,
                        "amount": 1,
                        "taxRate": 13,
                        "brandModel": "迈杰",
                    }],
                    "payment": {"mode": "standard", "advancePercent": 30},
                    "delivery": {
                        "date": "2026-09-30",
                        "standardLeadDays": 15,
                        "leadTimeText": "分批交付并提前联系",
                        "address": "杭州市测试学校",
                        "packageRequirement": "防潮木箱包装",
                        "transportRequirement": "专车运输，禁止倒置",
                    },
                },
            },
            {
                "companyName": "杭州迈杰教育科技有限公司",
                "taxNumber": "91330110685829101A",
                "bankName": "招商银行杭州支行",
                "bankAccount": "571905866410606",
            },
            )

        self.assertTrue(content.startswith(b"%PDF-"))
        self.assertGreater(len(content), 5000)
        rendered_text = "\n".join(paragraph_texts)
        self.assertIn("壹万捌仟元整", rendered_text)
        self.assertNotIn("错误的大写金额", rendered_text)
        self.assertIn("交货日期：2026/9/30", rendered_text)
        self.assertIn("标准货期：15天", rendered_text)
        self.assertIn("交货时间说明：分批交付并提前联系", rendered_text)
        self.assertIn("包装要求：防潮木箱包装", rendered_text)
        self.assertIn("运输要求：专车运输，禁止倒置", rendered_text)

    def test_renderer_uses_literal_delivery_text_without_legacy_prefixes(self):
        texts = []
        def capture(text, *args, **kwargs):
            texts.append(str(text))
            return ReportLabParagraph(text, *args, **kwargs)
        with patch("production_order_new_api.services.contract_pdf.Paragraph", side_effect=capture):
            render_contract_pdf({
                "contractDetails": {"delivery": {
                    "date": "", "standardLeadDays": "",
                    "leadTimeText": "发货日期：客户进行预付款后45天内完成发货。",
                }},
            }, {})
        text = "\n".join(texts)
        self.assertIn("发货日期：客户进行预付款后45天内完成发货。", text)
        self.assertNotIn("标准货期：", text)
        self.assertNotIn("交货时间说明：", text)

    def test_renderer_does_not_use_top_level_amount_without_product_lines(self):
        paragraph_texts = []

        def capture_paragraph(text, *args, **kwargs):
            paragraph_texts.append(str(text))
            return ReportLabParagraph(text, *args, **kwargs)

        with patch(
            "production_order_new_api.services.contract_pdf.Paragraph",
            side_effect=capture_paragraph,
        ):
            content = render_contract_pdf({
                "ourAmount": "999.00",
                "contractDetails": {
                    "amountUppercase": "错误的大写金额",
                    "productLines": [],
                },
            }, {})

        self.assertTrue(content.startswith(b"%PDF-"))
        rendered_text = "\n".join(paragraph_texts)
        self.assertIn("零元整", rendered_text)
        self.assertNotIn("玖佰玖拾玖元整", rendered_text)
        self.assertNotIn("错误的大写金额", rendered_text)

    def test_renderer_leaves_unset_contract_fields_blank(self):
        rendered_text = self.render_paragraph_text({
            "buyerName": "空白字段回归甲方",
            "buyerBusinessInfo": {
                "bankName": "",
                "taxNumber": "",
                "bankAccount": "",
            },
            "sellerBusinessInfo": {
                "bankName": "",
                "taxNumber": "",
                "bankAccount": "",
            },
        })

        self.assertNotIn(
            "待填写",
            rendered_text,
            "unset contract fields must render as blank text in both preview and export",
        )
        for label in ("开户银行：", "税号：", "账号："):
            self.assertGreaterEqual(
                rendered_text.count(label),
                2,
                f"both buyer and seller signature blocks must retain the {label} label",
            )

    def test_renderer_applies_warranty_status_and_legacy_inference(self):
        warranted = self.render_paragraph_text({
            "warrantyStatus": "有",
            "warrantyYears": 3,
        })
        self.assertIn("质保3年。", warranted)

        legacy = self.render_paragraph_text({"warrantyYears": "6"})
        self.assertIn("质保6年。", legacy)

        no_warranty = self.render_paragraph_text({
            "warrantyStatus": "无",
            "warrantyYears": 8,
        })
        self.assertNotIn("质保8年。", no_warranty)

        no_warranty_token = self.render_paragraph_text({
            "warrantyStatus": "无",
            "warrantyYears": 8,
            "sectionOverrides": {"section2": "质保约定：〔warrantyYears〕"},
        })
        self.assertIn("质保约定：无质保", no_warranty_token)
        self.assertNotIn("质保约定：待填写", no_warranty_token)

        invalid_years = self.render_paragraph_text({
            "warrantyStatus": "有",
            "warrantyYears": 0,
        })
        self.assertNotIn("质保0年。", invalid_years)

    def test_renderer_prefers_override_then_snapshot_then_current_template(self):
        ensure_default_settings()
        configured = DEFAULT_BY_KEY["contract_template"].copy()
        configured["sectionTemplates"] = {
            **DEFAULT_BY_KEY["contract_template"]["sectionTemplates"],
            "section6": "当前模板争议条款：〔contractNo〕",
        }
        update_setting("contract_template", configured, actor="模板管理员")

        current = self.render_paragraph_text({"contractNo": "CURRENT-001"})
        self.assertIn("当前模板争议条款：CURRENT-001", current)

        snapshotted = self.render_paragraph_text({
            "contractNo": "SNAPSHOT-001",
            "templateSnapshot": {
                "version": "SNAPSHOT-1",
                "templateName": "历史模板",
                "sectionTemplates": {"section6": "历史快照争议条款：〔contractNo〕"},
            },
        })
        self.assertIn("历史快照争议条款：SNAPSHOT-001", snapshotted)
        self.assertNotIn("当前模板争议条款：SNAPSHOT-001", snapshotted)

        overridden = self.render_paragraph_text({
            "contractNo": "OVERRIDE-001",
            "templateSnapshot": {
                "sectionTemplates": {"section6": "历史快照争议条款"},
            },
            "sectionOverrides": {"section6": "订单改写争议条款：〔contractNo〕"},
        })
        self.assertIn("订单改写争议条款：OVERRIDE-001", overridden)
        self.assertNotIn("历史快照争议条款", overridden)
