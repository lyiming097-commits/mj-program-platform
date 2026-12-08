import importlib
import json
from copy import deepcopy

from django.apps import apps
from django.db import connection
from django.test import RequestFactory, TestCase

from ._test_draft_client import with_current_draft_revision
from .api_utils import current_user
from .models import Role, SolutionTemplate, SolutionTemplateCategory, SolutionTemplateWorkingDraft
from .views_templates import solution_template_categories, solution_templates


class TemplateCategoryTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def request(self, method, payload=None, *, user_id="category-owner", admin=False):
        if method == "get":
            request = self.factory.get("/solution-template-categories", payload or {})
        else:
            request = getattr(self.factory, method)("/solution-template-categories", json.dumps(payload or {}), content_type="application/json")
        request.auth_user_id = user_id
        request.auth_user_name = user_id
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = admin
        return request

    @staticmethod
    def data(response):
        return json.loads(response.content)

    def create_category(self, name="多媒体教室", *, scope="personal", user_id="category-owner", admin=False):
        response = solution_template_categories(self.request("post", {"name": name, "scope": scope}, user_id=user_id, admin=admin))
        self.assertEqual(response.status_code, 201, response.content)
        return self.data(response)["data"]

    def create_template(self, category, *, user_id="category-owner", admin=False):
        response = solution_templates(self.request("post", {
            "name": "混合式教室方案", "scope": category["scope"],
            "category_id": category["id"], "business_type": "project",
            "usage_scenarios": "常规教室，面积80平方米左右\n线上、线下学生同上一节课",
            "main_equipment": "智慧教学一体机\n回显大屏\n无线领夹麦",
        }, user_id=user_id, admin=admin))
        self.assertEqual(response.status_code, 201, response.content)
        return self.data(response)["data"]

    def test_personal_categories_and_templates_are_isolated(self):
        first = self.create_category()
        second = self.create_category(user_id="other-owner")
        listed = self.data(solution_template_categories(self.request("get")))["data"]
        self.assertEqual([row["id"] for row in listed], [first["id"]])
        response = solution_templates(self.request("post", {
            "name": "越权模板", "scope": "personal", "business_type": "project", "category_id": second["id"],
        }))
        self.assertEqual(response.status_code, 404)
        response = solution_template_categories(self.request("put", {"name": "越权改名"}), category_id=second["id"])
        self.assertEqual(response.status_code, 404)
        response = solution_template_categories(self.request("get"), category_id=second["id"])
        self.assertEqual(response.status_code, 404)

    def test_company_category_permissions_follow_template_permissions(self):
        denied = solution_template_categories(self.request("post", {"name": "公司分类", "scope": "company"}))
        self.assertEqual(denied.status_code, 403)
        manager = current_user(self.request("get", user_id="manager"))
        manager.roles.add(Role.objects.get(code="project_manager"))
        category = self.create_category(scope="company", user_id="manager")
        listed = self.data(solution_template_categories(self.request("get", {"scope": "company"})))["data"]
        self.assertEqual(listed[0]["id"], category["id"])
        self.assertFalse(listed[0]["can_edit"])
        denied = solution_template_categories(self.request("put", {"name": "任意改名"}), category_id=category["id"])
        self.assertEqual(denied.status_code, 403)
        changed = solution_template_categories(self.request("put", {"name": "已改公司分类"}, admin=True), category_id=category["id"])
        self.assertEqual(changed.status_code, 200)

    def test_both_manager_roles_can_maintain_company_categories_created_by_others(self):
        for role_code in ("admin", "project_manager"):
            with self.subTest(role=role_code):
                user_id = f"category-{role_code}"
                user = current_user(self.request("get", user_id=user_id))
                user.roles.add(Role.objects.get(code=role_code))
                own = self.create_category(name=f"自建-{role_code}", scope="company", user_id=user_id)
                self.assertTrue(own["can_edit"])
                shared = self.create_category(name=f"共用-{role_code}", scope="company", user_id="creator", admin=True)
                listed = self.data(solution_template_categories(self.request(
                    "get", {"scope": "company"}, user_id=user_id,
                )))["data"]
                self.assertTrue(next(row for row in listed if row["id"] == shared["id"])["can_edit"])
                changed = solution_template_categories(self.request(
                    "put", {"name": f"改名-{role_code}"}, user_id=user_id,
                ), category_id=shared["id"])
                self.assertEqual(changed.status_code, 200)
                deleted = solution_template_categories(self.request("delete", user_id=user_id), category_id=shared["id"])
                self.assertEqual(deleted.status_code, 200)

    def test_regular_and_product_managers_have_read_only_company_categories(self):
        shared = self.create_category(scope="company", user_id="creator", admin=True)
        for user_id, role_code in (("regular", "salesperson"), ("products", "product_manager")):
            with self.subTest(role=role_code):
                user = current_user(self.request("get", user_id=user_id))
                user.roles.add(Role.objects.get(code=role_code))
                listed = self.data(solution_template_categories(self.request(
                    "get", {"scope": "company"}, user_id=user_id,
                )))["data"]
                self.assertEqual(len(listed), 1)
                self.assertFalse(listed[0]["can_edit"])
                created = solution_template_categories(self.request(
                    "post", {"name": "越权新建", "scope": "company"}, user_id=user_id,
                ))
                changed = solution_template_categories(self.request(
                    "put", {"name": "越权修改"}, user_id=user_id,
                ), category_id=shared["id"])
                deleted = solution_template_categories(self.request("delete", user_id=user_id), category_id=shared["id"])
                self.assertEqual([created.status_code, changed.status_code, deleted.status_code], [403, 403, 403])
        category = SolutionTemplateCategory.objects.get(pk=shared["id"])
        self.assertEqual(category.name, shared["name"])
        self.assertFalse(category.is_deleted)

    def test_template_creation_persists_category_and_preview(self):
        category = self.create_category()
        template = self.create_template(category)
        self.assertEqual(template["category_id"], category["id"])
        self.assertEqual(template["category_name"], "多媒体教室")
        self.assertIn("面积80", template["usage_scenarios"])
        listed = self.data(solution_templates(self.request("get")))["data"]
        self.assertEqual(listed[0]["main_equipment"], "智慧教学一体机\n回显大屏\n无线领夹麦")
        categories = self.data(solution_template_categories(self.request("get")))["data"]
        self.assertEqual(categories[0]["template_count"], 1)

    def test_preview_save_preserves_template_payload_and_working_draft(self):
        first = self.create_category()
        second = self.create_category("录播教室")
        output = self.create_template(first)
        template = SolutionTemplate.objects.get(pk=output["id"])
        snapshot = deepcopy(template.payload)
        owner = current_user(self.request("get"))
        draft = SolutionTemplateWorkingDraft.objects.create(template=template, user=owner, payload={"name": "尚未保存的商品配置"})
        response = solution_templates(self.request("put", {
            "category_id": second["id"], "usage_scenarios": "精品课程录制", "main_equipment": "高清摄像机\n录播主机",
        }), template_id=template.pk, action="preview")
        self.assertEqual(response.status_code, 200)
        template.refresh_from_db()
        self.assertEqual(template.payload, snapshot)
        self.assertEqual(template.category_id, second["id"])
        self.assertEqual(template.usage_scenarios, "精品课程录制")
        self.assertTrue(SolutionTemplateWorkingDraft.objects.filter(pk=draft.pk).exists())

    def test_project_preview_budget_uses_saved_rows_counts_and_pricing_overrides(self):
        output = self.create_template(self.create_category())
        template = SolutionTemplate.objects.get(pk=output["id"])
        template.payload.update({
            "items": [
                {"classroom_type": "普通教室", "quantity": 1.5, "actual_factory_unit_price": 80,
                 "dealer_margin_rate": 20, "budget_audit_margin_rate": 20},
                {"classroom_type": "录播教室", "quantity": 2, "actual_factory_unit_price": 999,
                 "snapshot_json": {"pricing_overrides": {"proposed_budget_unit_price": 150}}},
                {"classroom_type": "普通教室", "quantity": 2, "actual_factory_unit_price": 999,
                 "snapshot_json": {"pricing_overrides": {"proposed_bid_unit_price": 50}}},
                {"classroom_type": "录播教室", "quantity": 2, "proposed_budget_unit_price": 0,
                 "snapshot_json": {"pricing_overrides": {"proposed_budget_unit_price": 999}}},
                {"quantity": 0, "actual_factory_unit_price": 999},
                {"quantity": 2, "actual_factory_unit_price": 999, "budget_audit_margin_rate": 100},
            ],
            "roomCounts": {"普通教室": 2, "录播教室": 3},
            "budgetPriceInput": 999999,
            "bidPriceInput": 999999,
            "auxiliaryFees": {"mode": "manual", "items": [{"name": "运费", "amount": 1000}]},
        })
        template.save(update_fields=["payload"])
        owner = current_user(self.request("get"))
        SolutionTemplateWorkingDraft.objects.create(template=template, user=owner, payload={
            "items": [{"quantity": 1, "actual_factory_unit_price": 999999}],
        })
        listed = self.data(solution_templates(self.request("get")))["data"][0]
        self.assertEqual(listed["total_budget_price"], 1475)
        self.assertNotIn("payload", listed)
        detail = self.data(solution_templates(self.request("get"), template_id=template.pk))["data"]
        self.assertEqual(detail["total_budget_price"], 1475)
        self.assertEqual(detail["payload"], template.payload)

    def test_product_preview_budget_uses_final_quote_without_classroom_multiplier(self):
        category = self.create_category()
        response = solution_templates(self.request("post", {
            "name": "产品模板", "scope": "personal", "category_id": category["id"], "business_type": "product",
        }))
        output = self.data(response)["data"]
        self.assertEqual(output["total_budget_price"], 0)
        template = SolutionTemplate.objects.get(pk=output["id"])
        template.payload.update({
            "items": [
                {"classroom_type": "产品清单", "quantity": 2.5, "actual_factory_unit_price": 12.34,
                 "snapshot_json": {"pricing_overrides": {"proposed_budget_unit_price": 999}}},
                {"quantity": 3, "actual_factory_unit_price": 0, "dealer_unit_price": 999},
                {"quantity": 3, "dealer_unit_price": 999},
                {"quantity": 0.5, "actual_factory_unit_price": 0.01},
            ],
            "roomCounts": {"产品清单": 99},
        })
        template.save(update_fields=["payload"])
        listed = self.data(solution_templates(self.request("get")))["data"][0]
        self.assertEqual(listed["total_budget_price"], 30.86)

    def test_full_template_save_keeps_preview_fields(self):
        category = self.create_category()
        template = self.create_template(category)
        payload = with_current_draft_revision(
            {"name": "更名后的方案", "payload": template["payload"]},
            f"/solution-templates/{template['id']}", "category-owner",
        )
        response = solution_templates(self.request("put", payload), template_id=template["id"])
        self.assertEqual(response.status_code, 200)
        updated = self.data(response)["data"]
        self.assertEqual(updated["category_id"], category["id"])
        self.assertEqual(updated["usage_scenarios"], template["usage_scenarios"])
        self.assertEqual(updated["main_equipment"], template["main_equipment"])

    def test_cross_scope_category_is_rejected(self):
        company = self.create_category(scope="company", user_id="system-admin", admin=True)
        response = solution_templates(self.request("post", {
            "name": "混用分类", "scope": "personal", "business_type": "project", "category_id": company["id"],
        }))
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.data(response)["code"], "TEMPLATE_CATEGORY_SCOPE_MISMATCH")

    def test_category_cannot_be_deleted_until_templates_are_removed(self):
        category = self.create_category()
        template = self.create_template(category)
        blocked = solution_template_categories(self.request("delete"), category_id=category["id"])
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(self.data(blocked)["code"], "TEMPLATE_CATEGORY_IN_USE")
        self.assertEqual(solution_templates(self.request("delete"), template_id=template["id"]).status_code, 200)
        self.assertEqual(solution_template_categories(self.request("delete"), category_id=category["id"]).status_code, 200)
        response = solution_templates(self.request("post", {
            "name": "使用已删除分类", "scope": "personal", "business_type": "project", "category_id": category["id"],
        }))
        self.assertEqual(response.status_code, 404)

    def test_duplicate_names_are_rejected_only_in_same_owner_scope(self):
        self.create_category()
        duplicate = solution_template_categories(self.request("post", {"name": "多媒体教室", "scope": "personal"}))
        self.assertEqual(duplicate.status_code, 409)
        self.create_category(user_id="other-owner")
        self.create_category(scope="company", admin=True)

    def test_preview_permissions_and_validation(self):
        category = self.create_category()
        template = self.create_template(category)
        denied = solution_templates(self.request("put", {"usage_scenarios": "越权编辑"}, user_id="other-owner"), template_id=template["id"], action="preview")
        self.assertEqual(denied.status_code, 404)
        for invalid in ("x" * 4001, {"html": "<script>"}):
            response = solution_templates(self.request("put", {"usage_scenarios": invalid}), template_id=template["id"], action="preview")
            self.assertEqual(response.status_code, 422)

    def test_backfill_groups_legacy_templates_without_changing_content(self):
        first = current_user(self.request("get"))
        second = current_user(self.request("get", user_id="other-owner"))
        payload = {"items": [{"product_name": "旧模板商品", "quantity": 3}], "budgetPriceInput": 5000}
        company = SolutionTemplate.objects.create(name="旧公司模板", scope="company", business_type="project", payload=payload)
        own = SolutionTemplate.objects.create(name="旧个人模板", scope="personal", owner=first, business_type="project", payload=payload)
        other = SolutionTemplate.objects.create(name="其他人的旧模板", scope="personal", owner=second, business_type="project", payload=payload)
        migrate = importlib.import_module("maijie_mall_api.migrations.0065_group_existing_solution_templates").group_existing_templates
        migrate(apps, connection.schema_editor())
        migrate(apps, connection.schema_editor())
        for template in (company, own, other):
            template.refresh_from_db()
            self.assertIsNotNone(template.category_id)
            self.assertEqual(template.category.name, "未分类")
            self.assertEqual(template.payload, payload)
        self.assertNotEqual(own.category_id, other.category_id)
        self.assertEqual(SolutionTemplateCategory.objects.filter(name="未分类").count(), 3)
