import io
import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import close_old_connections, connection, connections
from django.test import RequestFactory, TestCase, TransactionTestCase
from openpyxl import Workbook
from openpyxl.drawing.image import Image as WorksheetImage
from PIL import Image

from .models import (
    AppUser, Category, Opportunity, Product, Role, Solution, SolutionTemplate,
    SolutionTemplateWorkingDraft, SolutionWorkingDraft, TempProduct, Permission,
)
from .views_sales import _create_solution_version, import_solution
from .views_templates import import_solution_template, import_solution_template_draft
from .working_drafts import draft_revision
from .api_utils import ApiError


def workbook_bytes(rows, headers=None, image=False):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "产品清单"
    sheet.append(headers or ["产品名称", "型号", "数量", "A1单价", "推荐出厂价", "业务员报价", "参数", "品牌", "单位", "图片"])
    for row in rows:
        sheet.append(row)
    if image:
        content = io.BytesIO()
        Image.new("RGB", (12, 12), "blue").save(content, format="PNG")
        content.seek(0)
        sheet.add_image(WorksheetImage(content), "J2")
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def upload_request(path, content, *, admin=True, user_id="matching-owner", **fields):
    request = RequestFactory().post(path, {
        "file": SimpleUploadedFile("导入.xlsx", content), **fields,
    })
    request.auth_user_id = user_id
    request.auth_user_name = user_id
    request.auth_actor_user_id = ""
    request.auth_actor_name = ""
    request.auth_is_proxy = False
    request.auth_can_use_system_admin = admin
    return request


def project_quote_workbook_bytes(rows, quote_header):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "报价教室"
    sheet.append(["报价教室"])
    sheet.append(["设备名称", "参数", "数量", "单位", "品牌", "预算单价", "预算总价", "图片", "型号", quote_header, "经销商拟中标价", "经销商毛利率"])
    sheet.append(["一、通用设备"])
    sheet.append(["1.1 显示设备"])
    for name, model, quote in rows:
        sheet.append([name, "", 2, "台", "品牌", 10000, 20000, "", model, quote, 4000, 99])
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


class SolutionImportMatchingTests(TestCase):
    def setUp(self):
        crm_refresh = patch("maijie_mall_api.crm_source._start_background_crm_sync", return_value=False)
        crm_refresh.start()
        self.addCleanup(crm_refresh.stop)
        self.owner = AppUser.objects.create(auth_user_id="matching-owner", name="导入人")
        self.category = Category.objects.create(name="设备")
        opportunity = Opportunity.objects.create(name="项目", owner=self.owner, order_type="产品销售")
        self.solution = Solution.objects.create(opportunity=opportunity, name="方案", created_by=self.owner)

    def product(self, name, model, **fields):
        return Product.objects.create(name=name, model=model, sku=f"SKU-{Product.objects.count()}", category=self.category, **fields)

    def import_rows(self, rows=None, *, content=None, revision=None, **fields):
        draft = SolutionWorkingDraft.objects.filter(solution=self.solution, user=self.owner).first()
        request = upload_request(f"/solutions/{self.solution.id}/import", content or workbook_bytes(rows),
            _draft_revision=revision if revision is not None else draft_revision(draft), **fields)
        return import_solution(request, self.solution.id)

    def data(self, response, status=200):
        self.assertEqual(response.status_code, status, response.content)
        return json.loads(response.content)["data"]

    def test_name_priority_full_name_and_model_fallback(self):
        name_hit = self.product("名称优先", "CAT-1", full_name="名称全称", a1_price=10, salesperson_price=12)
        model_hit = self.product("库中别名", "OTHER-2", a1_price=20)
        data = self.data(self.import_rows([
            [" 名称优先 ", "OTHER-2", 1], ["名称全称", None, 1],
            ["Excel别名", " other-2 ", 1],
        ]))
        self.assertEqual([row["product_id"] for row in data["payload"]["items"]], [name_hit.id, name_hit.id, model_hit.id])
        self.assertEqual((data["name_matched_count"], data["model_matched_count"]), (2, 1))
        self.assertEqual(data["temp_created_count"], 0)

    def test_custom_model_does_not_replace_unrelated_excel_device(self):
        environment = self.product("环境升级改造", "定制", a1_price=9000, salesperson_price=12000)
        model_hit = self.product("库中设备", "MODEL-1")
        rows = [
            ["研讨屏移动支架", " 定制　", 2, 300, 400, 350, "移动支架原参数", "原品牌", "套"],
            ["环境升级改造", "定制", 1],
            ["Excel设备别名", "MODEL-1", 1],
        ]
        data = self.data(self.import_rows(rows))
        items = data["payload"]["items"]
        self.assertEqual(len(items), len(rows))
        stand = items[0]
        self.assertIsNone(stand["product_id"])
        self.assertEqual(stand["snapshot_json"]["name"], "研讨屏移动支架")
        self.assertEqual(stand["snapshot_json"]["import_match_status"], "temporary")
        self.assertEqual(stand["quantity"], 2)
        self.assertEqual(stand["actual_factory_unit_price"], 350)
        self.assertEqual(stand["a1_unit_price"], 300)
        temp = TempProduct.objects.get(pk=stand["snapshot_json"]["temp_product_id"])
        self.assertEqual((temp.name, temp.model, temp.brand, temp.unit), ("研讨屏移动支架", "定制", "原品牌", "套"))
        self.assertEqual(temp.specs, "移动支架原参数")
        self.assertEqual([row["product_id"] for row in items[1:]], [environment.id, model_hit.id])
        self.assertEqual((data["name_matched_count"], data["model_matched_count"], data["temp_created_count"]), (1, 1, 1))
        again = self.data(self.import_rows(rows))
        self.assertEqual(again["temp_created_count"], 0)
        self.assertEqual(again["payload"]["items"][0]["snapshot_json"]["temp_product_id"], temp.id)

    def test_custom_model_in_manual_temp_product_does_not_bind_other_names(self):
        existing = TempProduct.objects.create(
            name="人工定制设备", model="定制", created_by=self.owner,
        )
        data = self.data(self.import_rows([
            ["研讨屏移动支架", "定制", 1], ["人工定制设备", "定制", 1],
        ]))
        items = data["payload"]["items"]
        self.assertEqual(items[0]["snapshot_json"]["name"], "研讨屏移动支架")
        self.assertNotEqual(items[0]["snapshot_json"]["temp_product_id"], existing.id)
        self.assertEqual(items[1]["snapshot_json"]["temp_product_id"], existing.id)
        self.assertEqual((data["name_matched_count"], data["model_matched_count"], data["temp_created_count"]), (1, 0, 1))

    def test_excel_quote_wins_for_name_model_and_temporary_matches_and_version_save(self):
        product = self.product("库中设备", "CAT", a1_price=1000, salesperson_price=6700, dealer_price=7000)
        temporary = TempProduct.objects.create(
            name="人工设备", model="TEMP", cost_price=100, guide_price=500, created_by=self.owner,
        )
        for quote_header in ("报价单价", "业务员报价", "实际出厂价"):
            with self.subTest(quote_header=quote_header):
                content = workbook_bytes([
                    ["库中设备", "CAT", 2, 3378.7],
                    ["Excel别名", "CAT", 1, 2486],
                    ["人工设备", "TEMP", 1, 689.3],
                    ["新设备", "NEW", 1, 16950],
                    ["库中设备", "CAT", 1, 0],
                    ["库中设备", "CAT", 1, None],
                ], headers=["产品名称", "型号", "数量", quote_header])
                data = self.data(self.import_rows(content=content))
                items = data["payload"]["items"]
                self.assertEqual([row["actual_factory_unit_price"] for row in items], [3378.7, 2486, 689.3, 16950, 0, 6700])
                self.assertEqual([row["product_id"] for row in items[:2]], [product.id, product.id])
                self.assertEqual(items[2]["snapshot_json"]["temp_product_id"], temporary.id)
                self.assertEqual(items[0]["a1_unit_price"], 1000)
                self.assertEqual(items[0]["dealer_unit_price"], 7000)
                self.assertEqual(items[0]["snapshot_json"]["salesperson_price"], 6700)
                self.assertIn("actual", items[4]["snapshot_json"]["_excel_import"]["provided_fields"])
                self.assertNotIn("actual", items[5]["snapshot_json"]["_excel_import"]["provided_fields"])

        version = _create_solution_version(
            upload_request("/solutions", content), self.solution,
            {"items": items, "change_description": "保留 Excel 报价"}, self.owner,
        )
        self.assertEqual([float(row.actual_factory_unit_price) for row in version.items.order_by("sort_order")], [3378.7, 2486, 689.3, 16950, 0, 6700])
        product.refresh_from_db()
        temporary.refresh_from_db()
        self.assertEqual(product.salesperson_price, 6700)
        self.assertEqual(temporary.guide_price, 500)

        omitted = self.data(self.import_rows(content=workbook_bytes(
            [["库中设备", "CAT", 1]], headers=["产品名称", "型号", "数量"],
        )))
        self.assertEqual(omitted["payload"]["items"][0]["actual_factory_unit_price"], 6700)

    def test_project_quote_aliases_keep_excel_price_and_recalculate_margin(self):
        opportunity = self.solution.opportunity
        opportunity.order_type = "项目销售"
        opportunity.save(update_fields=["order_type"])
        self.product("库中设备", "CAT", a1_price=1000, salesperson_price=6700)
        for quote_header in ("报价单价", "业务员报价", "实际出厂价"):
            with self.subTest(quote_header=quote_header):
                data = self.data(self.import_rows(content=project_quote_workbook_bytes([
                    ["库中设备", "CAT", 3378.7],
                    ["Excel别名", "CAT", 0],
                    ["库中设备", "CAT", None],
                ], quote_header)))
                items = data["payload"]["items"]
                self.assertEqual([row["actual_factory_unit_price"] for row in items], [3378.7, 0, 6700])
                self.assertEqual(items[0]["bid_unit_price"], 4000)
                self.assertAlmostEqual(items[0]["dealer_margin_rate"], 15.5325)
                self.assertEqual(items[1]["dealer_margin_rate"], 100)

    def test_duplicate_names_use_model_but_ambiguous_models_create_temp(self):
        self.product("同名设备", "D-1")
        selected = self.product("同名设备", "D-2")
        self.product("重复型号甲", "DUP")
        self.product("重复型号乙", "DUP")
        self.product("标点型号", "A-01")
        data = self.data(self.import_rows([
            ["同名设备", "D-2", 1], ["同名设备", None, 1],
            ["未知设备", "DUP", 1], ["其它名称", "A01", 1],
        ]))
        items = data["payload"]["items"]
        self.assertEqual(items[0]["product_id"], selected.id)
        self.assertTrue(all(row["product_id"] is None and row["snapshot_json"].get("temp_product_id") for row in items[1:]))
        self.assertEqual(data["ambiguous_temp_count"], 2)
        self.assertEqual(data["temp_created_count"], 3)
        self.assertFalse(any(row["snapshot_json"]["import_unmatched"] for row in items))

    def test_auto_temp_retains_excel_prices_and_reuses_identical_upload(self):
        rows = [["新设备", "NEW", 2, 0, None, 23, "原始参数", "品牌", "套"],
                ["新设备", "NEW", 5, 0, None, 23, "原始参数", "品牌", "套"],
                ["新设备", "NEW", 1, 10, 40, 30, "不同参数", "品牌", "套"]]
        first = self.data(self.import_rows(rows))
        items = first["payload"]["items"]
        ids = [row["snapshot_json"]["temp_product_id"] for row in items]
        self.assertEqual(ids[0], ids[1])
        self.assertNotEqual(ids[0], ids[2])
        self.assertEqual(first["temp_created_count"], 2)
        self.assertEqual(first["temp_reused_count"], 1)
        temporary = TempProduct.objects.get(pk=ids[0])
        self.assertEqual((temporary.created_by_id, temporary.cost_price, temporary.guide_price), (self.owner.id, 0, 23))
        self.assertEqual(temporary.specs, "原始参数")
        self.assertEqual(temporary.unit, "套")
        second = self.data(self.import_rows(rows))
        self.assertEqual(TempProduct.objects.count(), 2)
        self.assertEqual(second["temp_created_count"], 0)
        self.assertEqual(second["temp_reused_count"], 3)
        self.assertEqual([row["snapshot_json"]["temp_product_id"] for row in second["payload"]["items"]], ids)
        self.assertEqual([row["actual_factory_unit_price"] for row in second["payload"]["items"]], [23, 23, 30])
        self.assertIsNone(second["payload"]["items"][0]["dealer_unit_price"])

    def test_user_scope_and_converted_products_are_preserved(self):
        self.owner.roles.add(Role.objects.get(code="salesperson"))
        other = AppUser.objects.create(auth_user_id="other-owner")
        hidden = TempProduct.objects.create(name="不可见设备", model="HIDDEN", created_by=other)
        own = TempProduct.objects.create(name="自己的设备", model="OWN", created_by=self.owner)
        TempProduct.objects.create(name="已转正设备", model="OLD", created_by=self.owner, converted=True)
        data = self.data(self.import_rows([["不可见设备", "HIDDEN", 1], ["自己的设备", "OWN", 1], ["已转正设备", "OLD", 1]], admin=False))
        ids = [row["snapshot_json"]["temp_product_id"] for row in data["payload"]["items"]]
        self.assertNotEqual(ids[0], hidden.id)
        self.assertEqual(ids[1], own.id)
        self.assertEqual(data["temp_created_count"], 2)
        self.assertTrue(all(TempProduct.objects.get(pk=pk).created_by_id == self.owner.id for pk in ids))

    def test_failure_rolls_back_all_products_and_embedded_images(self):
        content = workbook_bytes([["第一行", "OK", 1], ["第二行", "X" * 101, 1]], image=True)
        with tempfile.TemporaryDirectory() as media_root, self.settings(MEDIA_ROOT=media_root):
            response = self.import_rows(content=content)
            self.assertEqual(response.status_code, 422, response.content)
            self.assertFalse(TempProduct.objects.exists())
            self.assertFalse(SolutionWorkingDraft.objects.exists())
            self.assertFalse(any(path.is_file() for path in Path(media_root).rglob("*")))

    def test_stale_draft_rolls_back_new_temp_and_keeps_original(self):
        first = self.data(self.import_rows([["原设备", "OLD", 1]]))
        before = SolutionWorkingDraft.objects.get(solution=self.solution).payload
        response = self.import_rows([["冲突设备", "NEW", 1]], revision="0")
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(TempProduct.objects.count(), 1)
        self.assertEqual(SolutionWorkingDraft.objects.get(solution=self.solution).payload, before)
        self.assertEqual(first["temp_created_count"], 1)

    def test_audit_failure_rolls_back_products_draft_and_images(self):
        content = workbook_bytes([["审计失败设备", "AUDIT", 1]], image=True)
        with tempfile.TemporaryDirectory() as media_root, self.settings(MEDIA_ROOT=media_root), patch(
            "maijie_mall_api.views_sales.audit", side_effect=ApiError("模拟审计失败", 500),
        ):
            response = self.import_rows(content=content)
            self.assertEqual(response.status_code, 500)
            self.assertFalse(TempProduct.objects.exists())
            self.assertFalse(SolutionWorkingDraft.objects.exists())
            self.assertFalse(any(path.is_file() for path in Path(media_root).rglob("*")))

    def test_embedded_image_fingerprint_reuses_temp_and_survives_draft_replacement(self):
        content = workbook_bytes([["图片设备", "IMG", 1]], image=True)
        with tempfile.TemporaryDirectory() as media_root, self.settings(MEDIA_ROOT=media_root, MEDIA_URL="/media/"):
            first = self.data(self.import_rows(content=content))
            temp_id = first["payload"]["items"][0]["snapshot_json"]["temp_product_id"]
            image_url = json.loads(TempProduct.objects.get(pk=temp_id).image_url)[0]
            image_path = Path(media_root) / image_url.removeprefix("/media/")
            self.assertTrue(image_path.exists())
            second = self.data(self.import_rows(content=content))
            self.assertEqual(second["temp_created_count"], 0)
            self.assertEqual(second["payload"]["items"][0]["snapshot_json"]["temp_product_id"], temp_id)
            self.data(self.import_rows([["另一设备", "OTHER", 1]]))
            self.assertTrue(image_path.exists(), "临时产品库仍在使用的图片不能随草稿覆盖删除")

    def test_template_creation_and_overwrite_share_rules_and_conflict_rollback(self):
        product = self.product("库中名称", "MODEL", a1_price=1000, salesperson_price=6700)
        for scope in ("personal", "company"):
            response = import_solution_template(upload_request("/solution-templates/import", workbook_bytes([["别名", "MODEL", 1, None, None, 3378.7], ["临时设备", "TEMP", 1]]),
                name=f"{scope}模板", scope=scope, business_type="product"))
            data = self.data(response, 201)
            self.assertEqual(data["payload"]["items"][0]["product_id"], product.id)
            self.assertEqual(data["payload"]["items"][0]["actual_factory_unit_price"], 3378.7)
            self.assertTrue(data["payload"]["items"][1]["snapshot_json"].get("temp_product_id"))
            template_id = data["id"]
            revision = draft_revision(None, SolutionTemplate.objects.get(pk=template_id))
            path = f"/solution-templates/{template_id}/import"
            first = import_solution_template_draft(upload_request(path, workbook_bytes([["库中名称", "MODEL", 1, None, None, 0], ["覆盖设备", "OVER", 1]]), _draft_revision=revision), template_id)
            saved = self.data(first)
            self.assertEqual(saved["payload"]["items"][0]["actual_factory_unit_price"], 0)
            self.assertEqual(SolutionTemplate.objects.get(pk=template_id).payload["items"][0]["actual_factory_unit_price"], 3378.7)
            count = TempProduct.objects.count()
            conflict = import_solution_template_draft(upload_request(path, workbook_bytes([["失败设备", "FAIL", 1]]), _draft_revision=revision), template_id)
            self.assertEqual(conflict.status_code, 409, conflict.content)
            self.assertEqual(TempProduct.objects.count(), count)
            self.assertEqual(SolutionTemplateWorkingDraft.objects.get(template_id=template_id).payload, saved["payload"])

    def test_invalid_template_category_rolls_back_generated_temp(self):
        response = import_solution_template(upload_request("/solution-templates/import", workbook_bytes([["未创建设备", "FAIL", 1]]),
            name="失败模板", scope="personal", business_type="product", category_id="999999"))
        self.assertEqual(response.status_code, 404, response.content)
        self.assertFalse(TempProduct.objects.exists())
        self.assertFalse(SolutionTemplate.objects.exists())

    def test_auto_creation_requires_existing_temp_edit_permission(self):
        role = Role.objects.create(code="import-only", name="仅方案编辑")
        role.permissions.add(Permission.objects.get(code="solution.edit"))
        self.owner.roles.add(role)
        response = self.import_rows([["无权限创建设备", "BLOCKED", 1]], admin=False)
        self.assertEqual(response.status_code, 403, response.content)
        self.assertFalse(TempProduct.objects.exists())
        self.assertFalse(SolutionWorkingDraft.objects.exists())

    def test_human_edits_invalidate_exact_import_fingerprint(self):
        from .views_workflow import temp_products

        first = self.data(self.import_rows([["原始设备", "ORIGINAL", 1]]))
        temp_id = first["payload"]["items"][0]["snapshot_json"]["temp_product_id"]
        request = RequestFactory().put(f"/temp-products/{temp_id}", json.dumps({"name": "人工修改"}), content_type="application/json")
        request.auth_user_id = self.owner.auth_user_id
        request.auth_can_use_system_admin = True
        response = temp_products(request, temp_id)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(TempProduct.objects.get(pk=temp_id).import_fingerprint, "")

    def test_project_classrooms_share_temp_without_changing_each_quote(self):
        workbook = Workbook()
        workbook.remove(workbook.active)
        for name, quantity, price in (("教室一", 2, 100), ("教室二", 3, 200)):
            sheet = workbook.create_sheet(name)
            sheet.append([name])
            sheet.append(["设备名称", "参数", "数量", "单位", "品牌", "预算单价", "预算总价", "图片", "型号"])
            sheet.append(["一、设备"])
            sheet.append(["1.1显示设备"])
            sheet.append(["跨教室设备", "共同参数", quantity, "台", "", price, quantity * price, "", "ROOM"])
        output = io.BytesIO()
        workbook.save(output)
        response = import_solution_template(upload_request("/solution-templates/import", output.getvalue(),
            name="多教室模板", scope="personal", business_type="project"))
        data = self.data(response, 201)
        items = data["payload"]["items"]
        self.assertEqual([item["quantity"] for item in items], [2, 3])
        self.assertEqual([item["snapshot_json"]["pricing_overrides"]["proposed_budget_unit_price"] for item in items], [100, 200])
        self.assertEqual(items[0]["snapshot_json"]["temp_product_id"], items[1]["snapshot_json"]["temp_product_id"])


@skipUnless(connection.vendor == "postgresql", "需要隔离 PostgreSQL 验证行锁")
class ConcurrentImportTests(TransactionTestCase):
    def test_same_user_concurrent_templates_reuse_one_generated_product(self):
        AppUser.objects.create(auth_user_id="matching-owner", name="导入人")
        content = workbook_bytes([["并发设备", "CONCURRENT", 1]])

        def create_template(index):
            close_old_connections()
            try:
                response = import_solution_template(upload_request("/solution-templates/import", content,
                    name=f"并发模板{index}", scope="personal", business_type="product"))
                return response.status_code, json.loads(response.content)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(create_template, (1, 2)))
        self.assertTrue(all(status == 201 for status, _ in results), results)
        ids = [result["data"]["payload"]["items"][0]["snapshot_json"]["temp_product_id"] for _, result in results]
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(TempProduct.objects.count(), 1)
