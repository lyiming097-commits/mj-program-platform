from ._test_draft_client import with_current_draft_revision
import ast
import io
import json
import operator
import re
from decimal import Decimal

from django.test import RequestFactory, TestCase
from openpyxl import load_workbook
from openpyxl.utils.cell import range_boundaries

from .api_utils import ApiError
from .models import AppUser, Opportunity, Solution, SolutionItem
from .views_internal import _crm_amount_output, _current_solution_amount_breakdowns
from .views_sales import (
    _auxiliary_solution_total, _normalize_auxiliary_fees, _recalculate,
    export_solution, solution_working_draft, solutions,
)
from .views_templates import _normalize_template_payload


def excel_cell_value(sheet, coordinate):
    """Evaluate the arithmetic, SUM, SUMPRODUCT and IFERROR emitted here.

    Read formulas from the exported workbook so tests can change input cells
    and check recalculation, rather than duplicating the pricing formulas.
    """
    value = sheet[coordinate].value
    if not isinstance(value, str) or not value.startswith("="):
        return Decimal(str(value or 0))
    ranges = {}

    def replace_range(match):
        name = f"range_{len(ranges)}"
        left, top, right, bottom = range_boundaries(match.group())
        ranges[name] = [
            excel_cell_value(sheet, cell.coordinate)
            for row in sheet.iter_rows(min_row=top, max_row=bottom, min_col=left, max_col=right)
            for cell in row
        ]
        return name

    def replace_sheet_reference(match):
        target = sheet.parent[match.group(1).replace("''", "'")]
        coordinate = match.group(2)
        name = f"range_{len(ranges)}"
        if ":" in coordinate:
            left, top, right, bottom = range_boundaries(coordinate)
            ranges[name] = [excel_cell_value(target, cell.coordinate)
                            for row in target.iter_rows(min_row=top, max_row=bottom, min_col=left, max_col=right)
                            for cell in row]
        else:
            ranges[name] = excel_cell_value(target, coordinate)
        return name

    expression = re.sub(r"'((?:[^']|'')+)'!([A-Z]+[0-9]+(?::[A-Z]+[0-9]+)?)", replace_sheet_reference, value[1:].replace("$", ""))
    expression = re.sub(r"[A-Z]+[0-9]+:[A-Z]+[0-9]+", replace_range, expression)
    operations = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}

    def evaluate(node):
        if isinstance(node, ast.Constant):
            return Decimal(str(node.value))
        if isinstance(node, ast.Name):
            return ranges[node.id] if node.id in ranges else excel_cell_value(sheet, node.id)
        if isinstance(node, ast.BinOp):
            return operations[type(node.op)](evaluate(node.left), evaluate(node.right))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id == "IFERROR":
                try:
                    return evaluate(node.args[0])
                except ArithmeticError:
                    return evaluate(node.args[1])
            values = [evaluate(arg) for arg in node.args]
            if node.func.id == "SUM":
                return sum((sum(value) if isinstance(value, list) else value for value in values), Decimal(0))
            if node.func.id == "SUMPRODUCT":
                return sum((left * right for left, right in zip(*values, strict=True)), Decimal(0))
        raise AssertionError(f"Unsupported Excel expression: {ast.dump(node)}")

    return evaluate(ast.parse(expression, mode="eval").body)


class ManualAuxiliaryFeesTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.owner = AppUser.objects.create(auth_user_id="manual-fee-owner", name="费用测试负责人")
        self.opportunity = Opportunity.objects.create(
            owner=self.owner, created_by=self.owner, name="手填费用项目", customer_name="测试客户", order_type="产品销售",
        )
        self.fees = {"mode": "manual", "items": [
            {"id": "freight", "key": "freight", "amount": 60.1},
            {"id": "insurance", "key": "other", "name": "保险费", "amount": 40.2},
        ]}
        self.solution = Solution.objects.create(
            opportunity=self.opportunity, created_by=self.owner, name="手填费用方案", auxiliary_fees=self.fees,
            version_no=1, review_status="approved", is_current=True,
        )
        self.rows = []
        for quantity in (Decimal("0.5"), Decimal("2.5")):
            self.rows.append(SolutionItem.objects.create(
                solution=self.solution, snapshot_json={
                    "name": "费用测试产品", "brand": "迈杰", "volume_m3": 200,
                    "installation_fee": 500, "debugging_fee": 300,
                }, quantity=quantity, a1_unit_price=10, cost_price=10,
                actual_factory_unit_price=100, dealer_unit_price=100, bid_unit_price=100,
            ))

    def request(self, method, path, data=None):
        data = with_current_draft_revision(data, path, self.owner.auth_user_id, self.solution)
        if method == "get":
            request = self.factory.get(path, data=data or {})
        else:
            request = getattr(self.factory, method)(path, data=json.dumps(data or {}), content_type="application/json")
        request.auth_user_id = self.owner.auth_user_id
        request.auth_user_name = self.owner.name
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = True
        return request

    def export(self, **query):
        response = export_solution(self.request("get", "/exports/solutions", {
            "sections": "products", "product_field_mode": "full", **query,
        }), self.solution.id)
        self.assertEqual(response.status_code, 200, response.content[:200])
        return load_workbook(io.BytesIO(response.content))["产品清单"]

    def test_manual_costs_survive_recalculation_and_quantity_changes(self):
        _recalculate(self.solution)
        self.solution.refresh_from_db()
        self.assertEqual(self.solution.total_cost, Decimal("130.30"))
        self.assertEqual(self.solution.total_amount, Decimal("400.30"))
        self.assertEqual(self.solution.sales_margin_rate, Decimal("56.5667"))
        self.assertEqual(_auxiliary_solution_total(self.solution.auxiliary_fees, self.solution), Decimal("100.30"))
        self.rows[0].quantity = Decimal("10")
        self.rows[0].save(update_fields=["quantity"])
        _recalculate(self.solution)
        self.assertEqual(_auxiliary_solution_total(self.solution.auxiliary_fees, self.solution), Decimal("100.30"))
        self.assertEqual([row["name"] for row in self.solution.auxiliary_fees["items"]], ["运费", "保险费"])

    def test_blank_zero_and_duplicate_fee_names_preserve_amounts(self):
        value = _normalize_auxiliary_fees({"mode": "manual", "items": [
            {"key": "other", "name": "运输费", "amount": None},
            {"key": "other", "name": "运输费", "amount": 0},
            {"key": "other", "name": "运输费", "amount": 1.23},
        ]})
        self.assertEqual([row["amount"] for row in value["items"]], [None, 0, 1.23])
        self.assertEqual(_auxiliary_solution_total(value), Decimal("1.23"))
        self.assertEqual(_normalize_auxiliary_fees(value), value)
        self.assertEqual(_auxiliary_solution_total({"mode": "manual", "items": []}), Decimal("0.00"))

    def test_invalid_amount_or_missing_custom_name_is_rejected(self):
        for amount in (-1, "abc", "NaN", "Infinity"):
            with self.subTest(amount=amount), self.assertRaises(ApiError):
                _normalize_auxiliary_fees({"mode": "manual", "items": [{"key": "freight", "amount": amount}]})
        with self.assertRaises(ApiError):
            _normalize_auxiliary_fees({"mode": "manual", "items": [{"key": "other", "name": "", "amount": 10}]})

    def test_zero_quantity_keeps_fixed_total_for_both_business_types(self):
        self.solution.items.update(quantity=0)
        _recalculate(self.solution)
        self.assertEqual(self.solution.total_cost, Decimal("100.30"))
        self.opportunity.order_type = "项目销售"
        self.opportunity.save(update_fields=["order_type"])
        _recalculate(self.solution)
        self.assertEqual(self.solution.total_cost, Decimal("100.30"))
        self.assertEqual(self.solution.total_amount, Decimal("100.30"))

    def test_crm_breakdown_uses_same_manual_total(self):
        _recalculate(self.solution)
        result = _current_solution_amount_breakdowns([self.opportunity.id])[self.opportunity.id]
        self.assertEqual(result["auxiliary_fee_total"], Decimal("100.30"))
        self.assertEqual(result["a1_total"], Decimal("30.00"))
        output = _crm_amount_output("crm-fee-project", [self.opportunity], {self.opportunity.id: result})
        self.assertEqual(output["grossProfit"], 169.7)

    def test_full_export_keeps_manual_fees_only_in_scheme_totals(self):
        sheet = self.export()
        self.assertEqual(sheet["K3"].value, 0)
        self.assertEqual(sheet["K4"].value, 0)
        self.assertEqual(sheet["L3"].value, "=(I3+K3)*H3")
        self.assertEqual(sheet["N3"].value, "=IFERROR((M3*H3-L3)/(M3*H3)*100,0)")
        self.assertEqual(sheet["K5"].value, 100.3)
        self.assertEqual(sheet["L5"].value, "=SUM(L3:L4)+K5")
        self.assertEqual(sheet["N5"].value, "=IFERROR((M5-L5)/M5*100,0)")

    def test_selected_export_keeps_scheme_fees_without_allocating_to_rows(self):
        sheet = self.export(item_ids=str(self.rows[0].id))
        self.assertEqual(sheet["K3"].value, 0)
        self.assertEqual(sheet["H3"].value, 0.5)
        self.assertEqual(sheet["K4"].value, 100.3)
        self.assertEqual(sheet["L4"].value, "=SUM(L3:L3)+K4")

    def test_export_with_hidden_fee_column_still_counts_scheme_cost_once(self):
        sheet = self.export(product_fields="quantity,a1_unit_price,cost_subtotal,actual_factory_price,sales_margin_rate")
        self.assertEqual(sheet["C5"].value, "=SUM(C3:C4)+100.30")
        self.assertEqual(sheet["E5"].value, "=IFERROR((D5-C5)/D5*100,0)")

    def test_empty_product_export_retains_scheme_fee_total(self):
        self.solution.items.all().delete()
        sheet = self.export()
        self.assertEqual(sheet["K3"].value, 100.3)
        self.assertEqual(sheet["L3"].value, "=0+K3")
        self.assertEqual(excel_cell_value(sheet, "L3"), Decimal("100.3"))

    def test_full_export_recalculates_when_excel_quantities_and_prices_change(self):
        sheet = self.export()
        self.assertEqual(excel_cell_value(sheet, "L3"), Decimal("5"))
        self.assertEqual(excel_cell_value(sheet, "L4"), Decimal("25"))
        self.assertEqual(excel_cell_value(sheet, "L5"), Decimal("130.3"))
        self.assertAlmostEqual(float(excel_cell_value(sheet, "N5")), (300 - 130.3) / 300 * 100)
        sheet["H3"] = 2
        self.assertEqual(excel_cell_value(sheet, "L3"), Decimal("20"))
        self.assertEqual(excel_cell_value(sheet, "M5"), Decimal("450"))
        self.assertEqual(excel_cell_value(sheet, "L5"), Decimal("145.3"))
        sheet["I3"] = 20
        sheet["M3"] = 120
        self.assertEqual(excel_cell_value(sheet, "L3"), Decimal("40"))
        self.assertAlmostEqual(float(excel_cell_value(sheet, "N3")), (240 - 40) / 240 * 100)
        self.assertEqual(excel_cell_value(sheet, "L5"), Decimal("165.3"))
        self.assertEqual(excel_cell_value(sheet, "M5"), Decimal("490"))
        sheet["K5"] = 5
        self.assertEqual(excel_cell_value(sheet, "L5"), Decimal("70"))
        self.assertAlmostEqual(float(excel_cell_value(sheet, "N5")), (490 - 70) / 490 * 100)
        sheet["H3"] = 0
        sheet["H4"] = 0
        self.assertEqual(excel_cell_value(sheet, "L3"), Decimal("0"))
        self.assertEqual(excel_cell_value(sheet, "N3"), Decimal("0"))
        self.assertEqual(excel_cell_value(sheet, "L5"), Decimal("5"))
        self.assertEqual(excel_cell_value(sheet, "N5"), Decimal("0"))

    def test_legacy_unit_fees_and_totals_follow_decimal_quantity_edits(self):
        self.solution.auxiliary_fees = {
            "distanceKm": 2, "freightUnitPrice": 5,
            "items": [{"key": "freight", "enabled": True, "responsibility": "solution"}],
        }
        self.solution.save(update_fields=["auxiliary_fees"])
        self.solution.items.update(snapshot_json={"name": "带运费产品", "brand": "迈杰", "volume_m3": 2})
        sheet = self.export()
        self.assertEqual(sheet["K3"].value, 20)
        self.assertEqual(excel_cell_value(sheet, "L3"), Decimal("15"))
        self.assertEqual(excel_cell_value(sheet, "L5"), Decimal("90"))
        sheet["H3"] = 1.25
        self.assertEqual(excel_cell_value(sheet, "L3"), Decimal("37.5"))
        self.assertEqual(excel_cell_value(sheet, "K5"), Decimal("75"))
        self.assertEqual(excel_cell_value(sheet, "L5"), Decimal("112.5"))
        self.assertEqual(excel_cell_value(sheet, "M5"), Decimal("375"))
        self.assertEqual(excel_cell_value(sheet, "N5"), Decimal("70"))

    def test_export_respects_zero_a1_without_using_old_cost_price(self):
        self.rows[0].a1_unit_price = 0
        self.rows[0].save(update_fields=["a1_unit_price"])
        sheet = self.export()
        self.assertEqual(sheet["I3"].value, 0)
        self.assertEqual(excel_cell_value(sheet, "L3"), Decimal("0"))
        self.assertEqual(excel_cell_value(sheet, "I5"), Decimal("25"))
        self.assertEqual(excel_cell_value(sheet, "L5"), Decimal("125.3"))

    def test_selected_fields_remain_editable_without_quantity_or_fee_columns(self):
        for fields in (
            "quantity,a1_unit_price,cost_subtotal,actual_factory_price,sales_margin_rate",
            "a1_unit_price,cost_subtotal,actual_factory_price,sales_margin_rate",
        ):
            with self.subTest(fields=fields):
                sheet = self.export(product_fields=fields)
                columns = {cell.value: cell.column_letter for cell in sheet[2]}
                cost = columns["成本小计"]
                quote = columns["业务员报价"]
                self.assertEqual(excel_cell_value(sheet, f"{cost}5"), Decimal("130.3"))
                sheet[f"{columns['A1单价']}3"] = 20
                sheet[f"{quote}3"] = 120
                if "数量" in columns:
                    sheet[f"{columns['数量']}3"] = 2
                    expected_cost, expected_quote = Decimal("165.3"), Decimal("490")
                else:
                    expected_cost, expected_quote = Decimal("135.3"), Decimal("310")
                self.assertEqual(excel_cell_value(sheet, f"{cost}5"), expected_cost)
                self.assertEqual(excel_cell_value(sheet, f"{quote}5"), expected_quote)
                self.assertAlmostEqual(
                    float(excel_cell_value(sheet, f"{columns['业务员毛利率']}5")),
                    float((expected_quote - expected_cost) / expected_quote * 100),
                )

    def test_working_draft_and_saved_version_keep_manual_details(self):
        payload = {"items": [{
            "snapshot_json": {"name": "已录入产品", "brand": "迈杰"},
            "quantity": 3, "a1_unit_price": 10, "actual_factory_unit_price": 100,
            "dealer_unit_price": 100, "bid_unit_price": 100,
        }], "auxiliaryFees": self.fees}
        draft = solution_working_draft(self.request("put", "/working-draft", payload), self.solution.id)
        self.assertEqual(draft.status_code, 200, draft.content)
        resumed = solution_working_draft(self.request("get", "/working-draft"), self.solution.id)
        self.assertEqual(json.loads(resumed.content)["data"]["payload"]["auxiliaryFees"], self.fees)
        version = solutions(self.request("post", "/versions", {
            "items": payload["items"], "auxiliary_fees": self.fees, "change_description": "手填费用",
        }), self.solution.id, action="versions")
        self.assertEqual(version.status_code, 201, version.content)
        saved = Solution.objects.get(pk=json.loads(version.content)["data"]["id"])
        self.assertEqual(saved.auxiliary_fees["mode"], "manual")
        self.assertEqual(saved.total_cost, Decimal("130.30"))
        self.assertEqual(saved.auxiliary_fees["items"][1]["name"], "保险费")

    def test_template_keeps_manual_fee_rows(self):
        payload = _normalize_template_payload({"items": [], "auxiliaryFees": self.fees}, name="产品模板", business_type="product")
        self.assertEqual(payload["auxiliaryFees"], _normalize_auxiliary_fees(self.fees))
