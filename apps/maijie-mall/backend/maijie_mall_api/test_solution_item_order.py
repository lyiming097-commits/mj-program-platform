"""Manual ranks round-trip through existing APIs and real Excel workbooks."""
import io
import json
from copy import deepcopy

from django.test import RequestFactory, TestCase
from openpyxl import load_workbook

from ._test_draft_client import with_current_draft_revision
from .api_utils import current_user
from .models import Opportunity, Solution
from .views_sales import export_solution, solution_working_draft, solutions
from .views_templates import solution_template_working_draft, solution_templates


class SolutionItemOrderTests(TestCase):
    def request(self, method, path, payload=None):
        payload = with_current_draft_revision(payload, path, "manual-order-admin")
        factory = RequestFactory()
        request = (factory.get(path, data=payload or {}) if method == "get"
                   else getattr(factory, method)(path, json.dumps(payload or {}), content_type="application/json"))
        request.auth_user_id = "manual-order-admin"
        request.auth_user_name = "排序隔离测试"
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = True
        return request

    def data(self, response, status=200):
        body = json.loads(response.content)
        self.assertEqual(response.status_code, status, body)
        return body["data"]

    @staticmethod
    def rows(project):
        return [{
            "quantity": 2, "unit_price": 200, "a1_unit_price": 100,
            "cost_price": 100, "actual_factory_unit_price": 150,
            "dealer_unit_price": 200, "bid_unit_price": 200,
            "classroom_type": "教室一" if project else "默认教室", "sort_order": rank,
            "snapshot_json": {
                "name": name, "model": f"ORDER-{rank}", "unit": "台",
                "_solution_manual_order": rank,
                "category_path": ["自有产品", "原始商品分类"],
                "classroom_category": {"group_key": "equipment", "group_name": "设备",
                                       "child_key": "display", "child_name": "显示设备"},
            },
        } for rank, name in enumerate(["顺序丙", "顺序甲", "顺序乙"])]

    def assert_order(self, rows):
        self.assertEqual([row["snapshot_json"]["name"] for row in rows], ["顺序丙", "顺序甲", "顺序乙"])
        self.assertEqual([row["snapshot_json"]["_solution_manual_order"] for row in rows], [0, 1, 2])
        self.assertEqual([float(row["quantity"]) for row in rows], [2, 2, 2])
        self.assertEqual([float(row["a1_unit_price"]) for row in rows], [100, 100, 100])
        for row in rows:
            self.assertEqual(row["snapshot_json"]["category_path"], ["自有产品", "原始商品分类"])

    def test_template_draft_save_copy_and_instantiate_preserve_order(self):
        for scope in ("company", "personal"):
            for project in (False, True):
                with self.subTest(scope=scope, project=project):
                    template = self.data(solution_templates(self.request("post", "/solution-templates", {
                        "name": "排序模板", "scope": scope, "business_type": "project" if project else "product",
                    })), 201)
                    path = f"/solution-templates/{template['id']}"
                    payload = {**template["payload"], "items": self.rows(project)}
                    self.data(solution_template_working_draft(self.request("put", path + "/working-draft", payload), template["id"]))
                    draft = self.data(solution_template_working_draft(self.request("get", path + "/working-draft"), template["id"]))
                    self.assert_order(draft["payload"]["items"])
                    saved = self.data(solution_templates(self.request("put", path, {"name": "已排序", "payload": payload}), template_id=template["id"]))
                    self.assert_order(saved["payload"]["items"])
                    copied = self.data(solution_templates(self.request("post", "/solution-templates", {
                        "name": "复制排序模板", "scope": "personal", "source_template_id": template["id"],
                    })), 201)
                    self.assert_order(copied["payload"]["items"])
                    owner = current_user(self.request("get", "/auth/me"))
                    opportunity = Opportunity.objects.create(name="隔离项目", owner=owner, order_type="项目销售" if project else "产品销售")
                    instantiated = self.data(solution_templates(self.request("post", path + "/instantiate", {
                        "opportunity_id": opportunity.id,
                    }), template_id=template["id"], action="instantiate"), 201)
                    self.assert_order(instantiated["items"])

    def test_solution_draft_version_copy_and_excel_keep_order(self):
        for project in (False, True):
            with self.subTest(project=project):
                owner = current_user(self.request("get", "/auth/me"))
                opportunity = Opportunity.objects.create(name="隔离方案", owner=owner, order_type="项目销售" if project else "产品销售")
                solution = Solution.objects.create(opportunity=opportunity, created_by=owner, name="排序方案", version_no=0)
                path = f"/solutions/{solution.id}"
                payload = {"items": self.rows(project), "roomCounts": {"教室一": 1} if project else {}}
                self.data(solution_working_draft(self.request("put", path + "/working-draft", payload), solution.id))
                draft = self.data(solution_working_draft(self.request("get", path + "/working-draft"), solution.id))
                self.assert_order(draft["payload"]["items"])
                export_query = {"sections": "products,classrooms", "use_working_draft": "1",
                                "_draft_revision": draft["revision"]}
                self.assert_excel_order(export_solution(self.request("get", path + "/export", export_query), solution.id))
                version_payload = {"items": deepcopy(payload["items"]), "change_description": "手工排序",
                                   "classroom_configs": {"教室一": {"count": 1}} if project else {}}
                version = self.data(solutions(self.request("post", path + "/versions", version_payload), solution_id=solution.id, action="versions"), 201)
                self.assert_order(version["items"])
                self.assert_excel_order(export_solution(self.request("get", f"/solutions/{version['id']}/export", {"sections": "products,classrooms"}), version["id"]))
                copied = self.data(solutions(self.request("post", f"/solutions/{version['id']}/copy"), solution_id=version["id"], action="copy"), 201)
                reopened = self.data(solutions(self.request("get", f"/solutions/{copied['id']}"), solution_id=copied["id"]))
                self.assert_order(reopened["items"])

    def assert_excel_order(self, response):
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(io.BytesIO(response.content))
        sequences = []
        for sheet in workbook.worksheets:
            names = [value for row in sheet.iter_rows(values_only=True) for value in row
                     if value in {"顺序丙", "顺序甲", "顺序乙"}]
            if names:
                sequences.append(names)
        self.assertTrue(sequences, workbook.sheetnames)
        for sequence in sequences:
            self.assertEqual(sequence, ["顺序丙", "顺序甲", "顺序乙"])
