from ._test_draft_client import with_current_draft_revision
import io
import json
import tempfile
from decimal import Decimal
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase
from django.utils import timezone
from openpyxl.drawing.image import Image as WorksheetImage
from openpyxl import Workbook
from PIL import Image as PillowImage

from .api_utils import current_user
from .solution_admin_prices import without_admin_prices
from .models import Category, Opportunity, Product, Role, RoleAssignmentConfig, RoleAssignmentRule, Solution, SolutionItem, SolutionTemplate, SolutionTemplateWorkingDraft, SolutionWorkingDraft
from .views_templates import _source_solution_rows, import_solution_template, import_solution_template_draft, solution_template_sources, solution_template_working_draft, solution_templates


class SolutionTemplateTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def request(self, method, path, payload=None, *, user_id="template-user", admin=False):
        payload = with_current_draft_revision(payload, path, user_id)
        request_method = getattr(self.factory, method.lower())
        if method.lower() == "get":
            request = request_method(path, data=payload or {})
        else:
            request = request_method(path, data=json.dumps(payload or {}), content_type="application/json")
        request.auth_user_id = user_id
        request.auth_user_name = f"用户{user_id}"
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = admin
        return request

    @staticmethod
    def response_json(response):
        return json.loads(response.content.decode("utf-8"))

    @staticmethod
    def append_project_category_rows(sheet):
        sheet.append(["一、设备"])
        sheet.append(["1.1显示设备"])

    def create_blank_template(self, *, scope="personal", user_id="template-user", admin=False, business_type="product"):
        request = self.request("post", "/solution-templates", {
            "name": "标准模板",
            "scope": scope,
            "business_type": business_type,
        }, user_id=user_id, admin=admin)
        response = solution_templates(request)
        self.assertEqual(response.status_code, 201)
        return self.response_json(response)["data"]

    def upload_template(self, workbook, *, business_type="product", scope="personal", user_id="template-user", admin=False):
        output = io.BytesIO()
        workbook.save(output)
        request = self.factory.post("/solution-templates/import", {
            "name": "从 Excel 创建的模板",
            "business_type": business_type,
            "scope": scope,
            "file": SimpleUploadedFile("方案导入.xlsx", output.getvalue()),
        })
        request.auth_user_id = user_id
        request.auth_user_name = f"用户{user_id}"
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = admin
        return import_solution_template(request)

    def import_into_template(self, workbook, template_id, *, user_id="template-user", admin=False, filename="导入.xlsx"):
        output = io.BytesIO()
        workbook.save(output)
        request = self.factory.post(f"/solution-templates/{template_id}/import", {
            "file": SimpleUploadedFile(filename, output.getvalue()),
            **with_current_draft_revision({}, f"/solution-templates/{template_id}", user_id),
        })
        request.auth_user_id = user_id
        request.auth_user_name = f"用户{user_id}"
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = admin
        return import_solution_template_draft(request, template_id)

    def test_product_excel_creates_editable_template_with_matched_and_temp_rows(self):
        category = Category.objects.create(name="自制设备")
        product = Product.objects.create(
            name="匹配讲台", model="T-001", sku="T-001", category=category,
            a1_price=100, dealer_price=150, status="active",
        )
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "产品清单"
        sheet.append(["产品名称", "型号", "数量", "A1单价", "推荐出厂价", "业务员报价"])
        sheet.append(["匹配讲台", "T-001", 2, 10, 20, 30])
        sheet.append(["待建产品", "X-001", 3, 70, 90, 110])

        response = self.upload_template(workbook)
        self.assertEqual(response.status_code, 201)
        data = self.response_json(response)["data"]
        self.assertEqual(data["business_type"], "product")
        self.assertEqual(data["item_count"], 2)
        self.assertEqual(data["import_source"], "方案导入.xlsx")
        self.assertEqual(data["payload"]["items"][0]["product_id"], product.id)
        self.assertEqual(data["payload"]["items"][0]["a1_unit_price"], 100)
        self.assertEqual(data["payload"]["items"][0]["dealer_unit_price"], 150)
        self.assertFalse(data["payload"]["items"][1]["snapshot_json"]["import_unmatched"])
        self.assertTrue(data["payload"]["items"][1]["snapshot_json"]["temp_product_id"])
        self.assertEqual(data["payload"]["items"][1]["bid_unit_price"], None)
        self.assertEqual(SolutionTemplate.objects.get(pk=data["id"]).owner.auth_user_id, "template-user")
        self.assertFalse(Solution.objects.exists())

    def test_project_excel_keeps_classroom_categories_and_counts_when_instantiated(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "一号教室"
        sheet.append(["一号教室"])
        sheet.append(["设备名称", "参数", "数量", "单位", "品牌", "预算单价", "预算总价", "图片", "型号"])
        sheet.append(["一、设备"])
        sheet.append(["1.1显示设备"])
        sheet.append(["待建投影仪", "激光光源", 2, "台", "", 150, 300, "", "PJ-001"])
        summary = workbook.create_sheet("教室列表清单")
        summary.append(["教室名称", "教室数量", "教室号"])
        summary.append(["一号教室", 2, "101,102"])

        response = self.upload_template(workbook, business_type="project", scope="company", admin=True)
        self.assertEqual(response.status_code, 201)
        data = self.response_json(response)["data"]
        self.assertEqual(data["scope"], "company")
        self.assertEqual(data["payload"]["roomCounts"], {"一号教室": 2})
        self.assertEqual(data["payload"]["roomNumbers"], {"一号教室": ["101", "102"]})
        self.assertTrue(data["payload"]["roomCategoryConfigs"]["一号教室"])
        self.assertEqual(data["payload"]["items"][0]["snapshot_json"]["classroom_category"]["group_name"], "通用设备")

        owner = current_user(self.request("get", "/solution-templates", admin=True))
        opportunity = Opportunity.objects.create(
            name="项目销售", customer_name="客户", owner=owner, order_type="项目销售",
        )
        instantiated = solution_templates(self.request("post", f"/solution-templates/{data['id']}/instantiate", {
            "opportunity_id": opportunity.id,
        }, admin=True), template_id=data["id"], action="instantiate")
        self.assertEqual(instantiated.status_code, 201)
        classroom = Solution.objects.get(pk=self.response_json(instantiated)["data"]["id"]).classroom_configs["一号教室"]
        self.assertEqual(classroom["count"], 2)
        self.assertEqual(classroom["numbers"], ["101", "102"])
        self.assertEqual(classroom["categories"], data["payload"]["roomCategoryConfigs"]["一号教室"])

    def test_project_excel_embedded_image_remains_available_in_template(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "标准教室"
        sheet.append(["标准教室"])
        sheet.append(["设备名称", "参数", "数量", "单位", "品牌", "预算单价", "预算总价", "图片", "型号"])
        self.append_project_category_rows(sheet)
        sheet.append(["待建投影仪", "激光光源", 1, "台", "", 150, 150, "", "PJ-001"])
        with tempfile.TemporaryDirectory() as media_root, self.settings(
            MEDIA_ROOT=media_root, MEDIA_URL="/maijie-mall-media/",
        ):
            image_path = Path(media_root) / "project.png"
            PillowImage.new("RGB", (16, 12), color="blue").save(image_path)
            sheet.add_image(WorksheetImage(image_path), f"H{sheet.max_row}")
            response = self.upload_template(workbook, business_type="project")
            self.assertEqual(response.status_code, 201)
            data = self.response_json(response)["data"]
            image_url = data["payload"]["items"][0]["snapshot_json"]["image_url"]
            self.assertTrue((Path(media_root) / image_url.removeprefix("/maijie-mall-media/")).is_file())
            self.assertEqual(SolutionTemplate.objects.get(pk=data["id"]).payload["items"][0]["snapshot_json"]["image_url"], image_url)

    def test_excel_import_into_template_replaces_only_owners_working_draft_until_saved(self):
        template = self.create_blank_template(user_id="editor")
        draft_payload = {**template["payload"], "name": "草稿中的模板名称", "remark": "草稿备注"}
        saved_draft = solution_template_working_draft(self.request(
            "put", f"/solution-templates/{template['id']}/working-draft", draft_payload, user_id="editor",
        ), template_id=template["id"])
        self.assertEqual(saved_draft.status_code, 200)
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "产品清单"
        sheet.append(["产品名称", "型号", "数量"])
        sheet.append(["导入设备", "P-001", 2])

        imported = self.import_into_template(workbook, template["id"], user_id="editor")
        self.assertEqual(imported.status_code, 200)
        payload = self.response_json(imported)["data"]["payload"]
        self.assertEqual(payload["name"], "草稿中的模板名称")
        self.assertEqual(payload["remark"], "草稿备注")
        self.assertEqual(payload["importSource"], "导入.xlsx")
        self.assertEqual(payload["items"][0]["quantity"], 2)
        stored_template = SolutionTemplate.objects.get(pk=template["id"])
        self.assertEqual(stored_template.payload["items"], [])
        self.assertEqual(without_admin_prices(SolutionTemplateWorkingDraft.objects.get(
            template_id=template["id"], user=stored_template.owner,
        ).payload["items"]), payload["items"])

        invalid = self.factory.post(f"/solution-templates/{template['id']}/import", {
            "file": SimpleUploadedFile("损坏.xlsx", b"invalid workbook"),
        })
        invalid.auth_user_id = "editor"
        invalid.auth_user_name = "用户editor"
        invalid.auth_can_use_system_admin = False
        self.assertEqual(import_solution_template_draft(invalid, template["id"]).status_code, 422)
        self.assertEqual(without_admin_prices(SolutionTemplateWorkingDraft.objects.get(
            template_id=template["id"], user=stored_template.owner,
        ).payload), payload)

        saved = solution_templates(self.request("put", f"/solution-templates/{template['id']}", {
            "name": payload["name"], "payload": payload,
        }, user_id="editor"), template_id=template["id"])
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(SolutionTemplate.objects.get(pk=template["id"]).payload["importSource"], "导入.xlsx")

    def test_company_template_excel_import_checks_editor_and_preserves_project_classrooms(self):
        project_role = Role.objects.get(code="project_manager")
        owner = current_user(self.request("get", "/solution-templates", user_id="project-owner"))
        owner.roles.add(project_role)
        peer = current_user(self.request("get", "/solution-templates", user_id="project-peer"))
        peer.roles.add(project_role)
        template = self.create_blank_template(scope="company", user_id="project-owner", business_type="project")
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "一号教室"
        sheet.append(["一号教室"])
        sheet.append(["设备名称", "参数", "数量", "单位", "品牌", "预算单价", "预算总价", "图片", "型号"])
        self.append_project_category_rows(sheet)
        sheet.append(["待建投影仪", "激光光源", 2, "台", "", 150, 300, "", "PJ-001"])
        summary = workbook.create_sheet("教室列表清单")
        summary.append(["教室名称", "教室数量", "教室号"])
        summary.append(["一号教室", 2, "101,102"])

        denied = self.import_into_template(workbook, template["id"], user_id="regular")
        self.assertEqual(denied.status_code, 403)
        self.assertFalse(SolutionTemplateWorkingDraft.objects.filter(template_id=template["id"]).exists())
        imported = self.import_into_template(workbook, template["id"], user_id="project-owner")
        self.assertEqual(imported.status_code, 200)
        payload = self.response_json(imported)["data"]["payload"]
        self.assertEqual(payload["roomCounts"], {"一号教室": 2})
        self.assertEqual(payload["roomNumbers"], {"一号教室": ["101", "102"]})
        self.assertTrue(payload["roomCategoryConfigs"]["一号教室"])
        self.assertEqual(SolutionTemplate.objects.get(pk=template["id"]).payload["items"], [])

        peer_imported = self.import_into_template(workbook, template["id"], user_id="project-peer")
        self.assertEqual(peer_imported.status_code, 200)
        self.assertEqual(self.response_json(peer_imported)["data"]["payload"]["roomCounts"], {"一号教室": 2})
        admin = self.import_into_template(workbook, template["id"], user_id="system-admin", admin=True)
        self.assertEqual(admin.status_code, 200)
        self.assertEqual(SolutionTemplateWorkingDraft.objects.filter(template_id=template["id"]).count(), 3)

    def test_template_draft_import_keeps_image_referenced_by_generated_temp(self):
        template = self.create_blank_template(business_type="project")
        with tempfile.TemporaryDirectory() as media_root, self.settings(
            MEDIA_ROOT=media_root, MEDIA_URL="/maijie-mall-media/",
        ):
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "标准教室"
            sheet.append(["标准教室"])
            sheet.append(["设备名称", "参数", "数量", "单位", "品牌", "预算单价", "预算总价", "图片", "型号"])
            self.append_project_category_rows(sheet)
            sheet.append(["待建投影仪", "激光光源", 1, "台", "", 150, 150, "", "PJ-001"])
            image_path = Path(media_root) / "project.png"
            PillowImage.new("RGB", (16, 12), color="blue").save(image_path)
            sheet.add_image(WorksheetImage(image_path), f"H{sheet.max_row}")
            imported = self.import_into_template(workbook, template["id"])
            self.assertEqual(imported.status_code, 200)
            image_url = self.response_json(imported)["data"]["payload"]["items"][0]["snapshot_json"]["image_url"]
            stored_image = Path(media_root) / image_url.removeprefix("/maijie-mall-media/")
            self.assertTrue(stored_image.is_file())

            replacement = Workbook()
            replacement_sheet = replacement.active
            replacement_sheet.title = "标准教室"
            replacement_sheet.append(["标准教室"])
            replacement_sheet.append(["设备名称", "参数", "数量", "单位", "品牌", "预算单价", "预算总价", "图片", "型号"])
            self.append_project_category_rows(replacement_sheet)
            replacement_sheet.append(["更换的设备", "", 1, "台", "", 100, 100, "", "PJ-002"])
            replaced = self.import_into_template(replacement, template["id"])
            self.assertEqual(replaced.status_code, 200)
            self.assertTrue(stored_image.exists())
            self.assertEqual(SolutionTemplate.objects.get(pk=template["id"]).payload["items"], [])

    def test_template_import_preserves_image_referenced_by_solution_draft_with_same_id(self):
        template = self.create_blank_template(business_type="project")
        with tempfile.TemporaryDirectory() as media_root, self.settings(
            MEDIA_ROOT=media_root, MEDIA_URL="/maijie-mall-media/",
        ):
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "标准教室"
            sheet.append(["标准教室"])
            sheet.append(["设备名称", "参数", "数量", "单位", "品牌", "预算单价", "预算总价", "图片", "型号"])
            self.append_project_category_rows(sheet)
            sheet.append(["待建投影仪", "激光光源", 1, "台", "", 150, 150, "", "PJ-001"])
            image_path = Path(media_root) / "project.png"
            PillowImage.new("RGB", (16, 12), color="blue").save(image_path)
            sheet.add_image(WorksheetImage(image_path), f"H{sheet.max_row}")
            imported = self.import_into_template(workbook, template["id"])
            self.assertEqual(imported.status_code, 200)
            image_url = self.response_json(imported)["data"]["payload"]["items"][0]["snapshot_json"]["image_url"]
            stored_image = Path(media_root) / image_url.removeprefix("/maijie-mall-media/")

            owner = SolutionTemplate.objects.get(pk=template["id"]).owner
            opportunity = Opportunity.objects.create(name="项目", customer_name="客户", owner=owner)
            solution = Solution.objects.create(opportunity=opportunity, name="方案")
            template_draft = SolutionTemplateWorkingDraft.objects.get(template_id=template["id"], user=owner)
            # PostgreSQL sequences do not roll back with TestCase transactions.
            solution_draft = SolutionWorkingDraft.objects.create(
                id=template_draft.id, solution=solution, user=owner, payload={"items": [{"snapshot_json": {"image_url": image_url}}]},
            )
            self.assertEqual(solution_draft.id, template_draft.id)

            replacement = Workbook()
            replacement_sheet = replacement.active
            replacement_sheet.title = "标准教室"
            replacement_sheet.append(["标准教室"])
            replacement_sheet.append(["设备名称", "参数", "数量", "单位", "品牌", "预算单价", "预算总价", "图片", "型号"])
            self.append_project_category_rows(replacement_sheet)
            replacement_sheet.append(["更换的设备", "", 1, "台", "", 100, 100, "", "PJ-002"])
            self.assertEqual(self.import_into_template(replacement, template["id"]).status_code, 200)
            self.assertTrue(stored_image.is_file())

    def test_excel_import_denies_company_template_for_non_admin_and_rejects_invalid_file(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "产品清单"
        sheet.append(["产品名称", "型号", "数量"])
        sheet.append(["产品", "A", 1])
        denied = self.upload_template(workbook, scope="company", admin=False)
        self.assertEqual(denied.status_code, 403)
        self.assertFalse(SolutionTemplate.objects.exists())

        invalid = self.factory.post("/solution-templates/import", {
            "name": "坏文件", "business_type": "product", "scope": "personal",
            "file": SimpleUploadedFile("错误.xlsx", b"not an excel file"),
        })
        invalid.auth_user_id = "template-user"
        invalid.auth_user_name = "测试用户"
        invalid.auth_can_use_system_admin = True
        response = import_solution_template(invalid)
        self.assertEqual(response.status_code, 422)
        self.assertFalse(SolutionTemplate.objects.exists())

    def test_personal_templates_are_visible_only_to_their_owner_even_for_other_admins(self):
        template = self.create_blank_template(user_id="owner")

        owner_response = solution_templates(self.request(
            "get", "/solution-templates", {"scope": "personal"}, user_id="owner",
        ))
        other_response = solution_templates(self.request(
            "get", "/solution-templates", {"scope": "personal"}, user_id="other", admin=True,
        ))
        hidden_detail = solution_templates(self.request(
            "get", f"/solution-templates/{template['id']}", user_id="other", admin=True,
        ), template_id=template["id"])

        self.assertEqual(len(self.response_json(owner_response)["data"]), 1)
        self.assertEqual(self.response_json(other_response)["data"], [])
        self.assertEqual(hidden_detail.status_code, 404)

    def test_non_template_manager_cannot_create_or_change_company_template(self):
        denied = solution_templates(self.request("post", "/solution-templates", {
            "name": "公司模板",
            "scope": "company",
            "business_type": "project",
        }, user_id="regular"))
        self.assertEqual(denied.status_code, 403)

        product_manager = current_user(self.request("get", "/solution-templates", user_id="product-manager"))
        product_manager.roles.add(Role.objects.get(code="product_manager"))
        denied_product_manager = solution_templates(self.request("post", "/solution-templates", {
            "name": "公司模板", "scope": "company", "business_type": "product",
        }, user_id="product-manager"))
        self.assertEqual(denied_product_manager.status_code, 403)

        template = self.create_blank_template(
            scope="company", user_id="system-admin", admin=True, business_type="project",
        )
        for user_id in ("regular", "product-manager"):
            with self.subTest(user_id=user_id):
                visible = solution_templates(self.request(
                    "get", "/solution-templates", {"scope": "company"}, user_id=user_id,
                ))
                data = self.response_json(visible)["data"]
                self.assertEqual(len(data), 1)
                self.assertFalse(data[0]["can_edit"])
                denied_update = solution_templates(self.request("put", f"/solution-templates/{template['id']}", {
                    "name": "无权修改", "payload": template["payload"],
                }, user_id=user_id), template_id=template["id"])
                denied_preview = solution_templates(self.request("put", f"/solution-templates/{template['id']}/preview", {
                    "usage_scenarios": "无权修改简介",
                }, user_id=user_id), template_id=template["id"], action="preview")
                denied_draft = solution_template_working_draft(self.request(
                    "put", f"/solution-templates/{template['id']}/working-draft",
                    template["payload"], user_id=user_id,
                ), template_id=template["id"])
                denied_delete = solution_templates(self.request(
                    "delete", f"/solution-templates/{template['id']}", user_id=user_id,
                ), template_id=template["id"])
                self.assertEqual([
                    denied_update.status_code, denied_preview.status_code,
                    denied_draft.status_code, denied_delete.status_code,
                ], [403, 403, 403, 403])
        self.assertFalse(SolutionTemplateWorkingDraft.objects.filter(template_id=template["id"]).exists())
        self.assertEqual(SolutionTemplate.objects.get(pk=template["id"]).name, "标准模板")

    def test_project_managers_can_create_and_maintain_shared_company_templates(self):
        project_role = Role.objects.get(code="project_manager")
        manager = current_user(self.request("get", "/solution-templates", user_id="manager"))
        manager.roles.add(project_role)
        peer = current_user(self.request("get", "/solution-templates", user_id="peer-manager"))
        peer.roles.add(project_role)

        template = self.create_blank_template(scope="company", user_id="manager", business_type="project")
        self.assertTrue(template["can_edit"])
        visible_to_peer = solution_templates(self.request(
            "get", f"/solution-templates/{template['id']}", user_id="peer-manager",
        ), template_id=template["id"])
        self.assertTrue(self.response_json(visible_to_peer)["data"]["can_edit"])

        saved_draft = solution_template_working_draft(self.request(
            "put", f"/solution-templates/{template['id']}/working-draft",
            template["payload"], user_id="manager",
        ), template_id=template["id"])
        self.assertEqual(saved_draft.status_code, 200)
        updated = solution_templates(self.request("put", f"/solution-templates/{template['id']}", {
            "name": "更新后的公司模板", "payload": template["payload"],
        }, user_id="manager"), template_id=template["id"])
        self.assertEqual(updated.status_code, 200)

        peer_draft = solution_template_working_draft(self.request(
            "put", f"/solution-templates/{template['id']}/working-draft",
            template["payload"], user_id="peer-manager",
        ), template_id=template["id"])
        peer_update = solution_templates(self.request("put", f"/solution-templates/{template['id']}", {
            "name": "另一位管理员更新的模板", "payload": template["payload"],
        }, user_id="peer-manager"), template_id=template["id"])
        self.assertEqual([peer_draft.status_code, peer_update.status_code], [200, 200])
        self.assertEqual(SolutionTemplate.objects.get(pk=template["id"]).name, "另一位管理员更新的模板")

        admin_view = solution_templates(self.request(
            "get", f"/solution-templates/{template['id']}", user_id="system-admin", admin=True,
        ), template_id=template["id"])
        self.assertTrue(self.response_json(admin_view)["data"]["can_edit"])

        deleted = solution_templates(self.request(
            "delete", f"/solution-templates/{template['id']}", user_id="peer-manager",
        ), template_id=template["id"])
        self.assertEqual(deleted.status_code, 200)
        self.assertTrue(SolutionTemplate.objects.get(pk=template["id"]).is_deleted)

    def test_mall_admin_role_without_platform_admin_can_maintain_company_templates(self):
        mall_admin = current_user(self.request("get", "/solution-templates", user_id="mall-admin"))
        mall_admin.roles.add(Role.objects.get(code="admin"))
        self.assertFalse(mall_admin.can_use_system_admin)
        own_template = self.create_blank_template(scope="company", user_id="mall-admin")
        self.assertTrue(own_template["can_edit"])
        shared = self.create_blank_template(scope="company", user_id="system-admin", admin=True)
        detail = solution_templates(self.request(
            "get", f"/solution-templates/{shared['id']}", user_id="mall-admin",
        ), template_id=shared["id"])
        self.assertTrue(self.response_json(detail)["data"]["can_edit"])
        draft = solution_template_working_draft(self.request(
            "put", f"/solution-templates/{shared['id']}/working-draft", shared["payload"], user_id="mall-admin",
        ), template_id=shared["id"])
        updated = solution_templates(self.request("put", f"/solution-templates/{shared['id']}", {
            "name": "商城管理员更新的模板", "payload": shared["payload"],
        }, user_id="mall-admin"), template_id=shared["id"])
        preview = solution_templates(self.request("put", f"/solution-templates/{shared['id']}/preview", {
            "usage_scenarios": "商城管理员编辑的简介",
        }, user_id="mall-admin"), template_id=shared["id"], action="preview")
        self.assertEqual([draft.status_code, updated.status_code, preview.status_code], [200, 200, 200])
        workbook = Workbook()
        workbook.active.title = "产品清单"
        workbook.active.append(["产品名称", "型号", "数量"])
        workbook.active.append(["设备", "P-001", 1])
        self.assertEqual(self.upload_template(workbook, scope="company", user_id="mall-admin").status_code, 201)
        self.assertEqual(self.import_into_template(workbook, shared["id"], user_id="mall-admin").status_code, 200)
        deleted = solution_templates(self.request(
            "delete", f"/solution-templates/{shared['id']}", user_id="mall-admin",
        ), template_id=shared["id"])
        self.assertEqual(deleted.status_code, 200)

    def test_project_manager_can_import_company_template_from_excel(self):
        manager = current_user(self.request("get", "/solution-templates", user_id="excel-manager"))
        manager.roles.add(Role.objects.get(code="project_manager"))
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "产品清单"
        sheet.append(["产品名称", "型号", "数量"])
        sheet.append(["待建产品", "P-001", 1])

        response = self.upload_template(workbook, scope="company", user_id="excel-manager")
        self.assertEqual(response.status_code, 201)
        self.assertTrue(self.response_json(response)["data"]["can_edit"])
        self.assertEqual(SolutionTemplate.objects.get(pk=self.response_json(response)["data"]["id"]).created_by_id, manager.id)

    def test_project_manager_organization_role_applies_to_proxy_but_exclusion_revokes_it(self):
        manager = current_user(self.request("get", "/solution-templates", user_id="assigned-manager"))
        manager.department_ids = ["dept-1"]
        manager.department_ancestor_ids = ["dept-1"]
        manager.org_synced_at = timezone.now()
        manager.save(update_fields=["department_ids", "department_ancestor_ids", "org_synced_at"])
        config, _ = RoleAssignmentConfig.objects.get_or_create(key="default")
        config.configured = True
        config.save(update_fields=["configured"])
        project_role = Role.objects.get(code="project_manager")
        RoleAssignmentRule.objects.create(
            role=project_role, scope_type=RoleAssignmentRule.SCOPE_DEPARTMENT_WITH_SUB,
            target_id="dept-1", target_name="项目部",
        )
        proxy_request = self.request("post", "/solution-templates", {
            "name": "代理目标的公司模板", "scope": "company", "business_type": "project",
        }, user_id="assigned-manager")
        proxy_request.auth_is_proxy = True
        proxy_request.auth_actor_user_id = "operator"
        created = solution_templates(proxy_request)
        self.assertEqual(created.status_code, 201)

        RoleAssignmentRule.objects.create(
            role=project_role, scope_type=RoleAssignmentRule.SCOPE_EXCLUDED_EMPLOYEE,
            target_id="assigned-manager", target_name="被排除的员工",
        )
        denied = solution_templates(self.request("post", "/solution-templates", {
            "name": "不可创建", "scope": "company", "business_type": "project",
        }, user_id="assigned-manager"))
        self.assertEqual(denied.status_code, 403)

        proxy_target = current_user(self.request("get", "/solution-templates", user_id="ordinary-target"))
        proxy_target.org_synced_at = timezone.now()
        proxy_target.save(update_fields=["org_synced_at"])
        admin_proxy_request = self.request("post", "/solution-templates", {
            "name": "代理不能继承系统管理员身份", "scope": "company", "business_type": "project",
        }, user_id="ordinary-target")
        admin_proxy_request.auth_is_proxy = True
        admin_proxy_request.auth_actor_user_id = "system-admin"
        self.assertEqual(solution_templates(admin_proxy_request).status_code, 403)

    def test_template_created_from_solution_keeps_complete_editable_snapshot(self):
        admin_request = self.request("get", "/solution-templates", user_id="source-admin", admin=True)
        owner = current_user(admin_request)
        opportunity = Opportunity.objects.create(
            name="智慧教室项目",
            customer_name="测试学校",
            owner=owner,
            order_type="集成业务",
        )
        category = Category.objects.create(name="自制设备")
        product = Product.objects.create(name="智慧讲台", sku="P-001", category=category)
        source = Solution.objects.create(
            opportunity=opportunity,
            name="智慧教室方案",
            created_by=owner,
            review_status="approved",
            is_current=True,
            version_no=1,
            classroom_configs={"标准教室": {"count": 3, "numbers": ["101", "102", "103"]}},
            quote_targets={"salesperson": {"margin": 18}, "budget": {"amount": 120000}},
        )
        SolutionItem.objects.create(
            solution=source,
            product=product,
            snapshot_json={"name": "智慧讲台", "model": "P-001"},
            quantity=2,
            a1_unit_price=Decimal("1000"),
            dealer_unit_price=Decimal("1500"),
            actual_factory_unit_price=Decimal("1400"),
            bid_unit_price=Decimal("1800"),
            classroom_type="标准教室",
        )

        response = solution_templates(self.request("post", "/solution-templates", {
            "name": "智慧教室标准模板",
            "scope": "personal",
            "source_solution_id": source.id,
        }, user_id="source-admin", admin=True))
        data = self.response_json(response)["data"]

        self.assertEqual(response.status_code, 201)
        self.assertEqual(data["business_type"], "project")
        self.assertEqual(data["payload"]["roomCounts"], {"标准教室": 3})
        self.assertEqual(data["payload"]["roomNumbers"], {"标准教室": ["101", "102", "103"]})
        self.assertEqual(data["payload"]["items"][0]["snapshot_json"]["model"], "P-001")
        self.assertEqual(data["payload"]["quoteTargets"]["budget"]["amount"], 120000.0)

    def test_copy_template_preserves_saved_content_and_is_independent_of_drafts_and_edits(self):
        for business_type in ("product", "project"):
            with self.subTest(business_type=business_type):
                source_data = self.create_blank_template(business_type=business_type)
                room = "标准教室" if business_type == "project" else "未分组"
                payload = {
                    **source_data["payload"],
                    "remark": "正式内容",
                    "items": [{
                        "product_id": None,
                        "quantity": 2.5,
                        "a1_unit_price": 100,
                        "actual_factory_unit_price": 180,
                        "bid_unit_price": 200,
                        "classroom_type": room,
                        "snapshot_json": {
                            "name": "主设备", "model": "P-001", "brand": "迈杰",
                            "image_url": "/maijie-mall-media/saved.png",
                            "matched_parameters": "1.颜色：黑色",
                            "purchase_config": {"accessories": [{"product_id": 99, "quantity": 2}]},
                        },
                    }],
                    "roomCounts": {room: 2},
                    "roomNumbers": {room: ["101", "102"]},
                    "roomDiscounts": {room: 0.9},
                    "extraClassrooms": [{"name": "备用教室"}] if business_type == "project" else [],
                    "roomCategoryConfigs": {room: {"enabledKeys": ["equipment"]}},
                    "roomDeletedFixedItems": {room: ["installation"]},
                    "roomDesignDocuments": {room: {"effect": [{"url": "/maijie-mall-media/design.png"}]}},
                    "quoteUnits": ["迈杰"],
                    "quoteTargets": {"budget": {"amount": 1000}},
                    "auxiliaryFees": {"mode": "manual", "items": [{"name": "运费", "amount": 25}]},
                }
                source = SolutionTemplate.objects.get(pk=source_data["id"])
                saved = solution_templates(self.request("put", f"/solution-templates/{source.id}", {
                    "name": source.name, "payload": payload,
                }), template_id=source.id)
                self.assertEqual(saved.status_code, 200)
                source.refresh_from_db()
                source.usage_scenarios = "标准教学"
                source.main_equipment = "主设备"
                source.save(update_fields=["usage_scenarios", "main_equipment"])
                source_payload = json.loads(json.dumps(source.payload))
                SolutionTemplateWorkingDraft.objects.create(
                    template=source, user=source.owner,
                    payload={**source.payload, "remark": "未保存内容", "items": []},
                )

                response = solution_templates(self.request("post", "/solution-templates", {
                    "source_template_id": source.id, "name": "复制模板",
                    "business_type": "project" if business_type == "product" else "product",
                }))
                self.assertEqual(response.status_code, 201)
                copied_data = self.response_json(response)["data"]
                copied = SolutionTemplate.objects.get(pk=copied_data["id"])
                self.assertEqual(copied.business_type, business_type)
                self.assertEqual(copied.payload, {**source_payload, "name": "复制模板"})
                self.assertEqual(copied.usage_scenarios, "标准教学")
                self.assertEqual(copied.main_equipment, "主设备")
                self.assertIsNone(copied.source_solution_id)
                self.assertNotEqual(copied.pk, source.pk)

                copied_data["payload"]["items"][0]["quantity"] = 7
                edited = solution_templates(self.request("put", f"/solution-templates/{copied.pk}", {
                    "name": copied.name, "payload": copied_data["payload"],
                }), template_id=copied.pk)
                self.assertEqual(edited.status_code, 200)
                source.refresh_from_db()
                self.assertEqual(source.payload, source_payload)
                self.assertEqual(SolutionTemplateWorkingDraft.objects.get(template=source).payload["remark"], "未保存内容")

    def test_copy_company_template_to_personal_requires_read_access_only(self):
        source = self.create_blank_template(scope="company", admin=True)
        response = solution_templates(self.request("post", "/solution-templates", {
            "source_template_id": source["id"], "scope": "personal",
            "usage_scenarios": "自定义场景", "main_equipment": "",
        }, user_id="reader"))
        self.assertEqual(response.status_code, 201)
        copied = SolutionTemplate.objects.get(pk=self.response_json(response)["data"]["id"])
        self.assertEqual(copied.owner.auth_user_id, "reader")
        self.assertEqual(copied.name, "标准模板（副本）")
        self.assertEqual(copied.usage_scenarios, "自定义场景")
        self.assertEqual(copied.main_equipment, "")
        denied = solution_templates(self.request("post", "/solution-templates", {
            "source_template_id": source["id"], "scope": "company",
        }, user_id="reader"))
        self.assertEqual(denied.status_code, 403)

    def test_project_manager_can_copy_personal_template_into_company_scope(self):
        source = self.create_blank_template(user_id="project-manager", business_type="project")
        user = current_user(self.request("get", "/solution-templates", user_id="project-manager"))
        user.roles.add(Role.objects.get(code="project_manager"))
        response = solution_templates(self.request("post", "/solution-templates", {
            "source_template_id": source["id"], "scope": "company",
        }, user_id="project-manager"))
        self.assertEqual(response.status_code, 201)
        copied = SolutionTemplate.objects.get(pk=self.response_json(response)["data"]["id"])
        self.assertEqual(copied.scope, "company")
        self.assertIsNone(copied.owner_id)
        self.assertEqual(copied.created_by, user)

    def test_copy_template_cannot_read_other_users_personal_or_deleted_sources(self):
        personal = self.create_blank_template(user_id="private-owner")
        company = self.create_blank_template(scope="company", admin=True)
        SolutionTemplate.objects.filter(pk=company["id"]).update(is_deleted=True)
        initial_count = SolutionTemplate.objects.count()
        for source_id, admin in ((personal["id"], False), (personal["id"], True), (company["id"], True), (999999, True)):
            with self.subTest(source_id=source_id, admin=admin):
                response = solution_templates(self.request("post", "/solution-templates", {
                    "source_template_id": source_id,
                }, user_id="other", admin=admin))
                self.assertEqual(response.status_code, 404)
        self.assertEqual(SolutionTemplate.objects.count(), initial_count)

    def test_copy_template_rejects_invalid_or_conflicting_source_selection(self):
        source = self.create_blank_template()
        for source_id in (0, -1, True, "invalid", "²", 1.5):
            with self.subTest(source_id=source_id):
                response = solution_templates(self.request("post", "/solution-templates", {
                    "source_template_id": source_id, "business_type": "product",
                }))
                self.assertEqual(response.status_code, 422)
        response = solution_templates(self.request("post", "/solution-templates", {
            "source_template_id": source["id"], "source_solution_id": 999999,
        }))
        self.assertEqual(response.status_code, 422)
        self.assertEqual(SolutionTemplate.objects.count(), 1)

    def test_source_picker_only_lists_explicitly_saved_versions(self):
        request = self.request("get", "/solution-templates/sources", user_id="source-admin", admin=True)
        owner = current_user(request)
        opportunity = Opportunity.objects.create(
            name="来源方案项目",
            customer_name="测试学校",
            owner=owner,
            order_type="产品销售",
        )
        workspace = Solution.objects.create(
            opportunity=opportunity,
            name="未发布工作区",
            created_by=owner,
            version_no=0,
            review_status="draft",
        )

        empty_sources = solution_template_sources(request)
        self.assertEqual(self.response_json(empty_sources)["data"], [])

        saved = Solution.objects.create(
            opportunity=opportunity,
            repository_id=workspace.repository_id,
            base_version=workspace,
            name="已保存来源方案",
            created_by=owner,
            version_no=1,
            review_status="approved",
            is_current=True,
        )
        sources = solution_template_sources(request)
        self.assertEqual(
            [row["id"] for row in self.response_json(sources)["data"]],
            [saved.id],
        )

        rejected = solution_templates(self.request("post", "/solution-templates", {
            "name": "不应创建的模板",
            "scope": "personal",
            "source_solution_id": workspace.id,
        }, user_id="source-admin", admin=True))
        self.assertEqual(rejected.status_code, 404)

    def test_source_picker_batches_many_repositories_without_loading_item_snapshots(self):
        request = self.request("get", "/solution-templates/sources", admin=True)
        owner = current_user(request)
        opportunity = Opportunity.objects.create(
            name="批量来源项目", customer_name="测试学校", owner=owner, order_type="项目销售",
        )
        chosen = []
        for index in range(12):
            current = Solution.objects.create(
                opportunity=opportunity, name=f"已生效方案{index}", created_by=owner,
                version_no=1, review_status="approved", is_current=True,
            )
            chosen.append(current)
            Solution.objects.create(
                opportunity=opportunity, name=f"较新草稿{index}", created_by=owner,
                repository_id=current.repository_id, version_no=2, review_status="draft",
            )
            SolutionItem.objects.bulk_create([
                SolutionItem(solution=current, quantity=1, snapshot_json={"name": "设备", "parameters": "参数" * 1000})
                for _ in range(index % 3 + 1)
            ])

        with self.assertNumQueries(2):
            rows = _source_solution_rows(request, owner)
        self.assertEqual([row["id"] for row in rows], [row.id for row in reversed(chosen)])
        self.assertEqual([row["item_count"] for row in rows], [index % 3 + 1 for index in reversed(range(12))])
        self.assertTrue(all(row["business_type"] == "project" for row in rows))
        self.assertTrue(all(row["version_no"] == 1 for row in rows))

    def test_source_picker_keeps_latest_saved_fallback_and_business_filter(self):
        request = self.request("get", "/solution-templates/sources", admin=True)
        owner = current_user(request)
        product_project = Opportunity.objects.create(
            name="产品销售来源", customer_name="客户", owner=owner, order_type="产品销售",
        )
        project = Opportunity.objects.create(
            name="项目销售来源", customer_name="客户", owner=owner, order_type="项目销售",
        )
        older = Solution.objects.create(
            opportunity=product_project, name="旧版", created_by=owner,
            version_no=1, review_status="approved", is_current=False,
        )
        latest = Solution.objects.create(
            opportunity=product_project, name="最新可见保存版", created_by=owner,
            repository_id=older.repository_id, version_no=2, review_status="draft",
        )
        Solution.objects.create(
            opportunity=product_project, name="已删除新版", created_by=owner,
            repository_id=older.repository_id, version_no=3, is_deleted=True,
        )
        Solution.objects.create(
            opportunity=project, name="项目生效版", created_by=owner,
            version_no=1, review_status="approved", is_current=True,
        )
        Solution.objects.create(
            opportunity=project, name="未保存工作区", created_by=owner, version_no=0,
        )
        with self.assertNumQueries(2):
            rows = _source_solution_rows(request, owner, "product")
        self.assertEqual([row["id"] for row in rows], [latest.id])
        self.assertEqual(rows[0]["item_count"], 0)
        self.assertEqual(rows[0]["opportunity_name"], product_project.name)

    def test_instantiating_template_clones_items_without_linking_future_edits(self):
        admin_request = self.request("get", "/solution-templates", user_id="instantiate-admin", admin=True)
        owner = current_user(admin_request)
        opportunity = Opportunity.objects.create(
            name="产品销售项目",
            customer_name="测试客户",
            owner=owner,
            order_type="产品销售",
        )
        category = Category.objects.create(name="自制设备")
        product = Product.objects.create(name="讲台", sku="P-002", category=category)
        template = SolutionTemplate.objects.create(
            name="产品销售模板",
            scope="personal",
            business_type="product",
            owner=owner,
            created_by=owner,
            updated_by=owner,
            payload={
                "name": "产品销售模板",
                "remark": "模板备注",
                "items": [{
                    "product_id": product.id,
                    "snapshot_json": {"name": "讲台", "model": "P-002"},
                    "quantity": 4,
                    "a1_unit_price": 1000,
                    "dealer_unit_price": 1500,
                    "actual_factory_unit_price": 1400,
                    "bid_unit_price": 1800,
                    "classroom_type": "未分组",
                }],
                "extraClassrooms": [],
                "roomDiscounts": {},
                "roomCounts": {},
                "bidPriceInput": None,
                "budgetPriceInput": 8000,
                "proposalDiscountPercent": 90,
                "quoteTargets": {},
                "quoteUnits": ["迈杰"],
                "auxiliaryFees": {},
            },
        )

        response = solution_templates(self.request("post", f"/solution-templates/{template.id}/instantiate", {
            "opportunity_id": opportunity.id,
            "name": "客户产品方案",
        }, user_id="instantiate-admin", admin=True), template_id=template.id, action="instantiate")
        data = self.response_json(response)["data"]

        self.assertEqual(response.status_code, 201)
        self.assertEqual(data["name"], "客户产品方案")
        self.assertEqual(data["items"][0]["quantity"], 4)
        self.assertEqual(data["items"][0]["product_id"], product.id)
        template.payload["items"][0]["quantity"] = 9
        template.save(update_fields=["payload", "updated_at"])
        self.assertEqual(SolutionItem.objects.get(solution_id=data["id"]).quantity, 4)

    def test_template_without_an_explicit_quote_uses_salesperson_snapshot_then_a1(self):
        request = self.request("get", "/solution-templates", user_id="price-template-owner")
        owner = current_user(request)
        category = Category.objects.create(name="模板价格分类")
        product = Product.objects.create(
            name="模板价格产品",
            sku="TEMPLATE-PRICE-001",
            category=category,
        )

        def instantiate(*, snapshot, a1_price, dealer_price, suffix):
            opportunity = Opportunity.objects.create(
                name=f"模板价格项目-{suffix}",
                customer_name="测试客户",
                owner=owner,
                order_type="产品销售",
            )
            template = SolutionTemplate.objects.create(
                name=f"模板价格-{suffix}",
                scope="personal",
                business_type="product",
                owner=owner,
                created_by=owner,
                updated_by=owner,
                payload={
                    "name": f"模板价格-{suffix}",
                    "items": [{
                        "product_id": product.id,
                        "snapshot_json": snapshot,
                        "quantity": 1,
                        "a1_unit_price": a1_price,
                        "dealer_unit_price": dealer_price,
                        "actual_factory_unit_price": None,
                    }],
                },
            )
            response = solution_templates(
                self.request(
                    "post",
                    f"/solution-templates/{template.id}/instantiate",
                    {"opportunity_id": opportunity.id},
                    user_id="price-template-owner",
                ),
                template_id=template.id,
                action="instantiate",
            )
            self.assertEqual(response.status_code, 201, self.response_json(response))
            return SolutionItem.objects.get(solution_id=self.response_json(response)["data"]["id"])

        snapshot_item = instantiate(
            snapshot={"salesperson_price": 125},
            a1_price=100,
            dealer_price=150,
            suffix="snapshot",
        )
        zero_item = instantiate(
            snapshot={"salesperson_price": 0},
            a1_price=100,
            dealer_price=150,
            suffix="zero",
        )
        fallback_item = instantiate(
            snapshot={},
            a1_price=100,
            dealer_price=150,
            suffix="a1",
        )

        self.assertEqual(snapshot_item.actual_factory_unit_price, Decimal("125.00"))
        self.assertEqual(zero_item.actual_factory_unit_price, Decimal("0.00"))
        self.assertEqual(fallback_item.actual_factory_unit_price, Decimal("100.00"))

    def test_template_business_type_must_match_target_opportunity(self):
        template = self.create_blank_template(user_id="mismatch-admin", admin=True, business_type="product")
        owner = current_user(self.request("get", "/solution-templates", user_id="mismatch-admin", admin=True))
        opportunity = Opportunity.objects.create(
            name="项目销售商机",
            customer_name="测试客户",
            owner=owner,
            order_type="集成业务",
        )

        response = solution_templates(self.request("post", f"/solution-templates/{template['id']}/instantiate", {
            "opportunity_id": opportunity.id,
        }, user_id="mismatch-admin", admin=True), template_id=template["id"], action="instantiate")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.response_json(response)["code"], "TEMPLATE_BUSINESS_TYPE_MISMATCH")

    def test_zero_discount_values_are_preserved(self):
        template = self.create_blank_template(
            user_id="zero-discount-owner",
            business_type="project",
        )
        payload = template["payload"]
        payload["proposalDiscountPercent"] = 0
        payload["roomDiscounts"] = {"标准教室": 0}

        updated = solution_templates(
            self.request("put", f"/solution-templates/{template['id']}", {
                "name": template["name"],
                "payload": payload,
            }, user_id="zero-discount-owner"),
            template_id=template["id"],
        )
        updated_payload = self.response_json(updated)["data"]["payload"]

        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated_payload["proposalDiscountPercent"], 0)
        self.assertEqual(updated_payload["roomDiscounts"]["标准教室"], 0)

    def test_template_working_draft_is_personal_and_cleared_after_save(self):
        template = self.create_blank_template(user_id="draft-owner")
        payload = template["payload"]
        payload["remark"] = "尚未正式保存"
        save_draft = solution_template_working_draft(
            self.request("put", f"/solution-templates/{template['id']}/working-draft", payload, user_id="draft-owner"),
            template_id=template["id"],
        )
        owner_draft = solution_template_working_draft(
            self.request("get", f"/solution-templates/{template['id']}/working-draft", user_id="draft-owner"),
            template_id=template["id"],
        )
        other_draft = solution_template_working_draft(
            self.request("get", f"/solution-templates/{template['id']}/working-draft", user_id="other"),
            template_id=template["id"],
        )

        self.assertEqual(save_draft.status_code, 200)
        self.assertEqual(self.response_json(owner_draft)["data"]["payload"]["remark"], "尚未正式保存")
        self.assertEqual(other_draft.status_code, 404)
        self.assertEqual(SolutionTemplate.objects.get(pk=template["id"]).payload["remark"], "")

        save_template = solution_templates(
            self.request("put", f"/solution-templates/{template['id']}", {
                "name": template["name"],
                "payload": payload,
            }, user_id="draft-owner"),
            template_id=template["id"],
        )
        self.assertEqual(save_template.status_code, 200)
        self.assertFalse(SolutionTemplateWorkingDraft.objects.filter(template_id=template["id"]).exists())
        self.assertEqual(SolutionTemplate.objects.get(pk=template["id"]).payload["remark"], "尚未正式保存")
