from ._test_draft_client import with_current_draft_revision
import io
import json
import tempfile
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote
from zipfile import ZIP_DEFLATED, ZipFile

from django.test import RequestFactory, TestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook
from openpyxl.drawing.image import Image as WorksheetImage
from PIL import Image as PillowImage

from . import views_sales
from .api_utils import ApiError
from .models import (
    AppUser, Category, Opportunity, Product, Role, Solution, SolutionItem,
    SolutionWorkingDraft, TempProduct,
)
from .views_sales import (
    _create_solution_version,
    _excel_text,
    _number_excel_parameter_text,
    _product_ownership_from_brand,
    export_solution,
    import_solution,
    solution_import_template,
)


class SolutionExcelImportTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = AppUser.objects.create(auth_user_id="excel-import-user", name="Excel 导入用户")
        self.category = Category.objects.create(name="自制设备")

    def mock_archive_prices(self, values):
        from .test_price_lookup import archive_response
        mocked = patch('maijie_mall_api.price_lookup._request_json', side_effect=lambda _path, data:
                       archive_response(data['kingdeeCodes'], values))
        self.addCleanup(mocked.stop)
        return mocked.start()

    def request(self, path, upload, *, import_mode=None):
        return self.request_as(path, upload, self.user, admin=True, import_mode=import_mode)

    def request_as(self, path, upload, user, *, admin=False, import_mode=None):
        data = {"file": upload}
        if import_mode is not None:
            data["import_mode"] = import_mode
        data = with_current_draft_revision(data, path, user.auth_user_id)
        request = self.factory.post(path, data)
        request.auth_user_id = user.auth_user_id
        request.auth_user_name = user.name
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = admin
        return request

    def get_request(self, path):
        request = self.factory.get(path)
        request.auth_user_id = self.user.auth_user_id
        request.auth_user_name = self.user.name
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = True
        return request

    def export_request(self, path, query):
        query = with_current_draft_revision(query, path, self.user.auth_user_id)
        request = self.factory.get(path, query)
        request.auth_user_id = self.user.auth_user_id
        request.auth_user_name = self.user.name
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = True
        return request

    def test_export_parameters_are_numbered_without_duplicate_prefixes(self):
        self.assertEqual(
            _number_excel_parameter_text([
                "参数一",
                "2. 参数二；3、参数三",
                "（4）参数四 5.参数五",
            ]),
            "1.参数一\n2.参数二\n3.参数三\n4.参数四\n5.参数五",
        )

    def test_excel_formula_safety_escape_is_removed_on_import(self):
        for value in ("-左侧开孔", "+加装支架", "@客户确认", "=A1"):
            with self.subTest(value=value):
                self.assertEqual(_excel_text(f"'{value}"), value)
        self.assertEqual(_excel_text("'普通文字"), "'普通文字")

    def test_export_parameters_preserve_slashes_inside_parameter_values(self):
        self.assertEqual(
            _number_excel_parameter_text([
                "椅背： PP镂空透气椅背（炭灰 /灰 /红 /蓝 /绿）",
                "椅轮：60/25 PA万向插轮",
                "网络接口：TCP/IP",
            ]),
            (
                "1.椅背： PP镂空透气椅背（炭灰 /灰 /红 /蓝 /绿）\n"
                "2.椅轮：60/25 PA万向插轮\n"
                "3.网络接口：TCP/IP"
            ),
        )

    def test_export_parameters_never_split_on_slashes(self):
        self.assertEqual(
            _number_excel_parameter_text(
                "椅背：炭灰 /灰 /红 /椅轮：60/25 PA万向插轮"
            ),
            "1.椅背：炭灰 /灰 /红 /椅轮：60/25 PA万向插轮",
        )
        self.assertEqual(_number_excel_parameter_text("保留结尾斜杠/"), "1.保留结尾斜杠/")

    def test_export_parameter_prefixes_do_not_consume_decimal_values(self):
        self.assertEqual(
            _number_excel_parameter_text(
                "参数如下：1.额定功率：1.35W 2.无线频段：2.4GHz\n3.日期：2024-09-01"
            ),
            "1.额定功率：1.35W\n2.无线频段：2.4GHz\n3.日期：2024-09-01",
        )
        self.assertEqual(_number_excel_parameter_text("15英寸\n1.35W"), "1.15英寸\n2.1.35W")

    def test_export_parameters_split_explicit_parameter_labels(self):
        self.assertEqual(
            _number_excel_parameter_text(
                "参数 1：1.规格：2400mm×1200mm / 参数2：2.接口：TCP/IP / 参数 3：3.速度：60/25mm/s"
            ),
            "1.规格：2400mm×1200mm\n2.接口：TCP/IP\n3.速度：60/25mm/s",
        )
        self.assertEqual(
            _number_excel_parameter_text("基础参数 1：保持为正文 / 参数补充说明"),
            "1.基础参数 1：保持为正文 / 参数补充说明",
        )

    def test_project_export_uses_selected_parameter_items_for_every_parameter_mode(self):
        opportunity = Opportunity.objects.create(
            name="逐项参数项目", customer_name="客户", owner=self.user, order_type="项目销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="逐项参数方案",
            created_by=self.user,
            review_status="draft",
            classroom_configs={
                "参数教室": {
                    "count": 1,
                    "categories": [{
                        "key": "equipment", "code": "一、", "name": "设备",
                        "children": [{"key": "computer", "code": "1.2", "name": "电脑设备"}],
                    }],
                },
            },
        )
        product = Product.objects.create(
            name="参数电脑", model="PARAM-EXPORT-1", category=self.category,
            sku="PARAM-EXPORT-1", a1_price=100, guide_price=120, dealer_price=120,
            status="active",
            archive_parameters=[{
                "scheme": "原方案参数", "tender": "原招标参数", "bid": "原投标参数",
            }],
        )
        SolutionItem.objects.create(
            solution=solution,
            product=product,
            classroom_type="参数教室",
            snapshot_json={
                "name": product.name,
                "model": product.model,
                "archive_parameters": product.archive_parameters,
                "import_parameter_resolution": {
                    "version": 2,
                    "source": "item_selection",
                    "selected_items": ["保留参数乙", "保留参数甲"],
                },
                "classroom_category": {
                    "group_key": "equipment", "group_name": "设备",
                    "child_key": "computer", "child_name": "电脑设备",
                },
            },
            quantity=1,
            a1_unit_price=100,
            dealer_unit_price=120,
            actual_factory_unit_price=120,
            bid_unit_price=150,
        )

        for parameter_type in ("scheme", "tender", "bid"):
            with self.subTest(parameter_type=parameter_type):
                response = export_solution(
                    self.export_request(
                        f"/exports/solutions/{solution.id}",
                        {
                            "sections": "products,classrooms",
                            "parameter_type": parameter_type,
                        },
                    ),
                    solution.id,
                )
                workbook = __import__("openpyxl").load_workbook(io.BytesIO(response.content), data_only=True)
                sheet = workbook["参数教室"]
                product_row = next(cell.row for cell in sheet["B"] if cell.value == "参数电脑")
                self.assertEqual(sheet.cell(row=product_row, column=3).value, "1.保留参数乙\n2.保留参数甲")

    def test_product_ownership_is_derived_from_brand_keywords(self):
        for brand in ("迈杰", "迈杰教育", "优学", "优学1", "优学时代", "宝诺", "宝诺科技", "定制", "定制品牌"):
            with self.subTest(brand=brand):
                self.assertEqual(_product_ownership_from_brand(brand), "自有")
        for brand in ("", "英特尔", "艾迪拜特"):
            with self.subTest(brand=brand):
                self.assertEqual(_product_ownership_from_brand(brand), "外购")

    def workbook_file(self, *, project=False):
        workbook = Workbook()
        products = workbook.active
        products.title = "产品清单"
        if project:
            products.title = "一号教室"
            products.append(["一号教室"])
            products.append(["序号", "设备名称", "参数", "数量", "单位", "品牌", "预算单价", "预算总价", "图片", "型号"])
            products.append(["一、设备"])
            products.append(["1.1显示设备"])
            products.append([1, "可匹配屏", "方案参数", 2, "台", "迈杰", 153, 306, "", "P-1"])
            products.append([2, "Excel 未匹配产品", "Excel 参数", 1, "台", "", 60, 60, "", "X-1"])
            products.append(["二、系统集成"])
            products.append([1, "线材附件", "用户填写的线材说明", 1, "项", "定制", 50, 50, "", "定制"])
        else:
            products.append(["序号", "产品名称", "型号", "品牌", "单位", "数量", "A1单价", "推荐出厂价", "实际出厂价", "业务员毛利率", "方案小计"])
            products.append([1, "可匹配屏", "P-1", "迈杰", "台", 3, 100, 120, 130, 23.08, 390])
            products.append([2, "Excel 未匹配产品", "X-1", "", "台", 1, 50, 60, 60, 16.67, 60])
        stream = io.BytesIO()
        workbook.save(stream)
        return SimpleUploadedFile("方案导入.xlsx", stream.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    def workbook_with_rows(self, headers, rows, *, project=False):
        workbook = Workbook()
        products = workbook.active
        products.title = "产品清单"
        products.append(headers)
        for row in rows:
            products.append(row)
        if project:
            rooms = workbook.create_sheet("教室清单")
            rooms.append(["教室名称", "教室数量"])
            rooms.append(["一号教室", 1])
        stream = io.BytesIO()
        workbook.save(stream)
        return SimpleUploadedFile(
            "方案导入.xlsx",
            stream.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    def workbook_with_cell_image(self, *, image_padding=0):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "单元格图片教室"
        sheet.append(["单元格图片教室"])
        sheet.append(["设备名称", "参数", "数量", "单位", "品牌", "预算单价", "预算总价", "图片", "型号"])
        sheet.append(["一、设备"])
        sheet.append(["1.1显示设备"])
        sheet.append(["单元格图片产品", "参数", 1, "台", "品牌", 500, 500, '=_xlfn.DISPIMG("ID_CELL_IMAGE",1)', "CELL-1"])
        source_stream = io.BytesIO()
        workbook.save(source_stream)

        image_stream = io.BytesIO()
        PillowImage.new("RGB", (8, 8), color=(15, 118, 110)).save(image_stream, format="PNG")
        target_stream = io.BytesIO()
        with ZipFile(io.BytesIO(source_stream.getvalue())) as source, ZipFile(target_stream, "w", ZIP_DEFLATED) as target:
            for info in source.infolist():
                target.writestr(info, source.read(info.filename))
            target.writestr(
                "xl/cellimages.xml",
                """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
                <xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
                  xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
                  xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
                  <xdr:pic><xdr:nvPicPr><xdr:cNvPr id="1" name="ID_CELL_IMAGE"/></xdr:nvPicPr>
                    <xdr:blipFill><a:blip r:embed="rId1"/></xdr:blipFill></xdr:pic>
                </xdr:wsDr>""",
            )
            target.writestr(
                "xl/_rels/cellimages.xml.rels",
                """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
                <Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
                  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/cell-image.png"/>
                </Relationships>""",
            )
            target.writestr("xl/media/cell-image.png", image_stream.getvalue() + b"\0" * image_padding)
        return SimpleUploadedFile(
            "单元格图片.xlsx",
            target_stream.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    def customization_workbook(self, colors):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "产品清单"
        headers = ["产品名称", "型号", "数量", "定制内容"] + [
            f"定制图片{index}" for index in range(1, len(colors) + 1)
        ]
        sheet.append(headers)
        sheet.append(["定制测试产品", "CUSTOM-IMPORT", 1, "台面开孔"])
        with tempfile.TemporaryDirectory() as image_root:
            for offset, color in enumerate(colors, 5):
                image_path = Path(image_root) / f"custom-{offset}.png"
                PillowImage.new("RGB", (16, 12), color=color).save(image_path, format="PNG")
                sheet.add_image(WorksheetImage(image_path), sheet.cell(row=2, column=offset).coordinate)
            stream = io.BytesIO()
            workbook.save(stream)
        return SimpleUploadedFile(
            "定制图片导入.xlsx",
            stream.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    def test_import_replaces_old_media_and_cleans_files_when_a_later_image_fails(self):
        opportunity = Opportunity.objects.create(
            name="定制图片清理项目", customer_name="客户", owner=self.user, order_type="产品销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="定制图片清理方案",
            created_by=self.user,
            review_status="draft",
        )
        with tempfile.TemporaryDirectory() as media_root, self.settings(
            MEDIA_ROOT=media_root,
            MEDIA_URL="/maijie-mall-media/",
        ):
            first = import_solution(
                self.request(
                    f"/solutions/{solution.id}/import",
                    self.customization_workbook([(239, 68, 68)]),
                ),
                solution.id,
            )
            self.assertEqual(first.status_code, 200)
            first_url = SolutionWorkingDraft.objects.get(
                solution=solution, user=self.user,
            ).payload["items"][0]["snapshot_json"]["quote_customization"]["attachments"][0]["url"]
            first_path = Path(media_root) / first_url.removeprefix("/maijie-mall-media/")
            self.assertTrue(first_path.is_file())

            second = import_solution(
                self.request(
                    f"/solutions/{solution.id}/import",
                    self.customization_workbook([(37, 99, 235)]),
                ),
                solution.id,
            )
            self.assertEqual(second.status_code, 200)
            second_url = SolutionWorkingDraft.objects.get(
                solution=solution, user=self.user,
            ).payload["items"][0]["snapshot_json"]["quote_customization"]["attachments"][0]["url"]
            second_path = Path(media_root) / second_url.removeprefix("/maijie-mall-media/")
            self.assertNotEqual(first_url, second_url)
            self.assertFalse(first_path.exists())
            self.assertTrue(second_path.is_file())

            original_persist = views_sales._excel_persist_embedded_image
            calls = 0

            def fail_after_second_write(*args, **kwargs):
                nonlocal calls
                result = original_persist(*args, **kwargs)
                calls += 1
                if calls == 2:
                    raise ApiError("模拟后续图片校验失败", 422, "INVALID_EXCEL_IMAGE")
                return result

            with patch.object(
                views_sales,
                "_excel_persist_embedded_image",
                side_effect=fail_after_second_write,
            ):
                failed = import_solution(
                    self.request(
                        f"/solutions/{solution.id}/import",
                        self.customization_workbook([(34, 197, 94), (234, 179, 8)]),
                    ),
                    solution.id,
                )
            self.assertEqual(failed.status_code, 422)
            self.assertTrue(second_path.is_file())
            stored_files = list((Path(media_root) / "solutions/customization").glob("*"))
            self.assertEqual(stored_files, [second_path])

    def test_product_sales_import_matches_and_creates_temp_rows(self):
        opportunity = Opportunity.objects.create(name="产品销售项目", customer_name="客户", owner=self.user, order_type="产品销售")
        solution = Solution.objects.create(opportunity=opportunity, name="导入方案", created_by=self.user, review_status="draft")
        Product.objects.create(name="可匹配屏", full_name="可匹配屏", model="P-1", category=self.category, sku="IMPORT-P-1", a1_price=100, guide_price=120, dealer_price=120, status="active")
        response = import_solution(self.request(f"/solutions/{solution.id}/import", self.workbook_file()), solution.id)
        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)["data"]
        self.assertEqual(payload["matched_count"], 2)
        self.assertEqual(payload["unmatched_count"], 0)
        self.assertEqual(payload["temp_created_count"], 1)
        draft = SolutionWorkingDraft.objects.get(solution=solution, user=self.user)
        self.assertEqual(len(draft.payload["items"]), 2)
        self.assertFalse(draft.payload["items"][1]["snapshot_json"]["import_unmatched"])
        self.assertTrue(draft.payload["items"][1]["snapshot_json"]["temp_product_id"])
        self.assertEqual(draft.payload["items"][1]["snapshot_json"]["name"], "Excel 未匹配产品")

    def test_product_sales_import_matches_lectern_accessory_products(self):
        accessory_category = Category.objects.create(
            name="讲台附件系列产品",
            parent=self.category,
        )
        opportunity = Opportunity.objects.create(
            name="附件导入项目",
            customer_name="客户",
            owner=self.user,
            order_type="产品销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="附件导入方案",
            created_by=self.user,
            review_status="draft",
        )
        accessory = Product.objects.create(
            name="讲台高拍仪",
            full_name="讲台高拍仪",
            model="LECTERN-ACC-1",
            category=accessory_category,
            sku="IMPORT-LECTERN-ACC-1",
            a1_price=100,
            guide_price=120,
            dealer_price=120,
            status="active",
        )

        response = import_solution(
            self.request(
                f"/solutions/{solution.id}/import",
                self.workbook_with_rows(
                    ["产品名称", "型号", "数量"],
                    [["讲台高拍仪", "LECTERN-ACC-1", 1]],
                ),
            ),
            solution.id,
        )

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)["data"]
        self.assertEqual(payload["matched_count"], 1)
        self.assertEqual(payload["unmatched_count"], 0)
        item = SolutionWorkingDraft.objects.get(solution=solution, user=self.user).payload["items"][0]
        self.assertEqual(item["product_id"], accessory.id)
        self.assertEqual(item["snapshot_json"]["import_match_status"], "matched")

    def test_matched_products_only_require_parameter_matching_for_nonempty_differences(self):
        opportunity = Opportunity.objects.create(
            name="参数匹配项目", customer_name="客户", owner=self.user, order_type="产品销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity, name="参数匹配方案", created_by=self.user, review_status="draft",
        )
        archive_parameters = [
            {"id": "1", "scheme": "方案参数甲", "tender": "招标参数甲", "bid": "投标参数甲"},
            {"id": "2", "scheme": "方案参数乙", "tender": "招标参数乙", "bid": "投标参数乙"},
        ]
        for index, name in enumerate(("参数已匹配产品", "参数待匹配产品", "空参数产品", "乱序参数产品", "标点差异产品"), 1):
            Product.objects.create(
                name=name, full_name=name, model=f"PARAM-{index}", category=self.category,
                sku=f"IMPORT-PARAM-{index}", a1_price=100, guide_price=120,
                dealer_price=120, status="active", archive_parameters=archive_parameters,
            )

        response = import_solution(
            self.request(
                f"/solutions/{solution.id}/import",
                self.workbook_with_rows(
                    ["产品名称", "型号", "参数", "数量"],
                    [
                        ["参数已匹配产品", "PARAM-1", "1.招标参数甲\n2.招标参数乙", 1],
                        ["参数待匹配产品", "PARAM-2", "Excel 自定义参数", 1],
                        ["空参数产品", "PARAM-3", "", 1],
                        ["乱序参数产品", "PARAM-4", "1.方案参数乙\n2.方案参数甲", 1],
                        ["标点差异产品", "PARAM-5", "1、方案参数甲。\n2）方案参数乙！", 1],
                    ],
                ),
            ),
            solution.id,
        )

        self.assertEqual(response.status_code, 200)
        result = json.loads(response.content)["data"]
        self.assertEqual(result["matched_count"], 5)
        self.assertEqual(result["unmatched_count"], 0)
        self.assertEqual(result["parameter_unmatched_count"], 1)
        items = SolutionWorkingDraft.objects.get(solution=solution, user=self.user).payload["items"]
        self.assertNotIn("import_parameter_unmatched", items[0]["snapshot_json"])
        self.assertEqual(
            items[0]["snapshot_json"]["import_parameter_resolution"]["selected_items"],
            ["招标参数甲", "招标参数乙"],
        )
        self.assertTrue(items[1]["snapshot_json"]["import_parameter_unmatched"])
        self.assertEqual(items[1]["snapshot_json"]["import_original_parameter"], "Excel 自定义参数")
        self.assertEqual(items[1]["snapshot_json"]["archive_parameters"], archive_parameters)
        self.assertNotIn("import_parameter_unmatched", items[2]["snapshot_json"])
        self.assertNotIn("import_parameter_unmatched", items[3]["snapshot_json"])
        self.assertNotIn("import_parameter_unmatched", items[4]["snapshot_json"])
        self.assertEqual(
            items[4]["snapshot_json"]["import_parameter_resolution"]["selected_items"],
            ["方案参数甲。", "方案参数乙！"],
        )

    def test_project_sales_import_reads_export_layout_and_categories(self):
        opportunity = Opportunity.objects.create(name="项目销售项目", customer_name="客户", owner=self.user, order_type="项目销售")
        solution = Solution.objects.create(opportunity=opportunity, name="项目导入方案", created_by=self.user, review_status="draft")
        Product.objects.create(
            name="可匹配屏", model="P-1", category=self.category, sku="IMPORT-P-2",
            a1_price=100, guide_price=120, dealer_price=120, status="active",
            archive_parameters=[{"scheme": "产品档案参数", "tender": "档案招标参数", "bid": "档案投标参数"}],
        )
        response = import_solution(self.request(f"/solutions/{solution.id}/import", self.workbook_file(project=True)), solution.id)
        self.assertEqual(response.status_code, 200)
        draft = SolutionWorkingDraft.objects.get(solution=solution, user=self.user)
        self.assertEqual(draft.payload["roomCounts"], {"一号教室": 1})
        self.assertEqual(draft.payload["items"][0]["classroom_type"], "一号教室")
        self.assertEqual(
            draft.payload["items"][0]["snapshot_json"]["classroom_category"],
            {"group_key": "equipment", "group_name": "通用设备", "child_key": "display", "child_name": "显示设备"},
        )
        self.assertEqual(draft.payload["items"][0]["snapshot_json"]["pricing_overrides"]["proposed_budget_unit_price"], 153.0)
        self.assertEqual(
            draft.payload["items"][0]["snapshot_json"]["archive_parameters"][0]["scheme"],
            "产品档案参数",
        )
        self.assertEqual(draft.payload["items"][1]["snapshot_json"]["archive_parameters"][0]["scheme"], "Excel 参数")
        self.assertIsNone(draft.payload["items"][1]["snapshot_json"]["guide_price"])
        self.assertEqual(
            draft.payload["items"][1]["snapshot_json"]["pricing_overrides"]["proposed_budget_unit_price"],
            60.0,
        )
        self.assertEqual(draft.payload["items"][2]["snapshot_json"]["classroom_fixed_item"], "wiring-accessories")
        self.assertEqual(draft.payload["items"][2]["snapshot_json"]["project_parameter"], "用户填写的线材说明")
        self.assertFalse(draft.payload["items"][2]["snapshot_json"]["import_unmatched"])
        self.assertEqual(draft.payload["roomDeletedFixedItems"], {"一号教室": ["installation-debugging"]})
        category_groups = draft.payload["roomCategoryConfigs"]["一号教室"]
        self.assertEqual(
            [group["key"] for group in category_groups],
            ["equipment", "special-equipment", "system-integration", "furniture", "environment"],
        )
        equipment = category_groups[0]
        self.assertEqual(
            [child["key"] for child in equipment["children"]],
            [
                "display", "console-control", "sound-reinforcement", "recording", "network",
            ],
        )

    def test_project_sales_import_merges_only_equivalent_equipment_rows(self):
        opportunity = Opportunity.objects.create(
            name="重复设备项目", customer_name="客户", owner=self.user, order_type="项目销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity, name="重复设备方案", created_by=self.user, review_status="draft",
        )
        Product.objects.create(
            name="重复设备", full_name="重复设备", model="DUP-1", category=self.category,
            sku="IMPORT-DUP-1", a1_price=100, salesperson_price=120,
            guide_price=150, dealer_price=150, status="active",
            archive_parameters=[{"scheme": "标准参数", "tender": "", "bid": ""}],
        )
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "重复设备教室"
        sheet.append(["重复设备教室"])
        sheet.append(["设备名称", "参数", "数量", "单位", "品牌", "预算单价", "预算总价", "图片", "型号"])
        sheet.append(["一、设备"])
        sheet.append(["1.1显示设备"])
        sheet.append(["重复设备", "标准参数", 1, "台", "迈杰", 200, 200, "", "DUP-1"])
        sheet.append(["重复设备", "标准参数", 2.5, "台", "迈杰", 200, 500, "", "DUP-1"])
        sheet.append(["重复设备", "标准参数", 1, "台", "迈杰", 210, 210, "", "DUP-1"])
        sheet.append(["重复设备", "不同参数", 1, "台", "迈杰", 200, 200, "", "DUP-1"])
        sheet.append(["1.2电脑设备"])
        sheet.append(["重复设备", "标准参数", 1, "台", "迈杰", 200, 200, "", "DUP-1"])
        stream = io.BytesIO()
        workbook.save(stream)
        upload = SimpleUploadedFile(
            "重复设备.xlsx", stream.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

        response = import_solution(self.request(f"/solutions/{solution.id}/import", upload), solution.id)

        self.assertEqual(response.status_code, 200)
        result = json.loads(response.content)["data"]
        self.assertEqual(result["matched_count"], 5)
        self.assertEqual(result["merged_count"], 1)
        items = SolutionWorkingDraft.objects.get(solution=solution, user=self.user).payload["items"]
        self.assertEqual(len(items), 4)
        self.assertEqual(items[0]["quantity"], 3.5)
        self.assertEqual(items[0]["snapshot_json"]["_excel_import"]["source_rows"], [5, 6])
        self.assertEqual([item["sort_order"] for item in items], [0, 1, 2, 3])
        self.assertEqual(items[1]["snapshot_json"]["pricing_overrides"]["proposed_budget_unit_price"], 210.0)
        self.assertTrue(items[2]["snapshot_json"]["import_parameter_unmatched"])
        self.assertEqual(
            items[3]["snapshot_json"]["classroom_category"]["child_key"],
            "",
        )

    def test_project_sales_import_rejects_products_without_category_rows(self):
        opportunity = Opportunity.objects.create(
            name="缺少分类项目", customer_name="客户", owner=self.user, order_type="项目销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity, name="缺少分类方案", created_by=self.user, review_status="draft",
        )
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "缺少分类教室"
        sheet.append(["缺少分类教室"])
        sheet.append(["设备名称", "参数", "数量", "单位", "品牌", "预算单价", "预算总价", "图片", "型号"])
        sheet.append(["未分类产品", "参数", 1.5, "台", "迈杰", 100, 150, "", "NO-CATEGORY-1"])
        stream = io.BytesIO()
        workbook.save(stream)
        upload = SimpleUploadedFile(
            "缺少分类.xlsx",
            stream.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

        response = import_solution(self.request(f"/solutions/{solution.id}/import", upload), solution.id)

        payload = json.loads(response.content)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(payload["code"], "MISSING_PROJECT_CATEGORY")
        self.assertIn("缺少分类", payload["message"])
        self.assertIn("标准 Excel 模板", payload["message"])
        self.assertFalse(SolutionWorkingDraft.objects.filter(solution=solution, user=self.user).exists())

    def test_project_sales_import_rejects_equipment_products_without_second_level_category(self):
        opportunity = Opportunity.objects.create(
            name="缺少二级分类项目", customer_name="客户", owner=self.user, order_type="项目销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity, name="缺少二级分类方案", created_by=self.user, review_status="draft",
        )
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "缺少二级分类教室"
        sheet.append(["缺少二级分类教室"])
        sheet.append(["设备名称", "参数", "数量", "单位", "品牌", "预算单价", "预算总价", "图片", "型号"])
        sheet.append(["一、设备"])
        sheet.append(["未分类设备", "参数", 1, "台", "迈杰", 100, 100, "", "NO-CHILD-1"])
        stream = io.BytesIO()
        workbook.save(stream)
        upload = SimpleUploadedFile(
            "缺少二级分类.xlsx",
            stream.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

        response = import_solution(self.request(f"/solutions/{solution.id}/import", upload), solution.id)

        payload = json.loads(response.content)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(payload["code"], "MISSING_PROJECT_CATEGORY")
        self.assertIn("缺少分类", payload["message"])
        self.assertFalse(SolutionWorkingDraft.objects.filter(solution=solution, user=self.user).exists())

    def test_matching_prefers_unique_name_and_excel_quote_with_catalogue_costs(self):
        opportunity = Opportunity.objects.create(
            name="严格匹配项目", customer_name="客户", owner=self.user, order_type="产品销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity, name="严格匹配方案", created_by=self.user, review_status="draft",
        )
        product = Product.objects.create(
            name="同名屏", full_name="同名屏", model="P-1", category=self.category,
            sku="IMPORT-STRICT-1", a1_price=100, salesperson_price=130,
            guide_price=180, dealer_price=170, status="active",
        )
        TempProduct.objects.create(
            name="同名屏", full_name="同名屏", model="P-1", guide_price=999,
            cost_price=888, created_by=self.user,
        )
        workbook = self.workbook_with_rows(
            ["产品名称", "型号", "数量", "A1单价", "推荐出厂价", "业务员报价"],
            [
                ["同名屏", "P-1", 2, 999, 888, None],
                ["同名屏", "P-9", 1, 777, 666, 555],
                ["同名屏", None, 1, 444, 333, 222],
            ],
        )
        response = import_solution(self.request(f"/solutions/{solution.id}/import", workbook), solution.id)
        self.assertEqual(response.status_code, 200)
        items = SolutionWorkingDraft.objects.get(solution=solution, user=self.user).payload["items"]

        self.assertEqual(items[0]["product_id"], product.id)
        self.assertEqual(items[0]["a1_unit_price"], 100.0)
        self.assertEqual(items[0]["dealer_unit_price"], 170.0)
        self.assertEqual(items[0]["actual_factory_unit_price"], 130.0)
        self.assertNotIn("temp_product_id", items[0]["snapshot_json"])
        self.assertFalse(items[0]["snapshot_json"]["import_unmatched"])
        self.assertNotIn("actual", items[0]["snapshot_json"]["_excel_import"]["provided_fields"])
        self.assertEqual(items[0]["snapshot_json"]["_excel_import"]["source_sheet"], "产品清单")
        self.assertGreater(items[0]["snapshot_json"]["_excel_import"]["source_row"], 0)
        self.assertEqual(items[1]["product_id"], product.id)
        self.assertFalse(items[1]["snapshot_json"]["import_unmatched"])
        self.assertEqual(items[1]["snapshot_json"]["a1_price"], 100.0)
        self.assertEqual(items[1]["dealer_unit_price"], 170.0)
        self.assertEqual(items[1]["actual_factory_unit_price"], 555.0)
        self.assertEqual(items[2]["product_id"], product.id)
        self.assertEqual(items[2]["actual_factory_unit_price"], 222.0)
        result = json.loads(response.content)["data"]
        self.assertEqual(result["name_matched_count"], 3)
        self.assertEqual(result["unmatched_items"], [])

    def test_excel_import_matches_only_temp_products_visible_to_current_user(self):
        owner = AppUser.objects.create(auth_user_id="temp-match-owner", name="临时商品创建人")
        temp_product = TempProduct.objects.create(
            name="临时匹配屏", full_name="临时匹配屏全称", model="TEMP-MATCH-1",
            brand="迈杰", unit="台", guide_price=680, cost_price=420,
            archive_parameters=[{"scheme": "临时商品方案参数", "tender": "", "bid": ""}],
            created_by=owner,
        )
        ordinary = AppUser.objects.create(auth_user_id="temp-match-ordinary", name="普通用户")
        ordinary.roles.add(Role.objects.get(code="salesperson"))
        own_temp_product = TempProduct.objects.create(
            name="自己的临时屏", full_name="自己的临时屏", model="OWN-TEMP-1",
            guide_price=520, cost_price=310, created_by=ordinary,
        )
        ordinary_opportunity = Opportunity.objects.create(
            name="普通用户导入", customer_name="客户", owner=ordinary, order_type="产品销售",
        )
        ordinary_solution = Solution.objects.create(
            opportunity=ordinary_opportunity, name="普通用户方案", created_by=ordinary, review_status="draft",
        )
        ordinary_response = import_solution(
            self.request_as(
                f"/solutions/{ordinary_solution.id}/import",
                self.workbook_with_rows(
                    ["产品名称", "型号", "数量"],
                    [
                        ["临时匹配屏", "TEMP-MATCH-1", 1],
                        ["自己的临时屏", "OWN-TEMP-1", 1],
                    ],
                ),
                ordinary,
            ),
            ordinary_solution.id,
        )

        manager = AppUser.objects.create(auth_user_id="temp-match-manager", name="商品管理员")
        manager.roles.add(Role.objects.get(code="product_manager"))
        manager_opportunity = Opportunity.objects.create(
            name="管理员导入", customer_name="客户", owner=manager, order_type="产品销售",
        )
        manager_solution = Solution.objects.create(
            opportunity=manager_opportunity, name="管理员方案", created_by=manager, review_status="draft",
        )
        manager_response = import_solution(
            self.request_as(
                f"/solutions/{manager_solution.id}/import",
                self.workbook_with_rows(
                    ["产品名称", "型号", "数量"],
                    [["临时匹配屏", "TEMP-MATCH-1", 2]],
                ),
                manager,
            ),
            manager_solution.id,
        )

        self.assertEqual(ordinary_response.status_code, 200)
        self.assertEqual(json.loads(ordinary_response.content)["data"]["matched_count"], 2)
        ordinary_items = SolutionWorkingDraft.objects.get(
            solution=ordinary_solution, user=ordinary,
        ).payload["items"]
        self.assertFalse(ordinary_items[0]["snapshot_json"]["import_unmatched"])
        self.assertNotEqual(ordinary_items[0]["snapshot_json"]["temp_product_id"], temp_product.id)
        self.assertEqual(
            ordinary_items[1]["snapshot_json"]["temp_product_id"],
            own_temp_product.id,
        )

        self.assertEqual(manager_response.status_code, 200)
        self.assertEqual(json.loads(manager_response.content)["data"]["matched_count"], 1)
        manager_item = SolutionWorkingDraft.objects.get(
            solution=manager_solution, user=manager,
        ).payload["items"][0]
        self.assertIsNone(manager_item["product_id"])
        self.assertEqual(manager_item["snapshot_json"]["temp_product_id"], temp_product.id)
        self.assertFalse(manager_item["snapshot_json"]["import_unmatched"])
        self.assertEqual(manager_item["a1_unit_price"], 420.0)
        self.assertEqual(manager_item["unit_price"], 680.0)

    def test_excel_import_matches_unique_same_name_temp_product_when_both_models_are_empty(self):
        owner = AppUser.objects.create(auth_user_id="blank-model-owner", name="临时商品创建人")
        manager = AppUser.objects.create(auth_user_id="blank-model-manager", name="商品管理员")
        manager.roles.add(Role.objects.get(code="product_manager"))
        temp_product = TempProduct.objects.create(
            name="无型号临时显示器", model="", guide_price=685, cost_price=430, created_by=owner,
        )

        def import_blank_model(solution_name):
            opportunity = Opportunity.objects.create(
                name=solution_name, customer_name="客户", owner=manager, order_type="产品销售",
            )
            solution = Solution.objects.create(
                opportunity=opportunity, name=solution_name, created_by=manager, review_status="draft",
            )
            response = import_solution(
                self.request_as(
                    f"/solutions/{solution.id}/import",
                    self.workbook_with_rows(
                        ["产品名称", "型号", "数量"],
                        [["无型号临时显示器", None, 1]],
                    ),
                    manager,
                ),
                solution.id,
            )
            return response, SolutionWorkingDraft.objects.get(solution=solution, user=manager)

        unique_response, unique_draft = import_blank_model("唯一空型号匹配")
        unique_result = json.loads(unique_response.content)["data"]
        unique_item = unique_draft.payload["items"][0]
        self.assertEqual(unique_result["matched_count"], 1)
        self.assertEqual(unique_item["snapshot_json"]["temp_product_id"], temp_product.id)
        self.assertEqual(unique_item["snapshot_json"]["import_match_status"], "matched")

        TempProduct.objects.create(
            name="无型号临时显示器", model="", guide_price=700, cost_price=450, created_by=manager,
        )
        ambiguous_response, ambiguous_draft = import_blank_model("重复空型号不匹配")
        ambiguous_result = json.loads(ambiguous_response.content)["data"]
        ambiguous_item = ambiguous_draft.payload["items"][0]
        self.assertEqual(ambiguous_result["matched_count"], 1)
        self.assertEqual(ambiguous_result["ambiguous_count"], 0)
        self.assertEqual(ambiguous_result["ambiguous_temp_count"], 1)
        self.assertFalse(ambiguous_item["snapshot_json"]["import_unmatched"])
        self.assertTrue(ambiguous_item["snapshot_json"]["temp_product_id"])

    def test_project_import_uses_one_anchor_per_price_chain(self):
        opportunity = Opportunity.objects.create(
            name="价格链路项目", customer_name="客户", owner=self.user, order_type="项目销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity, name="价格链路方案", created_by=self.user, review_status="draft",
        )
        Product.objects.create(
            name="链路屏", full_name="链路屏", model="CHAIN-1", category=self.category,
            sku="IMPORT-CHAIN-1", a1_price=100, salesperson_price=125,
            guide_price=180, dealer_price=170, status="active",
        )
        workbook = self.workbook_with_rows(
            ["教室", "产品名称", "型号", "单间数量", "实际出厂价", "经销商毛利率", "预算审计余量"],
            [["一号教室", "链路屏", "CHAIN-1", 1, 200, 10, 5]],
            project=True,
        )
        response = import_solution(self.request(f"/solutions/{solution.id}/import", workbook), solution.id)
        self.assertEqual(response.status_code, 200)
        item = SolutionWorkingDraft.objects.get(solution=solution, user=self.user).payload["items"][0]
        self.assertEqual(item["actual_factory_unit_price"], 200.0)
        self.assertEqual(item["dealer_margin_rate"], 10.0)
        self.assertAlmostEqual(item["bid_unit_price"], 222.2222, places=3)
        self.assertEqual(item["budget_audit_margin_rate"], 5.0)
        self.assertNotIn("pricing_overrides", item["snapshot_json"])

    def test_import_template_contains_only_input_fields(self):
        for business_type, expected, forbidden in (
            (
                "product",
                {"设备名称", "参数", "型号", "数量", "报价单价", "定制内容", "定制图片"},
                {"价格敏感属性", "总数量", "成本小计", "业务员毛利率", "方案小计"},
            ),
            (
                "project",
                {
                    "设备名称", "参数", "数量", "单位", "品牌", "预算单价", "预算总价",
                    "图片", "型号", "定制内容", "定制图片",
                },
                {"序号", "教室", "教室数", "产品名称", "价格敏感属性", "单间数量", "实际出厂价", "经销商毛利率", "预算审计余量"},
            ),
        ):
            response = solution_import_template(
                self.get_request(f"/solutions/import-template?business_type={business_type}"),
            )
            self.assertEqual(response.status_code, 200)
            workbook = __import__("openpyxl").load_workbook(io.BytesIO(response.content), read_only=True)
            sheet_name = "产品清单" if business_type == "product" else "教室1"
            header_row = 2
            headers = [cell.value for cell in next(workbook[sheet_name].iter_rows(min_row=header_row, max_row=header_row))]
            self.assertTrue(expected.issubset(set(headers)))
            self.assertTrue(forbidden.isdisjoint(set(headers)))

    def test_direct_import_templates_include_text_kingdee_code_and_a1_guidance(self):
        from openpyxl import load_workbook

        for business_type, sheet_name, input_row, quote_header in (
            ("product", "产品清单", 3, "报价单价"),
            ("project", "教室1", 5, "预算单价"),
        ):
            with self.subTest(business_type=business_type):
                response = solution_import_template(self.get_request(
                    f"/solutions/import-template?business_type={business_type}&import_mode=direct",
                ))
                self.assertEqual(response.status_code, 200)
                workbook = load_workbook(io.BytesIO(response.content))
                sheet = workbook[sheet_name]
                headers = [cell.value for cell in sheet[2]]
                self.assertIn("A1单价", headers)
                self.assertIn(quote_header, headers)
                self.assertNotIn("推荐出厂价", headers)
                code_column = headers.index("金蝶代码") + 1
                self.assertEqual(sheet.cell(input_row, code_column).number_format, "@")
                self.assertIn("已填A1（含0）保持不变", sheet["A1"].comment.text)

    def test_direct_import_fills_only_blank_a1_by_kingdee_code_and_preserves_rows(self):
        self.mock_archive_prices({code: {'a1_price': price, 'a0_price': None, 'bom_price': None}
                                  for code, price in [('001.02.003', '123.45'), ('ZERO', '0'), ('COST', '12.34')]})
        product = Product.objects.create(
            name="档案名称", model="ARCHIVE", category=self.category,
            kingdee_code="001.02.003", a1_price=123.45, cost_price=80,
            salesperson_price=900, dealer_price=800,
        )
        Product.objects.create(
            name="零价产品", category=self.category, kingdee_code="ZERO", a1_price=0, cost_price=50,
        )
        Product.objects.create(
            name="旧成本字段", category=self.category, kingdee_code="COST", cost_price=12.34,
        )
        opportunity = Opportunity.objects.create(
            name="代码补价项目", customer_name="客户", owner=self.user, order_type="产品销售",
        )
        solution = Solution.objects.create(opportunity=opportunity, name="代码补价方案", created_by=self.user)
        upload = self.workbook_with_rows(
            ["设备名称", "型号", "参数", "数量", "金蝶代码", "A1单价", "报价单价"],
            [
                ["表格名称", "EXCEL", "表格参数", 2, " 001.02.003 ", None, 200],
                ["表格名称", "EXCEL", "不同参数", 1, "001.02.003", "   ", 300],
                ["保留手填", "CUSTOM", "", 1, "001.02.003", 66.66, 200],
                ["保留零价", "CUSTOM", "", 1, "001.02.003", 0, 200],
                ["无档案但已填", "CUSTOM", "", 1, "UNKNOWN", 88, 200],
                ["档案零价", "CUSTOM", "", 1, "ZERO", None, 200],
                ["成本兼容", "CUSTOM", "", 1, "COST", None, None],
                ["无代码", "CUSTOM", "", 1, None, None, None],
            ],
        )
        response = import_solution(
            self.request(f"/solutions/{solution.id}/import", upload, import_mode="direct"), solution.id,
        )
        self.assertEqual(response.status_code, 200, response.content)
        data = json.loads(response.content)["data"]
        self.assertEqual(data["a1_matched_count"], 4)
        self.assertEqual(data["matched_count"], 0)
        self.assertEqual(data["unmatched_count"], 0)
        items = data["payload"]["items"]
        self.assertEqual(len(items), 8)
        self.assertEqual([item["a1_unit_price"] for item in items], [123.45, 123.45, 66.66, 0, 88, 0, 12.34, None])
        self.assertEqual([item["cost_price"] for item in items], [item["a1_unit_price"] for item in items])
        self.assertEqual([item["snapshot_json"]["a1_price"] for item in items], [item["a1_unit_price"] for item in items])
        self.assertTrue(all(item["product_id"] is None for item in items))
        self.assertTrue(all(item["snapshot_json"]["import_match_status"] == "direct" for item in items))
        self.assertEqual(items[0]["actual_factory_unit_price"], 200)
        self.assertEqual(items[1]["actual_factory_unit_price"], 300)
        self.assertIsNone(items[6]["actual_factory_unit_price"])
        snapshot = items[0]["snapshot_json"]
        self.assertEqual(snapshot["name"], "表格名称")
        self.assertEqual(snapshot["model"], "EXCEL")
        self.assertEqual(snapshot["kingdee_code"], "001.02.003")
        self.assertEqual(snapshot["archive_parameters"][0]["scheme"], "表格参数")
        self.assertIn("a1", snapshot["_excel_import"]["provided_fields"])
        self.assertEqual(snapshot["_excel_import"]["a1_price_source"]["type"], 'product_archive')
        self.assertIsInstance(snapshot["_excel_import"]["a1_price_source"]["product_archive_id"], int)
        self.assertNotIn("a1_price_source", items[2]["snapshot_json"]["_excel_import"])

    def test_direct_project_template_kingdee_prices_survive_version_save(self):
        self.mock_archive_prices({'000123': {'a1_price': '25', 'a0_price': '20', 'bom_price': '15'}})
        from decimal import Decimal
        from openpyxl import load_workbook

        Product.objects.create(
            name="档案设备", category=self.category, kingdee_code="000123", a1_price=25,
            salesperson_price=999,
        )
        response = solution_import_template(self.get_request(
            "/solutions/import-template?business_type=project&import_mode=direct",
        ))
        workbook = load_workbook(io.BytesIO(response.content))
        sheet = workbook["教室1"]
        values = {
            "设备名称": "自定义设备", "参数": "自定义参数", "型号": "CUSTOM",
            "数量": 2, "单位": "套", "品牌": "自定义品牌", "金蝶代码": "000123", "预算单价": 100,
        }
        for column, cell in enumerate(sheet[2], 1):
            sheet.cell(5, column, values.get(cell.value))
        stream = io.BytesIO()
        workbook.save(stream)
        opportunity = Opportunity.objects.create(
            name="项目代码补价", customer_name="客户", owner=self.user, order_type="项目销售",
        )
        solution = Solution.objects.create(opportunity=opportunity, name="项目代码补价", created_by=self.user)
        response = import_solution(self.request(
            f"/solutions/{solution.id}/import",
            SimpleUploadedFile("教室.xlsx", stream.getvalue()), import_mode="direct",
        ), solution.id)
        self.assertEqual(response.status_code, 200, response.content)
        draft = SolutionWorkingDraft.objects.get(solution=solution, user=self.user).payload
        item = draft["items"][0]
        self.assertEqual(item["a1_unit_price"], 25)
        self.assertEqual(item["actual_factory_unit_price"], 100)
        self.assertEqual(item["snapshot_json"]["kingdee_code"], "000123")
        self.assertEqual(item["snapshot_json"]["brand"], "自定义品牌")
        self.assertEqual(item["snapshot_json"]["unit"], "套")
        version = _create_solution_version(self.get_request("/solutions"), solution, {
            "items": draft["items"], "change_description": "保存代码补价",
            "classroom_configs": {"教室1": {"count": 3}},
        }, self.user)
        saved = version.items.get()
        self.assertIsNone(saved.product_id)
        self.assertEqual(saved.snapshot_json["kingdee_code"], "000123")
        self.assertEqual(saved.a1_unit_price, Decimal("25"))
        self.assertEqual(version.a1_total, Decimal("150"))
        self.assertEqual(version.total_amount, Decimal("600"))

    def test_direct_import_unmatched_or_unpriced_codes_keep_rows_with_null_prices(self):
        self.mock_archive_prices({'NO-PRICE': {'a1_price': None, 'a0_price': None, 'bom_price': None},
                                  'A-01': {'a1_price': '30', 'a0_price': None, 'bom_price': None}})
        for code, prices in (("DUP", [10, 20]), ("NO-PRICE", [None]), ("A-01", [30])):
            for price in prices:
                Product.objects.create(name=code, category=self.category, kingdee_code=code, a1_price=price)
        Product.objects.create(
            name="已删除", category=self.category, kingdee_code="DELETED", a1_price=10, is_deleted=True,
        )
        opportunity = Opportunity.objects.create(
            name="代码错误项目", customer_name="客户", owner=self.user, order_type="产品销售",
        )
        solution = Solution.objects.create(opportunity=opportunity, name="原方案", created_by=self.user)
        original_payload = {"name": "原草稿", "items": []}
        draft = SolutionWorkingDraft.objects.create(solution=solution, user=self.user, payload=original_payload)
        original_revision = draft.revision
        for code, reason in (
            ("MISSING", "未找到对应产品"), ("DUP", "对应多个产品"),
            ("NO-PRICE", "未维护 A1 单价"), ("DELETED", "未找到对应产品"),
            ("A01", "未找到对应产品"),
        ):
            with self.subTest(code=code):
                response = import_solution(self.request(
                    f"/solutions/{solution.id}/import",
                    self.workbook_with_rows(["设备名称", "金蝶代码", "A1单价"], [["设备", code, None]]),
                    import_mode="direct",
                ), solution.id)
                self.assertEqual(response.status_code, 200, response.content)
                rows = json.loads(response.content)['data']['payload']['items']
                self.assertEqual(len(rows), 1)
                self.assertIsNone(rows[0]['a1_unit_price'])
                self.assertEqual(rows[0]['snapshot_json']['kingdee_code'], code)
                draft.refresh_from_db()
                self.assertEqual(len(draft.payload['items']), 1)
                self.assertGreater(draft.revision, original_revision)

    def test_direct_fallback_private_prices_survive_regular_user_draft_and_version(self):
        from decimal import Decimal
        from .models import FallbackPriceBatch, FallbackMaterialPrice
        from .price_lookup import SOURCE_KEY, source_label
        from .solution_admin_prices import normalize_payload_prices

        self.mock_archive_prices({})
        self.user.roles.add(Role.objects.get(code="salesperson"), Role.objects.get(code="solution_direct_importer"))
        batch = FallbackPriceBatch.objects.create(source_file="测试.xlsx", source_sha256="b" * 64,
            sheet_name="备用库物料", source_row_count=2, is_active=True)
        FallbackMaterialPrice.objects.create(batch=batch, kingdee_code="FALLBACK", source_rows=[2, 3],
            prices={"a1_price": None, "a0_price": "688", "tax_cost": "688"},
            conflicts={"a1_price": [{"row": 2, "value": "722.4"}, {"row": 3, "value": "724.21"}]})
        opportunity = Opportunity.objects.create(name="兜底导入", owner=self.user, order_type="产品销售")
        solution = Solution.objects.create(opportunity=opportunity, name="兜底方案", created_by=self.user)
        response = import_solution(self.request_as(f"/solutions/{solution.id}/import",
            self.workbook_with_rows(["设备名称", "金蝶代码", "A1单价"], [["设备", "FALLBACK", None]]),
            self.user, import_mode="direct"), solution.id)
        self.assertEqual(response.status_code, 200, response.content)
        public = json.loads(response.content)["data"]["payload"]
        self.assertNotIn("a0_unit_price", json.dumps(public))
        self.assertNotIn("bom_unit_price", json.dumps(public))
        self.assertNotIn("688", json.dumps(public))
        draft = SolutionWorkingDraft.objects.get(solution=solution, user=self.user).payload
        self.assertIsNone(draft["items"][0]["a1_unit_price"])
        self.assertEqual(draft["items"][0]["a0_unit_price"], 688)
        self.assertEqual(draft["items"][0]["bom_unit_price"], 688)
        normalized = normalize_payload_prices(deepcopy(public), self.user, previous_rows=draft["items"])
        self.assertEqual(normalized["items"][0]["a0_unit_price"], 688)
        self.assertEqual(normalized["items"][0]["bom_unit_price"], 688)
        self.assertIn("a0_unit_price", normalized["items"][0]["snapshot_json"][SOURCE_KEY])
        self.assertIn("bom_unit_price", normalized["items"][0]["snapshot_json"][SOURCE_KEY])
        request = self.get_request("/solutions")
        request.auth_can_use_system_admin = False
        version = _create_solution_version(request, solution, {
            "items": normalized["items"], "change_description": "保存兜底价格",
        }, self.user)
        saved = version.items.get()
        self.assertEqual(saved.a0_unit_price, Decimal("688"))
        self.assertEqual(saved.bom_unit_price, Decimal("688"))
        self.assertEqual(source_label(saved, "a0_unit_price", saved.a0_unit_price), "兜底库")
        self.assertEqual(source_label(saved, "bom_unit_price", saved.bom_unit_price), "兜底库")

    def test_direct_explicit_private_prices_require_admin_and_preserve_zero(self):
        self.mock_archive_prices({"CODE": {"a1_price": "10", "a0_price": "20", "bom_price": "30"}})
        self.user.roles.add(Role.objects.get(code="salesperson"), Role.objects.get(code="solution_direct_importer"))
        opportunity = Opportunity.objects.create(name="显式成本导入", owner=self.user, order_type="产品销售")
        solution = Solution.objects.create(opportunity=opportunity, name="显式成本", created_by=self.user)
        for admin in (False, True):
            response = import_solution(self.request_as(f"/solutions/{solution.id}/import",
                self.workbook_with_rows(["设备名称", "金蝶代码", "A1单价", "A0单价", "BOM单价"],
                    [["设备", "CODE", 0, 0, 7]]), self.user, admin=admin, import_mode="direct"), solution.id)
            self.assertEqual(response.status_code, 200 if admin else 403, response.content)
        row = SolutionWorkingDraft.objects.get(solution=solution, user=self.user).payload["items"][0]
        self.assertEqual([row[key] for key in ("a1_unit_price", "a0_unit_price", "bom_unit_price")], [0, 0, 7])

    @patch("maijie_mall_api.price_lookup._request_json")
    def test_direct_price_service_failure_preserves_existing_draft(self, upstream):
        from .product_source import ProductSourceError
        upstream.side_effect = ProductSourceError("档案暂时不可用")
        opportunity = Opportunity.objects.create(name="失败保留", owner=self.user, order_type="产品销售")
        solution = Solution.objects.create(opportunity=opportunity, name="原方案", created_by=self.user)
        original = {"name": "原草稿", "items": []}
        draft = SolutionWorkingDraft.objects.create(solution=solution, user=self.user, payload=original)
        revision = draft.revision
        response = import_solution(self.request(f"/solutions/{solution.id}/import",
            self.workbook_with_rows(["设备名称", "金蝶代码"], [["设备", "CODE"]]), import_mode="direct"), solution.id)
        self.assertEqual(response.status_code, 502, response.content)
        draft.refresh_from_db()
        self.assertEqual(draft.payload, original)
        self.assertEqual(draft.revision, revision)

    def test_direct_import_is_restricted_and_preserves_excel_values(self):
        opportunity = Opportunity.objects.create(
            name="直接录入权限项目", customer_name="客户", owner=self.user, order_type="产品销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity, name="直接录入方案", created_by=self.user, review_status="draft",
        )
        workbook = self.workbook_with_rows(
            ["设备名称", "参数", "数量", "单位", "品牌", "A1单价", "报价单价", "报价总价", "图片", "型号"],
            [["表格自定义设备", "用户参数", 2.5, "套", "自定义品牌", 123.45, 234.56, 586.40, "", "CUSTOM-001"]],
        )
        response = import_solution(
            self.request(f"/solutions/{solution.id}/import", workbook, import_mode="direct"),
            solution.id,
        )
        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)["data"]
        self.assertEqual(payload["matched_count"], 0)
        self.assertEqual(payload["unmatched_count"], 0)
        item = SolutionWorkingDraft.objects.get(solution=solution, user=self.user).payload["items"][0]
        self.assertIsNone(item["product_id"])
        self.assertEqual(item["quantity"], 2.5)
        self.assertEqual(item["a1_unit_price"], 123.45)
        self.assertEqual(item["actual_factory_unit_price"], 234.56)
        self.assertEqual(item["dealer_unit_price"], 234.56)
        self.assertEqual(item["bid_unit_price"], 234.56)
        self.assertEqual(item["snapshot_json"]["name"], "表格自定义设备")
        self.assertEqual(item["snapshot_json"]["model"], "CUSTOM-001")
        self.assertEqual(item["snapshot_json"]["brand"], "自定义品牌")
        self.assertEqual(item["snapshot_json"]["archive_parameters"][0]["scheme"], "用户参数")
        self.assertEqual(item["snapshot_json"]["import_match_status"], "direct")
        self.assertTrue(item["snapshot_json"]["import_direct"])

        ordinary = AppUser.objects.create(auth_user_id="direct-import-ordinary", name="普通用户")
        ordinary.roles.add(Role.objects.get(code="salesperson"))
        ordinary_opportunity = Opportunity.objects.create(
            name="普通用户直接录入", customer_name="客户", owner=ordinary, order_type="产品销售",
        )
        ordinary_solution = Solution.objects.create(
            opportunity=ordinary_opportunity, name="普通用户方案", created_by=ordinary, review_status="draft",
        )
        denied = import_solution(
            self.request_as(
                f"/solutions/{ordinary_solution.id}/import",
                self.workbook_with_rows(["设备名称", "数量", "A1单价"], [["自定义设备", 1, 10]]),
                ordinary,
                import_mode="direct",
            ),
            ordinary_solution.id,
        )
        self.assertEqual(denied.status_code, 403)

        direct_user = AppUser.objects.create(auth_user_id="direct-import-user", name="直接录入员")
        direct_user.roles.add(Role.objects.get(code="salesperson"), Role.objects.get(code="solution_direct_importer"))
        direct_opportunity = Opportunity.objects.create(
            name="授权直接录入", customer_name="客户", owner=direct_user, order_type="产品销售",
        )
        direct_solution = Solution.objects.create(
            opportunity=direct_opportunity, name="授权直接录入方案", created_by=direct_user, review_status="draft",
        )
        allowed = import_solution(
            self.request_as(
                f"/solutions/{direct_solution.id}/import",
                self.workbook_with_rows(["设备名称", "数量", "A1单价"], [["授权设备", 1, 10]]),
                direct_user,
                import_mode="direct",
            ),
            direct_solution.id,
        )
        self.assertEqual(allowed.status_code, 200)

    def test_direct_project_budget_defaults_survive_version_save_and_crm_totals(self):
        from decimal import Decimal
        from .views_internal import _current_solution_amount_breakdowns

        opportunity = Opportunity.objects.create(
            name="预算直接录入项目", customer_name="客户", owner=self.user, order_type="项目销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity, name="预算直接录入方案", created_by=self.user,
        )
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "预算教室"
        sheet.append(["预算教室"])
        sheet.append(["设备名称", "参数", "数量", "单位", "品牌", "A1单价", "预算单价", "预算总价", "图片", "型号"])
        sheet.append(["一、设备"])
        sheet.append(["1.1显示设备"])
        sheet.append(["自定义显示屏", "显示参数", 2.5, "台", "迈杰", 100, 160, 400, "", "DIRECT-1"])
        sheet.append(["免费设备", "", 1, "台", "迈杰", 0, 0, 0, "", "DIRECT-ZERO"])
        stream = io.BytesIO()
        workbook.save(stream)
        response = import_solution(
            self.request(f"/solutions/{solution.id}/import", SimpleUploadedFile("预算.xlsx", stream.getvalue()), import_mode="direct"),
            solution.id,
        )
        self.assertEqual(response.status_code, 200)
        draft = SolutionWorkingDraft.objects.get(solution=solution, user=self.user).payload
        item = draft["items"][0]
        for field in ("unit_price", "dealer_unit_price", "actual_factory_unit_price", "bid_unit_price"):
            self.assertEqual(item[field], 160)
            self.assertEqual(draft["items"][1][field], 0)
        self.assertEqual(item["a1_unit_price"], 100)
        self.assertEqual(item["dealer_margin_rate"], 0)
        self.assertEqual(item["budget_audit_margin_rate"], 0)
        self.assertTrue({"actual", "dealer_bid", "budget", "dealer_margin", "budget_margin"}.issubset(
            item["snapshot_json"]["_excel_import"]["provided_fields"],
        ))
        payload = {
            "items": draft["items"], "change_description": "保存预算默认报价",
            "classroom_configs": {"预算教室": {"count": 3}},
        }
        version = _create_solution_version(self.get_request("/solutions"), solution, payload, self.user)
        saved = version.items.get(sort_order=0)
        self.assertEqual(saved.actual_factory_unit_price, Decimal("160"))
        self.assertEqual(saved.bid_unit_price, Decimal("160"))
        self.assertEqual(version.total_amount, Decimal("1200"))
        self.assertEqual(version.a1_total, Decimal("750"))
        opportunity.refresh_from_db()
        self.assertEqual(opportunity.solution_amount, Decimal("1200"))
        totals = _current_solution_amount_breakdowns([opportunity.id])[opportunity.id]
        self.assertEqual(totals["quote_total"], Decimal("1200"))
        self.assertEqual(totals["quote_total"] - totals["a1_total"], Decimal("450"))

    def test_direct_import_without_budget_does_not_invent_quotes(self):
        opportunity = Opportunity.objects.create(
            name="无预算录入", customer_name="客户", owner=self.user, order_type="产品销售",
        )
        solution = Solution.objects.create(opportunity=opportunity, name="无预算录入", created_by=self.user)
        response = import_solution(
            self.request(
                f"/solutions/{solution.id}/import",
                self.workbook_with_rows(["设备名称", "数量", "A1单价"], [["无报价设备", 1, 10]]),
                import_mode="direct",
            ), solution.id,
        )
        self.assertEqual(response.status_code, 200)
        row = SolutionWorkingDraft.objects.get(solution=solution, user=self.user).payload["items"][0]
        for field in ("actual_factory_unit_price", "dealer_unit_price", "bid_unit_price"):
            self.assertIsNone(row[field])

    def test_project_import_template_has_input_rows_without_sequence_or_fixed_items(self):
        response = solution_import_template(
            self.get_request("/solutions/import-template?business_type=project"),
        )
        self.assertEqual(response.status_code, 200)
        workbook = __import__("openpyxl").load_workbook(io.BytesIO(response.content), read_only=False)
        self.assertEqual(workbook.sheetnames, ["教室1", "教室列表清单"])
        sheet = workbook["教室1"]
        self.assertEqual(sheet.cell(row=1, column=1).value, "教室1")
        self.assertIn("A1、对应工作表标签", sheet.cell(row=1, column=1).comment.text)
        self.assertEqual(
            [sheet.cell(row=2, column=index).value for index in range(1, 10)],
            ["设备名称", "参数", "数量", "单位", "品牌", "预算单价", "预算总价", "图片", "型号"],
        )
        self.assertEqual(sheet.cell(row=3, column=1).value, "一、通用设备")
        self.assertEqual(sheet.cell(row=4, column=1).value, "1.1显示设备")
        self.assertTrue(all(sheet.cell(row=5, column=index).value is None for index in range(1, 10)))
        self.assertEqual(sheet.cell(row=21, column=1).value, "三、系统集成")
        self.assertTrue(all(sheet.cell(row=22, column=index).value is None for index in range(1, 10)))
        values = [cell.value for row in sheet.iter_rows() for cell in row]
        self.assertNotIn("线材附件", values)
        self.assertNotIn("安装调试", values)
        self.assertNotIn("产品清单", workbook.sheetnames)
        self.assertNotIn("教室清单", workbook.sheetnames)
        classroom_sheet = workbook["教室列表清单"]
        self.assertIn("A1、对应工作表标签", classroom_sheet.cell(row=1, column=1).comment.text)
        self.assertEqual(
            [classroom_sheet.cell(row=2, column=index).value for index in range(1, 5)],
            ["序号", "教室名称", "教室数量", "教室号"],
        )
        self.assertEqual(
            [classroom_sheet.cell(row=3, column=index).value for index in range(1, 5)],
            [1, "教室1", 1, None],
        )

    def test_project_import_without_sequence_preserves_unmatched_temp_product_data(self):
        opportunity = Opportunity.objects.create(
            name="新模板项目", customer_name="客户", owner=self.user, order_type="项目销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity, name="新模板方案", created_by=self.user, review_status="draft",
        )
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "图书室"
        sheet.append(["图书室"])
        sheet.append(["设备名称", "参数", "数量", "单位", "品牌", "预算单价", "预算总价", "图片", "型号"])
        sheet.append(["一、设备"])
        sheet.append(["1.1显示设备"])
        sheet.append(["未建档一体机", "用户 Excel 参数", 2, "台", "测试品牌", 888, 1776, None, "NEW-888"])
        sheet.append(["二、系统集成"])
        sheet.append(["线材附件", "现场填写的线材内容", 1, "项", "定制", 99, 99, None, "定制"])
        image_stream = io.BytesIO()
        PillowImage.new("RGB", (8, 8), color=(37, 99, 235)).save(image_stream, format="PNG")
        image_stream.seek(0)
        sheet.add_image(WorksheetImage(image_stream), "H5")
        upload_stream = io.BytesIO()
        workbook.save(upload_stream)
        upload = SimpleUploadedFile(
            "无序号项目模板.xlsx",
            upload_stream.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

        with tempfile.TemporaryDirectory() as media_root, self.settings(
            MEDIA_ROOT=media_root,
            MEDIA_URL="/maijie-mall-media/",
        ):
            response = import_solution(self.request(f"/solutions/{solution.id}/import", upload), solution.id)
            self.assertEqual(response.status_code, 200)
            draft = SolutionWorkingDraft.objects.get(solution=solution, user=self.user)
            self.assertEqual([item["sort_order"] for item in draft.payload["items"]], [0, 1])
            unmatched = draft.payload["items"][0]
            self.assertFalse(unmatched["snapshot_json"]["import_unmatched"])
            self.assertTrue(unmatched["snapshot_json"]["temp_product_id"])
            self.assertIsNone(unmatched["snapshot_json"]["guide_price"])
            self.assertEqual(
                unmatched["snapshot_json"]["pricing_overrides"]["proposed_budget_unit_price"],
                888.0,
            )
            self.assertEqual(unmatched["snapshot_json"]["brand"], "测试品牌")
            self.assertEqual(unmatched["snapshot_json"]["archive_parameters"][0]["scheme"], "用户 Excel 参数")
            image_url = unmatched["snapshot_json"]["image_url"]
            self.assertTrue(image_url.startswith("/maijie-mall-media/products/temp/"))
            self.assertTrue((Path(media_root) / image_url.removeprefix("/maijie-mall-media/")).is_file())

            fixed = draft.payload["items"][1]
            self.assertEqual(fixed["snapshot_json"]["project_parameter"], "现场填写的线材内容")
            exported = export_solution(
                self.export_request(
                    f"/exports/solutions/{solution.id}",
                    {"sections": "products,classrooms", "parameter_type": "scheme", "use_working_draft": "1"},
                ),
                solution.id,
            )
            exported_workbook = __import__("openpyxl").load_workbook(io.BytesIO(exported.content), data_only=True)
            fixed_row = next(
                row for row in exported_workbook["图书室"].iter_rows(values_only=True)
                if len(row) > 1 and row[1] == "线材附件"
            )
            self.assertEqual(fixed_row[2], "1.现场填写的线材内容")

    def test_project_import_reads_wps_excel_cell_image(self):
        opportunity = Opportunity.objects.create(
            name="单元格图片项目", customer_name="客户", owner=self.user, order_type="项目销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity, name="单元格图片方案", created_by=self.user, review_status="draft",
        )
        with tempfile.TemporaryDirectory() as media_root, self.settings(
            MEDIA_ROOT=media_root,
            MEDIA_URL="/maijie-mall-media/",
        ):
            response = import_solution(
                self.request(f"/solutions/{solution.id}/import", self.workbook_with_cell_image()),
                solution.id,
            )
            self.assertEqual(response.status_code, 200)
            snapshot = SolutionWorkingDraft.objects.get(solution=solution, user=self.user).payload["items"][0]["snapshot_json"]
            self.assertTrue(snapshot["image_url"].startswith("/maijie-mall-media/products/temp/"))
            self.assertTrue((Path(media_root) / snapshot["image_url"].removeprefix("/maijie-mall-media/")).is_file())

    def test_project_import_accepts_excel_cell_image_larger_than_ten_megabytes(self):
        opportunity = Opportunity.objects.create(
            name="大图单元格项目", customer_name="客户", owner=self.user, order_type="项目销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity, name="大图单元格方案", created_by=self.user, review_status="draft",
        )
        image_padding = 10 * 1024 * 1024
        with tempfile.TemporaryDirectory() as media_root, self.settings(
            MEDIA_ROOT=media_root,
            MEDIA_URL="/maijie-mall-media/",
        ):
            response = import_solution(
                self.request(
                    f"/solutions/{solution.id}/import",
                    self.workbook_with_cell_image(image_padding=image_padding),
                ),
                solution.id,
            )

            self.assertEqual(response.status_code, 200)
            snapshot = SolutionWorkingDraft.objects.get(
                solution=solution,
                user=self.user,
            ).payload["items"][0]["snapshot_json"]
            imported_path = Path(media_root) / snapshot["image_url"].removeprefix("/maijie-mall-media/")
            self.assertGreater(imported_path.stat().st_size, 10 * 1024 * 1024)

    def test_project_export_can_be_imported_without_format_conversion(self):
        source_opportunity = Opportunity.objects.create(
            name="导出源项目", customer_name="客户", owner=self.user, order_type="项目销售",
        )
        source = Solution.objects.create(
            opportunity=source_opportunity,
            name="导出源方案",
            created_by=self.user,
            review_status="draft",
            classroom_configs={
                "第一教室": {
                    "count": 3,
                    "numbers": ["101", "102", "103"],
                    "categories": [{
                        "key": "equipment", "code": "一、", "name": "设备",
                        "children": [{"key": "computer", "code": "1.2", "name": "电脑设备"}],
                    }],
                },
                "第二教室": {"count": 2, "numbers": ["201", "202"]},
            },
        )
        product = Product.objects.create(
            name="回环电脑", full_name="回环电脑", model="ROUND-1", brand="迈杰", unit="台",
            category=self.category, sku="IMPORT-ROUND-1", a1_price=100, guide_price=150,
            dealer_price=140, status="active", archive_parameters=[{"scheme": "回环方案参数"}],
        )
        SolutionItem.objects.create(
            solution=source,
            product=product,
            classroom_type="第一教室",
            snapshot_json={
                "name": product.name,
                "model": product.model,
                "brand": product.brand,
                "unit": product.unit,
                "archive_parameters": [{"scheme": "回环方案参数"}],
                "classroom_category": {
                    "group_key": "equipment", "group_name": "设备",
                    "child_key": "computer", "child_name": "电脑设备",
                },
            },
            quantity=2,
            a1_unit_price=100,
            dealer_unit_price=140,
            actual_factory_unit_price=150,
            bid_unit_price=180,
            budget_audit_margin_rate=10,
        )
        exported = export_solution(
            self.export_request(
                f"/exports/solutions/{source.id}",
                {"sections": "products,classrooms", "parameter_type": "scheme"},
            ),
            source.id,
        )
        exported_workbook = __import__("openpyxl").load_workbook(io.BytesIO(exported.content), data_only=True)
        self.assertEqual(exported_workbook["第一教室"].cell(row=5, column=3).value, "1.回环方案参数")
        target_opportunity = Opportunity.objects.create(
            name="导入目标项目", customer_name="客户", owner=self.user, order_type="项目销售",
        )
        target = Solution.objects.create(
            opportunity=target_opportunity, name="导入目标方案", created_by=self.user, review_status="draft",
        )
        uploaded = SimpleUploadedFile(
            "导出的项目方案.xlsx",
            exported.content,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

        response = import_solution(self.request(f"/solutions/{target.id}/import", uploaded), target.id)

        self.assertEqual(response.status_code, 200)
        draft = SolutionWorkingDraft.objects.get(solution=target, user=self.user)
        self.assertEqual(draft.payload["roomCounts"], {"第一教室": 3, "第二教室": 2})
        self.assertEqual(draft.payload["roomNumbers"], {
            "第一教室": ["101", "102", "103"],
            "第二教室": ["201", "202"],
        })
        self.assertEqual(len(draft.payload["items"]), 1)

        imported = draft.payload["items"][0]
        self.assertEqual(imported["product_id"], product.id)
        self.assertEqual(imported["classroom_type"], "第一教室")
        self.assertEqual(imported["quantity"], 2)
        self.assertEqual(imported["snapshot_json"]["classroom_category"]["child_key"], "")
        self.assertEqual(imported["snapshot_json"]["pricing_overrides"]["proposed_budget_unit_price"], 200.0)

        reexported = export_solution(
            self.export_request(
                f"/exports/solutions/{target.id}",
                {
                    "sections": "products,classrooms",
                    "parameter_type": "scheme",
                    "use_working_draft": "1",
                },
            ),
            target.id,
        )
        reexported_workbook = __import__("openpyxl").load_workbook(io.BytesIO(reexported.content), data_only=True)
        self.assertEqual(reexported_workbook["第一教室"].cell(row=5, column=7).value, 200.0)
        self.assertEqual(reexported_workbook["教室列表清单"].cell(row=3, column=4).value, "101、102、103")

        workbook_with_extra_summary_row = __import__("openpyxl").load_workbook(io.BytesIO(exported.content))
        workbook_with_extra_summary_row["教室列表清单"].append([99, "不存在的汇总行教室", 9])
        extra_stream = io.BytesIO()
        workbook_with_extra_summary_row.save(extra_stream)
        response = import_solution(
            self.request(
                f"/solutions/{target.id}/import",
                SimpleUploadedFile(
                    "带额外汇总行的项目方案.xlsx",
                    extra_stream.getvalue(),
                    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            ),
            target.id,
        )
        self.assertEqual(response.status_code, 200)
        draft.refresh_from_db()
        self.assertEqual(draft.payload["roomCounts"], {"第一教室": 3, "第二教室": 2})
        self.assertEqual(draft.payload["roomNumbers"]["第一教室"], ["101", "102", "103"])
        self.assertEqual(len(draft.payload["items"]), 1)

    def test_empty_project_export_restores_empty_classrooms_and_counts(self):
        source_opportunity = Opportunity.objects.create(
            name="空方案导出源项目", customer_name="客户", owner=self.user, order_type="项目销售",
        )
        source = Solution.objects.create(
            opportunity=source_opportunity,
            name="空方案导出源方案",
            created_by=self.user,
            review_status="draft",
            classroom_configs={
                "空教室一": {"count": 4, "numbers": ["A101", "A102", "A103", "A104"]},
                "空教室二": {"count": 2, "numbers": ["B201", "B202"]},
            },
        )
        exported = export_solution(
            self.export_request(
                f"/exports/solutions/{source.id}",
                {"sections": "products,classrooms", "parameter_type": "scheme"},
            ),
            source.id,
        )
        target_opportunity = Opportunity.objects.create(
            name="空方案导入目标项目", customer_name="客户", owner=self.user, order_type="项目销售",
        )
        target = Solution.objects.create(
            opportunity=target_opportunity,
            name="空方案导入目标方案",
            created_by=self.user,
            review_status="draft",
        )
        response = import_solution(
            self.request(
                f"/solutions/{target.id}/import",
                SimpleUploadedFile(
                    "空项目方案.xlsx",
                    exported.content,
                    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            ),
            target.id,
        )
        self.assertEqual(response.status_code, 200)
        draft = SolutionWorkingDraft.objects.get(solution=target, user=self.user)
        self.assertEqual(draft.payload["items"], [])
        self.assertEqual(draft.payload["roomCounts"], {"空教室一": 4, "空教室二": 2})
        self.assertEqual(draft.payload["roomNumbers"], {
            "空教室一": ["A101", "A102", "A103", "A104"],
            "空教室二": ["B201", "B202"],
        })
        self.assertEqual(
            draft.payload["extraClassrooms"],
            [{"name": "空教室一"}, {"name": "空教室二"}],
        )

    def test_project_export_embeds_temp_product_image_from_json_url_list(self):
        opportunity = Opportunity.objects.create(
            name="临时商品图片项目", customer_name="客户", owner=self.user, order_type="项目销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="临时商品图片方案",
            created_by=self.user,
            review_status="draft",
            classroom_configs={
                "图片教室": {
                    "count": 1,
                    "categories": [{
                        "key": "equipment", "code": "一、", "name": "设备",
                        "children": [{"key": "computer", "code": "1.2", "name": "电脑设备"}],
                    }],
                },
            },
        )
        image_url = "/maijie-mall-media/products/temp/export-temp-product.png"
        SolutionItem.objects.create(
            solution=solution,
            classroom_type="图片教室",
            snapshot_json={
                "name": "临时图片产品",
                "model": "TEMP-IMAGE-1",
                "brand": "迈杰",
                "unit": "台",
                "temp_product_id": 999999,
                "image_url": json.dumps([image_url]),
                "classroom_category": {
                    "group_key": "equipment", "group_name": "设备",
                    "child_key": "computer", "child_name": "电脑设备",
                },
            },
            quantity=1,
            a1_unit_price=100,
            dealer_unit_price=120,
            actual_factory_unit_price=120,
            bid_unit_price=150,
        )

        with tempfile.TemporaryDirectory() as media_root, self.settings(
            MEDIA_ROOT=media_root,
            MEDIA_URL="/maijie-mall-media/",
        ):
            image_path = Path(media_root) / "products/temp/export-temp-product.png"
            image_path.parent.mkdir(parents=True, exist_ok=True)
            PillowImage.new("RGB", (24, 16), color=(37, 99, 235)).save(image_path, format="PNG")

            response = export_solution(
                self.export_request(
                    f"/exports/solutions/{solution.id}",
                    {"sections": "products,classrooms", "parameter_type": "scheme"},
                ),
                solution.id,
            )
            workbook = __import__("openpyxl").load_workbook(io.BytesIO(response.content))

        sheet = workbook["图片教室"]
        product_row = next(
            cell.row for cell in sheet["B"] if cell.value == "临时图片产品"
        )
        self.assertEqual(len(sheet._images), 1)
        self.assertEqual(sheet._images[0].anchor._from.col, 8)
        self.assertEqual(sheet._images[0].anchor._from.row, product_row - 1)

    def test_product_and_project_exports_round_trip_multiple_customization_images(self):
        with tempfile.TemporaryDirectory() as media_root, self.settings(
            MEDIA_ROOT=media_root,
            MEDIA_URL="/maijie-mall-media/",
        ):
            customization_folder = Path(media_root) / "solutions/customization"
            customization_folder.mkdir(parents=True, exist_ok=True)
            for index, color in enumerate(((37, 99, 235), (239, 68, 68)), 1):
                PillowImage.new("RGB", (32, 24), color=color).save(
                    customization_folder / f"custom-{index}.png",
                    format="PNG",
                )
            attachments = [
                {
                    "name": f"定制图{index}.png",
                    "url": f"/maijie-mall-media/solutions/customization/custom-{index}.png",
                    "size": (customization_folder / f"custom-{index}.png").stat().st_size,
                }
                for index in (1, 2)
            ]

            for business_type in ("产品销售", "项目销售"):
                with self.subTest(business_type=business_type):
                    classroom_configs = (
                        {
                            "定制教室": {
                                "count": 1,
                                "categories": [{
                                    "key": "equipment", "code": "一、", "name": "设备",
                                    "children": [{
                                        "key": "computer", "code": "1.2", "name": "电脑设备",
                                    }],
                                }],
                            },
                            "第二教室": {
                                "count": 1,
                                "categories": [{
                                    "key": "equipment", "code": "一、", "name": "设备",
                                    "children": [{
                                        "key": "computer", "code": "1.2", "name": "电脑设备",
                                    }],
                                }],
                            },
                        }
                        if business_type == "项目销售" else {}
                    )
                    opportunity = Opportunity.objects.create(
                        name=f"{business_type}定制图片源",
                        customer_name="客户",
                        owner=self.user,
                        order_type=business_type,
                    )
                    solution = Solution.objects.create(
                        opportunity=opportunity,
                        name=f"{business_type}定制图片方案",
                        created_by=self.user,
                        review_status="draft",
                        classroom_configs=classroom_configs,
                    )
                    suffix = "PRODUCT" if business_type == "产品销售" else "PROJECT"
                    product = Product.objects.create(
                        name=f"{business_type}定制产品",
                        full_name=f"{business_type}定制产品",
                        model=f"CUSTOM-{suffix}",
                        brand="迈杰",
                        unit="台",
                        category=self.category,
                        sku=f"CUSTOM-{suffix}",
                        a1_price=100,
                        guide_price=150,
                        dealer_price=140,
                        status="active",
                        archive_parameters=[{"scheme": "定制方案参数"}],
                    )
                    snapshot = {
                        "name": product.name,
                        "model": product.model,
                        "brand": product.brand,
                        "unit": product.unit,
                        "archive_parameters": product.archive_parameters,
                        "quote_customization": {
                            "enabled": True,
                            "content": "-台面开孔并喷涂指定颜色",
                            "attachments": attachments,
                        },
                    }
                    if business_type == "项目销售":
                        snapshot["classroom_category"] = {
                            "group_key": "equipment", "group_name": "设备",
                            "child_key": "computer", "child_name": "电脑设备",
                        }
                    SolutionItem.objects.create(
                        solution=solution,
                        product=product,
                        classroom_type="定制教室" if business_type == "项目销售" else "",
                        snapshot_json=snapshot,
                        quantity=2,
                        a1_unit_price=100,
                        dealer_unit_price=140,
                        actual_factory_unit_price=150,
                        bid_unit_price=180,
                    )
                    if business_type == "项目销售":
                        SolutionItem.objects.create(
                            solution=solution,
                            product=product,
                            classroom_type="第二教室",
                            snapshot_json=deepcopy(snapshot),
                            quantity=1,
                            a1_unit_price=100,
                            dealer_unit_price=140,
                            actual_factory_unit_price=150,
                            bid_unit_price=180,
                        )

                    minimal_query = {"sections": "products", "parameter_type": "scheme"}
                    if business_type == "项目销售":
                        minimal_query["sections"] = "products,classrooms"
                    minimal = export_solution(
                        self.export_request(f"/exports/solutions/{solution.id}", minimal_query),
                        solution.id,
                    )
                    minimal_workbook = __import__("openpyxl").load_workbook(io.BytesIO(minimal.content))
                    sheet_name = "产品清单" if business_type == "产品销售" else "定制教室"
                    minimal_sheet = minimal_workbook[sheet_name]
                    minimal_headers = [
                        minimal_sheet.cell(row=2, column=column).value
                        for column in range(1, minimal_sheet.max_column + 1)
                    ]
                    self.assertEqual(minimal_headers[-3:], ["定制内容", "定制图片1", "定制图片2"])
                    product_row = next(cell.row for cell in minimal_sheet["B"] if cell.value == product.name)
                    self.assertEqual(minimal_sheet.cell(row=product_row, column=len(minimal_headers) - 2).value, "'-台面开孔并喷涂指定颜色")
                    self.assertEqual(
                        sorted(image.anchor._from.col + 1 for image in minimal_sheet._images),
                        [len(minimal_headers) - 1, len(minimal_headers)],
                    )

                    full_query = {**minimal_query}
                    full_query[
                        "product_field_mode" if business_type == "产品销售" else "project_field_mode"
                    ] = "full"
                    full = export_solution(
                        self.export_request(f"/exports/solutions/{solution.id}", full_query),
                        solution.id,
                    )
                    full_workbook = __import__("openpyxl").load_workbook(io.BytesIO(full.content))
                    full_sheet = full_workbook[sheet_name]
                    full_headers = [
                        full_sheet.cell(row=2, column=column).value
                        for column in range(1, full_sheet.max_column + 1)
                    ]
                    self.assertEqual(full_headers[-3:], ["定制内容", "定制图片1", "定制图片2"])

                    target_opportunity = Opportunity.objects.create(
                        name=f"{business_type}定制图片目标",
                        customer_name="客户",
                        owner=self.user,
                        order_type=business_type,
                    )
                    target = Solution.objects.create(
                        opportunity=target_opportunity,
                        name=f"{business_type}定制图片回导",
                        created_by=self.user,
                        review_status="draft",
                    )
                    response = import_solution(
                        self.request(
                            f"/solutions/{target.id}/import",
                            SimpleUploadedFile(
                                "定制图片回导.xlsx",
                                minimal.content,
                                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            ),
                        ),
                        target.id,
                    )
                    self.assertEqual(response.status_code, 200)
                    imported_items = SolutionWorkingDraft.objects.get(
                        solution=target,
                        user=self.user,
                    ).payload["items"]
                    imported = imported_items[0]["snapshot_json"]["quote_customization"]
                    self.assertEqual(imported["content"], "-台面开孔并喷涂指定颜色")
                    self.assertEqual(len(imported["attachments"]), 2)
                    for attachment in imported["attachments"]:
                        self.assertTrue(attachment["url"].startswith(
                            "/maijie-mall-media/solutions/customization/"
                        ))
                        imported_path = Path(media_root) / attachment["url"].removeprefix(
                            "/maijie-mall-media/"
                        )
                        self.assertTrue(imported_path.is_file())
                        self.assertEqual(len(attachment["sha256"]), 64)
                    if business_type == "项目销售":
                        self.assertEqual(len(imported_items), 2)
                        self.assertEqual(
                            [item["url"] for item in imported["attachments"]],
                            [
                                item["url"]
                                for item in imported_items[1]["snapshot_json"]["quote_customization"]["attachments"]
                            ],
                        )
                        imported_payload = SolutionWorkingDraft.objects.get(
                            solution=target,
                            user=self.user,
                        ).payload
                        imported_payload["change_description"] = "验证二次导入汇总"
                        imported_payload["classroom_configs"] = {
                            name: {
                                "count": count,
                                "categories": imported_payload["roomCategoryConfigs"].get(name, []),
                            }
                            for name, count in imported_payload["roomCounts"].items()
                        }
                        imported_version = _create_solution_version(
                            self.request(
                                f"/solutions/{target.id}/versions",
                                self.workbook_file(),
                            ),
                            target,
                            imported_payload,
                            self.user,
                        )
                        second_export = export_solution(
                            self.export_request(
                                f"/exports/solutions/{imported_version.id}",
                                {"sections": "products,classrooms", "parameter_type": "scheme"},
                            ),
                            imported_version.id,
                        )
                        second_workbook = __import__("openpyxl").load_workbook(
                            io.BytesIO(second_export.content),
                            data_only=False,
                        )
                        self.assertEqual(
                            sum(
                                cell.value == product.name
                                for cell in second_workbook["产品汇总清单"]["B"]
                            ),
                            1,
                        )

    def test_project_export_supports_minimal_and_full_field_modes(self):
        opportunity = Opportunity.objects.create(
            name="完整字段项目", customer_name="客户", owner=self.user, order_type="项目销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="完整字段方案",
            created_by=self.user,
            review_status="draft",
            classroom_configs={
                "第一教室": {
                    "count": 3,
                    "numbers": ["东101", "东102", "东103"],
                    "categories": [{
                        "key": "equipment", "code": "一、", "name": "设备",
                        "children": [{"key": "computer", "code": "1.2", "name": "电脑设备"}],
                    }],
                },
            },
        )
        product = Product.objects.create(
            name="完整字段电脑", full_name="完整字段电脑", model="FULL-1", brand="迈杰", unit="台",
            category=self.category, sku="EXPORT-FULL-1", kingdee_code="001.02.003", a1_price=100, guide_price=150,
            dealer_price=140, status="active", archive_parameters=[{"scheme": "完整方案参数"}],
        )
        SolutionItem.objects.create(
            solution=solution,
            product=product,
            classroom_type="第一教室",
            snapshot_json={
                "name": product.name,
                "model": product.model,
                "brand": product.brand,
                "unit": product.unit,
                "manual_product_ownership": "外购",
                "archive_parameters": [{"scheme": "完整方案参数"}],
                "option_summary": "支架：双屏支架",
                "quote_customization": {"enabled": True, "content": "深灰色喷涂", "attachments": []},
                "pricing_overrides": {
                    "proposed_bid_unit_price": 160,
                    "proposed_budget_unit_price": 200,
                },
                "classroom_category": {
                    "group_key": "equipment", "group_name": "设备",
                    "child_key": "computer", "child_name": "电脑设备",
                },
            },
            quantity=2,
            a1_unit_price=100,
            dealer_unit_price=140,
            actual_factory_unit_price=120,
            dealer_margin_rate=25,
            bid_unit_price=160,
            budget_audit_margin_rate=20,
            remark="完整字段备注",
        )

        minimal = export_solution(
            self.export_request(
                f"/exports/solutions/{solution.id}",
                {"sections": "products,classrooms", "parameter_type": "scheme"},
            ),
            solution.id,
        )
        minimal_workbook = __import__("openpyxl").load_workbook(io.BytesIO(minimal.content), data_only=False)
        self.assertIn("教室清单（仅预算价）.xlsx", unquote(minimal["Content-Disposition"]))
        self.assertEqual(minimal_workbook.calculation.calcMode, "auto")
        self.assertTrue(minimal_workbook.calculation.fullCalcOnLoad)
        self.assertTrue(minimal_workbook.calculation.forceFullCalc)
        self.assertIn("A1、对应工作表标签", minimal_workbook["第一教室"].cell(row=1, column=1).comment.text)
        self.assertIn("A1、对应工作表标签", minimal_workbook["教室列表清单"].cell(row=1, column=1).comment.text)
        self.assertEqual(
            [minimal_workbook["第一教室"].cell(row=2, column=index).value for index in range(1, 13)],
            [
                "序号", "设备名称", "参数", "数量", "单位", "品牌", "预算单价", "预算总价",
                "图片", "型号", "定制内容", "定制图片",
            ],
        )
        minimal_room_total = [
            minimal_workbook["第一教室"].cell(
                row=minimal_workbook["第一教室"].max_row,
                column=index,
            ).value
            for index in range(1, 13)
        ]
        self.assertEqual(minimal_room_total[:7], ["合计", None, None, None, None, None, None])
        self.assertEqual(minimal_room_total[7], "=SUM('第一教室'!$H$5:$H$5)")
        self.assertEqual(minimal_room_total[8:], [None, None, None, None])
        self.assertEqual(minimal_workbook["第一教室"].cell(row=5, column=8).value, "=D5*G5")
        self.assertEqual(
            [minimal_workbook["教室列表清单"].cell(row=2, column=index).value for index in range(1, 15)],
            [
                "序号", "教室名称", "教室数量", "教室号", "单间预算价", "预算价合计",
                "单间设备金额", "设备总金额", "单间家具金额", "家具总金额",
                "单间装修金额", "装修总金额", "单间服务金额", "服务总金额",
            ],
        )
        minimal_classroom_row = [
            minimal_workbook["教室列表清单"].cell(row=3, column=index).value
            for index in range(1, 15)
        ]
        self.assertEqual(minimal_classroom_row[:4], [1, "第一教室", 3, "东101、东102、东103"])
        self.assertEqual(minimal_classroom_row[4], "='第一教室'!$H$6")
        self.assertEqual(minimal_classroom_row[5], "=E3*C3")
        self.assertEqual(minimal_classroom_row[6], "=SUM('第一教室'!$H$5:$H$5)")
        self.assertEqual(minimal_classroom_row[7], "=G3*C3")
        self.assertTrue(all(value == "=0" or value.startswith("=") for value in minimal_classroom_row[8:]))
        minimal_summary = minimal_workbook["产品汇总清单"]
        self.assertIn("'第一教室'!$D$5", minimal_summary.cell(row=3, column=4).value)
        self.assertIn("'教室列表清单'!$C$3", minimal_summary.cell(row=3, column=4).value)
        self.assertIn("'第一教室'!$H$5", minimal_summary.cell(row=3, column=8).value)

        full = export_solution(
            self.export_request(
                f"/exports/solutions/{solution.id}",
                {
                    "sections": "products,classrooms",
                    "parameter_type": "scheme",
                    "project_field_mode": "full",
                },
            ),
            solution.id,
        )
        full_workbook = __import__("openpyxl").load_workbook(io.BytesIO(full.content), data_only=False)
        self.assertIn("教室清单（含成本价）.xlsx", unquote(full["Content-Disposition"]))
        expected_headers = [
            "序号", "设备名称", "参数", "型号", "品牌", "产品属性",
            "单间数量", "总数量", "单位", "A1单价", "推荐出厂价", "业务员报价", "业务员毛利率",
            "经销商毛利率", "经销商拟中标价", "预算审计余量", "拟预算价", "拟预算合计", "图片", "备注",
            "金蝶代码",
            "定制内容", "定制图片",
        ]
        room_sheet = full_workbook["第一教室"]
        self.assertEqual(
            [room_sheet.cell(row=2, column=index).value for index in range(1, len(expected_headers) + 1)],
            expected_headers,
        )
        self.assertIn("A3:W3", {str(cell_range) for cell_range in room_sheet.merged_cells.ranges})
        row = [room_sheet.cell(row=5, column=index).value for index in range(1, len(expected_headers) + 1)]
        self.assertEqual(row[1:6], [
            "完整字段电脑", "1.完整方案参数", "FULL-1", "迈杰", "自有",
        ])
        self.assertEqual(row[6], 2)
        self.assertEqual(row[7], "=G5*'教室列表清单'!$C$3")
        self.assertEqual(row[8:12], ["台", 100.0, 140.0, 120.0])
        self.assertEqual(row[12], "=IFERROR((L5-J5)/L5*100,0)")
        self.assertEqual(row[13], "=IFERROR((O5-L5)/O5*100,0)")
        self.assertEqual(row[14], 160.0)
        self.assertEqual(row[15], "=IFERROR((Q5-O5)/Q5*100,0)")
        self.assertEqual(row[16], 200.0)
        self.assertEqual(row[17], "=Q5*H5")
        self.assertEqual(row[19], "完整字段备注")
        self.assertEqual(row[20], "001.02.003")
        self.assertEqual(row[21], "深灰色喷涂")
        full_room_total = [
            room_sheet.cell(row=room_sheet.max_row, column=index).value
            for index in range(1, len(expected_headers) + 1)
        ]
        self.assertEqual(full_room_total[0], "合计")
        self.assertTrue(all(value is None for value in full_room_total[1:17]))
        self.assertEqual(full_room_total[17], "=SUM('第一教室'!$R$5:$R$5)")
        self.assertTrue(all(value is None for value in full_room_total[18:]))

        summary_sheet = full_workbook["产品汇总清单"]
        self.assertEqual(
            [summary_sheet.cell(row=2, column=index).value for index in range(1, len(expected_headers) + 1)],
            expected_headers,
        )
        self.assertEqual(summary_sheet.cell(row=3, column=7).value, "=SUM('第一教室'!$G$5)")
        self.assertIn("'第一教室'!$H$5", summary_sheet.cell(row=3, column=8).value)
        self.assertIn("'第一教室'!$R$5", summary_sheet.cell(row=3, column=18).value)
        self.assertEqual(summary_sheet.cell(row=4, column=8).value, "=SUM(H3:H3)")
        self.assertEqual(summary_sheet.cell(row=4, column=18).value, "=SUM(R3:R3)")
        self.assertEqual(summary_sheet.cell(row=3, column=21).value, "001.02.003")

        classroom_headers = [
            "序号", "教室名称", "教室数量", "教室号",
            "单间成本价", "单间出厂价", "业务员成本金额", "业务员出货金额", "业务员毛利润", "业务员毛利率",
            "经销商成本金额", "经销商拟投标金额", "经销商毛利润", "经销商毛利率",
            "预算拟投标金额", "预算折扣率", "单间预算价", "预算价合计",
        ]
        classroom_sheet = full_workbook["教室列表清单"]
        self.assertEqual(
            [classroom_sheet.cell(row=2, column=index).value for index in range(1, len(classroom_headers) + 1)],
            classroom_headers,
        )
        classroom_row = [
            classroom_sheet.cell(row=3, column=index).value for index in range(1, len(classroom_headers) + 1)
        ]
        self.assertEqual(classroom_row[:4], [1, "第一教室", 3, "东101、东102、东103"])
        self.assertIn("'第一教室'!$J$5:$J$5", classroom_row[4])
        self.assertIn("'第一教室'!$L$5:$L$5", classroom_row[5])
        self.assertEqual(classroom_row[6:11], ["=E3*C3", "=F3*C3", "=H3-G3", "=IFERROR(I3/H3*100,0)", "=H3"])
        self.assertIn("'第一教室'!$O$5:$O$5", classroom_row[11])
        self.assertEqual(classroom_row[12:16], ["=L3-K3", "=IFERROR(M3/L3*100,0)", "=L3", "=IFERROR(O3/R3*100,0)"])
        self.assertIn("'第一教室'!$Q$5:$Q$5", classroom_row[16])
        self.assertEqual(classroom_row[17], "=Q3*C3")

        target_opportunity = Opportunity.objects.create(
            name="完整字段回导项目", customer_name="客户", owner=self.user, order_type="项目销售",
        )
        target = Solution.objects.create(
            opportunity=target_opportunity,
            name="完整字段回导方案",
            created_by=self.user,
            review_status="draft",
        )
        uploaded = SimpleUploadedFile(
            "教室清单（含成本价）.xlsx",
            full.content,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response = import_solution(
            self.request(f"/solutions/{target.id}/import", uploaded),
            target.id,
        )
        self.assertEqual(response.status_code, 200)
        imported_draft = SolutionWorkingDraft.objects.get(solution=target, user=self.user)
        self.assertEqual(imported_draft.payload["roomCounts"], {"第一教室": 3})
        self.assertEqual(imported_draft.payload["roomNumbers"], {"第一教室": ["东101", "东102", "东103"]})
        self.assertEqual(len(imported_draft.payload["items"]), 1)
        imported_item = imported_draft.payload["items"][0]
        self.assertEqual(imported_item["product_id"], product.id)
        self.assertEqual(imported_item["quantity"], 2)
        self.assertEqual(imported_item["snapshot_json"]["product_attribute"], "自有")
        self.assertTrue(imported_item["snapshot_json"]["quote_customization"]["enabled"])
        self.assertEqual(imported_item["snapshot_json"]["quote_customization"]["content"], "深灰色喷涂")
        self.assertEqual(imported_item["bid_unit_price"], 160.0)
        self.assertEqual(imported_item["budget_audit_margin_rate"], 20.0)
        self.assertEqual(imported_item["snapshot_json"]["pricing_overrides"], {
            "proposed_bid_unit_price": 160.0,
            "proposed_budget_unit_price": 200.0,
        })
        self.assertEqual(imported_item["remark"], "完整字段备注")

    def test_matched_import_uses_archive_quote_when_excel_quote_is_empty(self):
        opportunity = Opportunity.objects.create(
            name="空报价项目", customer_name="客户", owner=self.user, order_type="产品销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity, name="空报价方案", created_by=self.user, review_status="draft",
        )
        Product.objects.create(
            name="空报价屏", full_name="空报价屏", model="EMPTY-1", category=self.category,
            sku="IMPORT-EMPTY-1", a1_price=100, guide_price=180, dealer_price=170, status="active",
        )
        response = import_solution(
            self.request(f"/solutions/{solution.id}/import", self.workbook_with_rows(
                ["产品名称", "型号", "数量", "业务员报价"],
                [["空报价屏", "EMPTY-1", 1, None]],
            )),
            solution.id,
        )
        self.assertEqual(response.status_code, 200)
        draft = SolutionWorkingDraft.objects.get(solution=solution, user=self.user)
        payload = {
            **draft.payload,
            "change_description": "导入 Excel",
            "classroom_configs": {},
            "quote_units": [],
            "items": draft.payload["items"],
        }
        version = _create_solution_version(self.request(f"/solutions/{solution.id}/versions", self.workbook_file()), solution, payload, self.user)
        self.assertEqual(version.items.get().actual_factory_unit_price, 100)

    def test_new_classroom_taxonomy_exports_legacy_rows_and_round_trips_all_categories(self):
        from .classroom_categories import classroom_item_category
        from openpyxl import load_workbook
        opportunity = Opportunity.objects.create(name="新分级项目", customer_name="客户", owner=self.user, order_type="项目销售")
        source = Solution.objects.create(opportunity=opportunity, name="新分级方案", created_by=self.user, review_status="draft",
            classroom_configs={"分类教室": {"count": 2}})
        cases = [
            ("显示屏", "display"), ("讲台", "console-control"), ("音响", "sound-reinforcement"),
            ("录播主机", "recording"), ("交换机", "network"),
            ("班牌屏", "special-equipment"), ("门禁终端", "special-equipment"),
            ("标考终端", "standardized-exam"), ("旧电脑", "computer"),
        ]
        expected = {}
        for index, (name, child) in enumerate(cases):
            product = Product.objects.create(name=name, full_name=name, model=f"TAX-{index}", category=self.category,
                sku=f"TAX-{index}", a1_price=10, salesperson_price=20, guide_price=30, dealer_price=30, status="active")
            snapshot = {"name": name, "model": product.model, "unit": "台", "_solution_manual_order": index,
                "classroom_category": {"group_key": "equipment", "group_name": "设备", "child_key": child}}
            expected[name] = classroom_item_category(snapshot)
            SolutionItem.objects.create(solution=source, product=product, classroom_type="分类教室", snapshot_json=snapshot,
                quantity=index + 1, sort_order=index, a1_unit_price=10, actual_factory_unit_price=20,
                dealer_unit_price=30, bid_unit_price=30)
        exported = export_solution(self.export_request(f"/exports/solutions/{source.id}", {"project_field_mode": "minimal", "sections": "products,classrooms"}), source.id)
        self.assertEqual(exported.status_code, 200)
        workbook = load_workbook(io.BytesIO(exported.content))
        sheet = workbook["分类教室"]
        labels = [sheet.cell(row, 1).value for row in range(3, sheet.max_row + 1)]
        self.assertIn("一、通用设备", labels)
        self.assertIn("二、专用设备", labels)
        self.assertIn("2.1班牌设备", labels)
        self.assertIn("2.2门禁设备", labels)
        self.assertIn("2.3标考设备", labels)
        self.assertIn("1.0未分类", labels)
        self.assertNotIn("1.2电脑设备", labels)
        # The existing aggregate equipment amount must include both equipment groups.
        equipment_formula = workbook["教室列表清单"].cell(3, 7).value
        for name in ["班牌屏", "门禁终端", "标考终端"]:
            row = next(row for row in range(3, sheet.max_row + 1) if sheet.cell(row, 2).value == name)
            bounds = [int(value) for value in __import__("re").findall(r"\$H\$(\d+)", equipment_formula)]
            self.assertTrue(bounds and min(bounds) <= row <= max(bounds), equipment_formula)
        target = Solution.objects.create(opportunity=opportunity, name="分类回环方案", created_by=self.user, review_status="draft")
        upload = SimpleUploadedFile("分级回环.xlsx", exported.content,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        imported = import_solution(self.request(f"/solutions/{target.id}/import", upload), target.id)
        self.assertEqual(imported.status_code, 200)
        draft = SolutionWorkingDraft.objects.get(solution=target, user=self.user).payload
        self.assertEqual(len(draft["items"]), len(cases))
        for item in draft["items"]:
            name = item["snapshot_json"]["name"]
            self.assertEqual(item["snapshot_json"]["classroom_category"], expected[name])
            self.assertEqual(item["quantity"], next(i + 1 for i, case in enumerate(cases) if case[0] == name))
        self.assertEqual([g["name"] for g in draft["roomCategoryConfigs"]["分类教室"]],
            ["通用设备", "专用设备", "系统集成", "家具", "环境建设"])
