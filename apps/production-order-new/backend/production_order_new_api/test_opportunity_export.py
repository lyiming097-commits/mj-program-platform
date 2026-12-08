import io
import json
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from django.test import RequestFactory, TestCase

from .api.crm_parity import crm_parity
from .api.opportunity_export import SHEET_NS
from .crm_client import CrmProjectClientError
from .models import ContractRegister, OpportunityWorkflow


class OpportunityDirectoryExportTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.proxy = self.enterContext(patch("production_order_new_api.api.opportunity_export.proxy_crm_parity_request"))
        self.enterContext(patch("production_order_new_api.api.crm_parity.extract_request_auth_token", return_value="effective-user-token"))
        active = {"id": "OPP-1", "name": "学校建设", "customerName": "测试学校", "stage": "方案渗透", "status": "进行中", "owner": "测试员工", "departments": [{"name": "华东"}], "customerProvince": "江苏省", "projectTime": "2026-10", "projectSituation": "主动项目", "orderType": "项目销售", "integrationWorkTypes": ["工程", "设备"], "starred": True, "ourAmount": 20000, "totalAmount": 30000, "probability": 60}
        self.items = [active, {**active, "id": "OPP-2", "name": "失败项目", "status": "失败/放弃"}, {**active, "id": "OPP-3", "name": "另一个阶段", "stage": "挂网投标", "projectTime": "2025-01", "starred": False}, {**active, "id": "OPP-4", "name": '=HYPERLINK("https://invalid.test")', "stage": "在跟线索", "ourAmount": None, "probability": None}]
        self.proxy.return_value = {"statusCode": 200, "contentType": "application/json", "body": json.dumps({"items": self.items}, ensure_ascii=False).encode()}

    def request(self, **params):
        return crm_parity(self.factory.get("/crm-parity/opportunities/export", {"view": "list", **params}, HTTP_X_REQUEST_ID="export-check"), "opportunities/export")

    def rows(self, response):
        self.assertEqual(response.status_code, 200)
        with ZipFile(io.BytesIO(response.content)) as archive:
            self.assertIsNone(archive.testzip())
            for path in archive.namelist():
                ET.fromstring(archive.read(path))
            sheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        self.assertEqual(sheet.findall(f".//{{{SHEET_NS}}}f"), [])
        rows = []
        for row in sheet.findall(f".//{{{SHEET_NS}}}row"):
            cells = []
            for cell in row:
                value = cell.find(f"{{{SHEET_NS}}}v")
                text = cell.find(f"{{{SHEET_NS}}}is/{{{SHEET_NS}}}t")
                cells.append(float(value.text) if value is not None else text.text)
            rows.append(cells)
        return rows

    def test_failed_status_uses_displayed_stage_and_effective_user_scope(self):
        rows = self.rows(self.request(stages="失败/放弃"))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][1], "失败项目")
        self.assertEqual(rows[1][4], "失败/放弃")
        self.proxy.assert_called_once_with("opportunities", "effective-user-token", method="GET", query_string="view=list", request_id="export-check", timeout_seconds=60.0)
        rows = self.rows(self.request(stages="方案渗透"))
        self.assertEqual([row[1] for row in rows[1:]], ["学校建设"])

    def test_multi_stage_includes_failed_and_active_records(self):
        rows = self.rows(self.request(stages="方案渗透,失败/放弃"))
        self.assertEqual([row[1] for row in rows[1:]], ["学校建设", "失败项目"])

    def test_filter_combination_and_numeric_cells_match_list(self):
        rows = self.rows(self.request(stages="方案渗透,挂网投标", year="2026", months="10,11", department="华东", owner="测试员工", province="江苏省", orderType="项目销售", integrationWorkPreset="工程,设备", projectSituations="主动项目", name="学校", customerName="学校", q="建设", starred="1"))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][9], "工程+设备")
        self.assertEqual(rows[1][12:16], [30000, 20000, 0.6, 12000])
        self.assertEqual(len(self.rows(self.request(year="2026", months="11"))), 1)

    def test_missing_values_and_formula_text_remain_literal(self):
        response = self.request(stages="在跟线索")
        rows = self.rows(response)
        self.assertEqual(rows[1][1], '=HYPERLINK("https://invalid.test")')
        self.assertEqual(rows[1][13:16], ["—", "—", "—"])
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_each_filter_excludes_nonmatching_records(self):
        for params in ({"owner": "其他"}, {"province": "山东省"}, {"department": "其他部门"}, {"orderType": "产品销售"}, {"projectSituations": "被动项目"}, {"integrationWorkPreset": "工程,家具"}, {"name": "无匹配"}, {"customerName": "无匹配"}, {"q": "无匹配"}):
            with self.subTest(params=params):
                self.assertEqual(len(self.rows(self.request(**params))), 1)

    def test_denial_error_and_invalid_payload_never_export_partial_data(self):
        for status in (401, 403, 503):
            self.proxy.return_value = {"statusCode": status, "contentType": "application/json", "body": b'{"error":"denied"}'}
            self.assertEqual(self.request().status_code, status)
        for body in (b"bad-json", b'{}', b'{"items":{}}'):
            self.proxy.return_value = {"statusCode": 200, "body": body}
            self.assertEqual(self.request().status_code, 502)
        self.proxy.side_effect = CrmProjectClientError("timeout", 504, "CRM_TIMEOUT")
        self.assertEqual(self.request().status_code, 504)

    def test_export_has_no_write_method(self):
        for method in ("post", "put", "patch", "delete"):
            response = crm_parity(getattr(self.factory, method)("/crm-parity/opportunities/export?view=list"), "opportunities/export")
            self.assertEqual(response.status_code, 405)
        self.proxy.assert_not_called()

    def test_contract_binding_uses_local_stage_in_export(self):
        ContractRegister.objects.create(contract_no="EXPORT-LOCAL", name="本地合同", amount=1, owner_user_id="sales", crm_opportunity_id="OPP-2")
        self.assertEqual(len(self.rows(self.request(stages="失败/放弃"))), 2)
        rows = self.rows(self.request(stages="方案渗透"))
        self.assertEqual([row[1] for row in rows[1:]], ["学校建设"])
        workflow = OpportunityWorkflow.objects.create(crm_opportunity_id="OPP-2", owner_user_id="sales")
        for stage, label in (("opportunity_confirmed", "成单确认"), ("preorder", "预订单"), ("formal_order", "正式订单")):
            workflow.stage = stage
            workflow.save()
            rows = self.rows(self.request(stages=label))
            self.assertEqual([row[1] for row in rows[1:]], ["失败项目"])
            self.assertEqual(rows[1][4], label)
            self.assertEqual(len(self.rows(self.request(stages="成单确认"))), 2 if stage == "opportunity_confirmed" else 1)
            self.assertEqual(len(self.rows(self.request())), len(self.items) + 1)

    def test_opportunities_remain_in_crm_stages_without_local_project_column(self):
        self.assertEqual(len(self.rows(self.request(stages="已关联项目"))), 1)
        self.assertEqual([row[1] for row in self.rows(self.request(stages="方案渗透,失败/放弃"))[1:]], ["学校建设", "失败项目"])
        self.assertEqual(len(self.rows(self.request())), len(self.items) + 1)
