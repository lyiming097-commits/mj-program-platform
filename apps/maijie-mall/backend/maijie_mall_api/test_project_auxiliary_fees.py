from ._test_draft_client import with_current_draft_revision
import io
import json
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from openpyxl import load_workbook

from .models import Solution
from .solution_auxiliary_excel import read_auxiliary_fee_sheet
from . import test_manual_auxiliary_fees as manual_fee_tests
from .views_internal import _crm_amount_output, _current_solution_amount_breakdowns
from .views_sales import (
    _auxiliary_solution_total, _normalize_auxiliary_fees, _recalculate,
    _solution_actual_factory_total, export_solution, import_solution,
    solution_working_draft, solutions,
)
from .views_templates import _normalize_template_payload


class ProjectAuxiliaryFeesTests(TestCase):
    request = manual_fee_tests.ManualAuxiliaryFeesTests.request

    def setUp(self):
        manual_fee_tests.ManualAuxiliaryFeesTests.setUp(self)
        self.opportunity.order_type = "项目销售"
        self.opportunity.save(update_fields=["order_type"])
        self.solution.classroom_configs = {"教室一": {"count": 2}, "教室二": {"count": 3}}
        self.solution.bid_price = Decimal("1020")
        self.solution.save(update_fields=["classroom_configs", "bid_price"])
        for row, room in zip(self.rows, ("教室一", "教室二")):
            row.classroom_type = room
            row.dealer_unit_price = Decimal("120")
            row.snapshot_json["classroom_category"] = {
                "group_key": "equipment", "group_name": "设备",
                "child_key": "display", "child_name": "显示设备",
            }
            row.save(update_fields=["classroom_type", "dealer_unit_price", "snapshot_json"])

    def test_fees_count_once_with_multiple_classrooms_and_decimal_quantities(self):
        _recalculate(self.solution)
        self.assertEqual(self.solution.a1_total, Decimal("85.00"))
        self.assertEqual(self.solution.total_cost, Decimal("185.30"))
        self.assertEqual(self.solution.sales_margin_rate, Decimal("78.2000"))
        self.assertEqual(_solution_actual_factory_total(self.solution), Decimal("950.30"))
        self.solution.refresh_from_db()
        self.assertEqual(self.solution.total_cost, Decimal("185.30"))
        self.assertEqual(self.rows[0].a1_unit_price, 10)
        self.solution.classroom_configs["教室二"]["count"] = 6
        _recalculate(self.solution)
        self.assertEqual(_auxiliary_solution_total(self.solution.auxiliary_fees, self.solution), Decimal("100.30"))
        self.assertEqual(self.solution.total_cost, Decimal("260.30"))

    def test_crm_returns_project_fees_and_deducts_them_from_profit(self):
        _recalculate(self.solution)
        breakdown = _current_solution_amount_breakdowns([self.opportunity.id])
        output = _crm_amount_output("project-fees", [self.opportunity], breakdown)
        self.assertTrue(output["auxiliaryFeeApplicable"])
        self.assertEqual(output["auxiliaryFeeTotal"], 100.3)
        self.assertEqual(output["expectedOrderTotal"], 850)
        self.assertEqual(output["a1Total"], 85)
        self.assertEqual(output["grossProfit"], 664.7)
        self.assertEqual(output["grossMarginRate"], 78.2)

    def test_project_working_draft_version_and_template_keep_fee_details(self):
        payload = {"items": [{
            "snapshot_json": row.snapshot_json, "quantity": float(row.quantity),
            "a1_unit_price": 10, "actual_factory_unit_price": 100, "dealer_unit_price": 120,
            "classroom_type": row.classroom_type,
        } for row in self.rows], "auxiliaryFees": self.fees,
            "roomCounts": {"教室一": 2, "教室二": 3}}
        response = solution_working_draft(self.request("put", "/working-draft", payload), self.solution.id)
        self.assertEqual(response.status_code, 200, response.content)
        response = solution_working_draft(self.request("get", "/working-draft"), self.solution.id)
        self.assertEqual(json.loads(response.content)["data"]["payload"]["auxiliaryFees"], self.fees)
        response = solutions(self.request("post", "/versions", {
            "items": payload["items"], "auxiliary_fees": self.fees,
            "classroom_configs": self.solution.classroom_configs, "change_description": "项目费用",
        }), self.solution.id, action="versions")
        self.assertEqual(response.status_code, 201, response.content)
        saved = Solution.objects.get(pk=json.loads(response.content)["data"]["id"])
        self.assertEqual(saved.total_cost, Decimal("185.30"))
        normalized = _normalize_template_payload(payload, name="项目模板", business_type="project")
        self.assertEqual(normalized["auxiliaryFees"], _normalize_auxiliary_fees(self.fees))

    def test_legacy_project_fees_remain_ignored(self):
        self.solution.auxiliary_fees = {"items": [{"key": "freight", "amount": 999, "responsibility": "solution"}]}
        _recalculate(self.solution)
        self.assertEqual(self.solution.total_cost, Decimal("85.00"))
        self.assertEqual(_auxiliary_solution_total(self.solution.auxiliary_fees, self.solution), 0)

    def test_export_formulas_follow_fee_quantity_and_room_count_edits(self):
        response = export_solution(self.request("get", "/export", {
            "sections": "products,classrooms", "project_field_mode": "full",
        }), self.solution.id)
        workbook = load_workbook(io.BytesIO(response.content))
        sheet = workbook["教室列表清单"]
        columns = {cell.value: cell.column_letter for cell in sheet[2]}

        def assert_totals(cost, quote):
            total = sheet.max_row
            value = lambda header: manual_fee_tests.excel_cell_value(sheet, f"{columns[header]}{total}")
            self.assertEqual(value("业务员成本金额"), cost)
            self.assertEqual(value("业务员出货金额"), quote)
            self.assertEqual(value("业务员毛利润"), quote - cost)
            self.assertAlmostEqual(float(value("业务员毛利率")), float((quote - cost) / quote * 100))
            summary = workbook["产品汇总清单"]
            margin_column = next(cell.column_letter for cell in summary[2] if cell.value == "业务员毛利率")
            self.assertAlmostEqual(float(manual_fee_tests.excel_cell_value(summary, f"{margin_column}{summary.max_row}")),
                                   float((quote - cost) / quote * 100))

        assert_totals(Decimal("185.30"), Decimal("850"))
        workbook["辅助费用"]["B3"] = 160.1
        assert_totals(Decimal("285.30"), Decimal("850"))
        room = workbook["教室一"]
        headers = {cell.value: cell.column for cell in room[2]}
        product_row = next(row[0].row for row in room.iter_rows(min_row=3)
                           if row[headers["设备名称"] - 1].value == "费用测试产品")
        room.cell(product_row, headers["单间数量"], 2)
        assert_totals(Decimal("315.30"), Decimal("1150"))
        sheet["C4"] = 1
        assert_totals(Decimal("265.30"), Decimal("650"))

    def test_full_and_minimal_export_reimport_fees_without_creating_extra_classroom(self):
        for mode in ("minimal", "full"):
            with self.subTest(mode=mode):
                response = export_solution(self.request("get", "/export", {
                    "sections": "products,classrooms", "project_field_mode": mode,
                }), self.solution.id)
                self.assertEqual(response.status_code, 200, response.content[:100])
                workbook = load_workbook(io.BytesIO(response.content))
                self.assertIn("辅助费用", workbook.sheetnames)
                fees = read_auxiliary_fee_sheet(workbook)
                self.assertEqual([row["amount"] for row in fees["items"]], [60.1, 40.2])
                self.assertEqual([row["name"] for row in fees["items"]], ["运费", "保险费"])
                self.assertEqual(workbook["辅助费用"]["B5"].value, "=SUM(B3:B4)")
                if mode == "full":
                    for title in ("产品汇总清单", "教室列表清单"):
                        sheet = workbook[title]
                        columns = {cell.value: cell.column for cell in sheet[2]}
                        margin = sheet.cell(sheet.max_row, columns["业务员毛利率"]).value
                        if title == "产品汇总清单":
                            self.assertIn("'辅助费用'!B5", margin)
                        else:
                            self.assertIn("'辅助费用'!B5", sheet.cell(sheet.max_row, columns["业务员成本金额"]).value)
                upload = SimpleUploadedFile("项目费用.xlsx", response.content)
                from .solution_public_fees import public_fee_state
                request = self.factory.post("/import", {"file": upload, "import_mode": "direct",
                    **with_current_draft_revision({}, "/import", self.owner.auth_user_id, self.solution),
                    "auxiliary_fees_revision": public_fee_state(self.solution)["revision"]})
                auth_request = self.request("get", "/import")
                for key in vars(auth_request):
                    if key.startswith("auth_"):
                        setattr(request, key, getattr(auth_request, key))
                imported = import_solution(request, self.solution.id)
                self.assertEqual(imported.status_code, 200, imported.content[:200])
                result = json.loads(imported.content)["data"]
                data = result["payload"]
                self.assertEqual(set(data["roomCounts"]), {"教室一", "教室二"})
                self.assertNotIn("auxiliaryFees", data)
                self.assertEqual(result["public_auxiliary_fees"]["auxiliary_fees"], fees)
