import io
from unittest.mock import patch

from django.test import RequestFactory, TestCase
from openpyxl import load_workbook

from ._test_draft_client import with_current_draft_revision
from .models import AppUser, Category, Opportunity, Product, Solution, SolutionItem, SolutionWorkingDraft
from .serializers import solution_item_out
from .views_sales import export_solution


class SolutionKingdeeCodeTests(TestCase):
    def setUp(self):
        self.user = AppUser.objects.create(auth_user_id="kingdee-export-user", name="金蝶代码测试")
        self.product = Product.objects.create(
            name="代码测试产品", model="CODE-1", kingdee_code="001.02.003",
            category=Category.objects.create(name="设备"),
        )

    def export(self, solution, mode, **extra):
        key = "product_field_mode" if solution.opportunity.order_type == "产品销售" else "project_field_mode"
        extra = with_current_draft_revision(extra, "/exports/solutions", self.user.auth_user_id, solution)
        request = RequestFactory().get("/exports/solutions", {
            "sections": "products,classrooms", key: mode, **extra,
        })
        request.auth_user_id = self.user.auth_user_id
        request.auth_user_name = self.user.name
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = True
        # Image downloads are unrelated to this workbook field regression.
        with patch("maijie_mall_api.product_source.request_product_image", return_value={"body": b""}):
            response = export_solution(request, solution.id)
        self.assertEqual(response.status_code, 200, response.content[:200])
        return load_workbook(io.BytesIO(response.content), data_only=False)

    def test_both_businesses_export_current_codes_only_in_full_mode(self):
        for business in ("产品销售", "项目销售"):
            with self.subTest(business=business):
                opportunity = Opportunity.objects.create(name=business, owner=self.user, order_type=business)
                solution = Solution.objects.create(
                    opportunity=opportunity, created_by=self.user, version_no=1,
                    review_status="approved", classroom_configs={"教室一": {"count": 2}},
                )
                item = SolutionItem.objects.create(
                    solution=solution, product=self.product, classroom_type="教室一", quantity=2.5,
                    a1_unit_price=10, actual_factory_unit_price=15, dealer_unit_price=12, bid_unit_price=15,
                    snapshot_json={"name": self.product.name, "model": self.product.model, "kingdee_code": "OLD"},
                )
                self.assertEqual(solution_item_out(item)["snapshot_json"]["kingdee_code"], "001.02.003")
                minimal = self.export(solution, "minimal")
                for sheet in minimal:
                    self.assertNotIn("金蝶代码", [cell.value for cell in sheet[2]])
                minimal_headers = [cell.value for cell in minimal.worksheets[0][2]]
                self.assertEqual(minimal_headers, [
                    "序号", "设备名称", "参数", "数量", "单位", "品牌",
                    "报价单价" if business == "产品销售" else "预算单价",
                    "报价总价" if business == "产品销售" else "预算总价",
                    "图片", "型号", "定制内容", "定制图片",
                ])
                full = self.export(solution, "full")
                product_sheets = ["产品清单"] if business == "产品销售" else ["教室一", "产品汇总清单"]
                for title in product_sheets:
                    sheet = full[title]
                    headers = [cell.value for cell in sheet[2]]
                    code_column = headers.index("金蝶代码") + 1
                    self.assertEqual(headers.count("金蝶代码"), 1)
                    code_cells = [row[0] for row in sheet.iter_rows(
                        min_row=3, min_col=code_column, max_col=code_column,
                    )]
                    code_cell = next(cell for cell in code_cells if cell.value == "001.02.003")
                    self.assertEqual(code_cell.data_type, "s")
                if business == "项目销售":
                    self.assertNotIn("金蝶代码", [cell.value for cell in full["教室列表清单"][2]])

                # Exporting the personal working draft follows the same code source.
                SolutionWorkingDraft.objects.create(solution=solution, user=self.user, payload={"items": [{
                    "product_id": self.product.id, "snapshot_json": {"name": self.product.name, "kingdee_code": "OLD"},
                    "classroom_type": "教室一", "quantity": 1, "a1_unit_price": 10,
                    "actual_factory_unit_price": 15, "dealer_unit_price": 12, "bid_unit_price": 15,
                }]})
                draft = self.export(solution, "full", use_working_draft="1")
                sheet = draft[product_sheets[0]]
                code_column = [cell.value for cell in sheet[2]].index("金蝶代码") + 1
                self.assertIn("001.02.003", [row[0] for row in sheet.iter_rows(
                    min_row=3, min_col=code_column, max_col=code_column, values_only=True,
                )])

    def test_unlinked_product_keeps_snapshot_code_and_missing_code_stays_blank(self):
        opportunity = Opportunity.objects.create(name="快照代码", owner=self.user, order_type="产品销售")
        solution = Solution.objects.create(opportunity=opportunity, created_by=self.user, version_no=1)
        for name, code in (("临时产品", "0000123"), ("没有代码", "")):
            SolutionItem.objects.create(
                solution=solution, snapshot_json={"name": name, "kingdee_code": code},
                quantity=1, a1_unit_price=10, actual_factory_unit_price=15,
            )
        workbook = self.export(solution, "full")
        sheet = workbook["产品清单"]
        code_column = [cell.value for cell in sheet[2]].index("金蝶代码") + 1
        self.assertEqual(sheet.cell(3, code_column).value, "0000123")
        self.assertEqual(sheet.cell(3, code_column).data_type, "s")
        self.assertIsNone(sheet.cell(4, code_column).value)
