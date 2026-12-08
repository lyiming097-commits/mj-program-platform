from ._test_draft_client import with_current_draft_revision
import json
from decimal import Decimal
from unittest.mock import patch

from django.test import RequestFactory, TestCase

from .api_utils import api_view, ok
from .models import (
    AppUser, Category, Opportunity, Product, Role, Solution, SolutionItem,
    SolutionTemplate, SolutionWorkingDraft,
)
from .product_source import _normalize_row, _upsert_products
from .serializers import product_out, solution_item_out, solution_out
from .solution_admin_prices import PRIVATE_KEYS, normalize_payload_prices
from .views_internal import internal_crm_opportunity_amounts
from .views_sales import solution_items, solution_working_draft, solutions
from .views_templates import solution_templates


class SolutionAdminPriceTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.admin = AppUser.objects.create(auth_user_id="private-cost-admin", name="商城管理员")
        self.admin.roles.add(Role.objects.get(code="admin"))
        self.editor = AppUser.objects.create(auth_user_id="private-cost-editor", name="业务员")
        self.editor.roles.add(Role.objects.get(code="salesperson"))
        self.category = Category.objects.create(name="测试分类")
        self.product = Product.objects.create(
            name="测试产品", model="TEST", category=self.category, brand="迈杰",
            a0_price=Decimal("20.00"), bom_price=Decimal("10.00"),
            a1_price=Decimal("50.00"), cost_price=Decimal("50.00"), guide_price=Decimal("100.00"),
        )
        self.opportunity = Opportunity.objects.create(
            name="成本测试项目", owner=self.editor, created_by=self.editor,
            order_type="产品销售", source_opportunity_id="crm-private-cost",
        )
        self.solution = Solution.objects.create(
            opportunity=self.opportunity, name="成本测试方案", created_by=self.editor,
            version_no=0, review_status="draft",
        )
        self.item = SolutionItem.objects.create(
            solution=self.solution, product=self.product,
            quantity=Decimal("1.500"), a1_unit_price=50, actual_factory_unit_price=100,
            a0_unit_price=Decimal("25.00"), bom_unit_price=Decimal("12.00"),
            snapshot_json={"name": self.product.name}, classroom_type="教室一",
        )
        # Isolate the CRM visibility network call; exercise real role/field checks.
        visibility = patch("maijie_mall_api.views_sales._crm_visible_solutions", side_effect=lambda *args: Solution.objects.all())
        visibility.start()
        self.addCleanup(visibility.stop)

    def request(self, verb, payload=None, *, admin=False, platform_admin=False):
        user = self.admin if admin else self.editor
        payload = with_current_draft_revision(payload, "/test", user.auth_user_id, self.solution)
        if verb == "get":
            request = self.factory.get("/test", data=payload or {})
        else:
            request = getattr(self.factory, verb)("/test", data=json.dumps(payload or {}), content_type="application/json")
        request.auth_user_id = user.auth_user_id
        request.auth_user_name = user.name
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = platform_admin
        return request

    def row(self, **values):
        return {**solution_item_out(self.item), **values}

    def payload(self, **row_values):
        return {
            "name": self.solution.name, "change_description": "测试价格修改",
            "items": [self.row(**row_values)], "classroom_configs": {},
        }

    def data(self, response, status=200):
        self.assertEqual(response.status_code, status, response.content)
        return json.loads(response.content)["data"]

    def assert_hidden(self, value):
        if isinstance(value, dict):
            self.assertFalse(set(value) & PRIVATE_KEYS)
            for item in value.values():
                self.assert_hidden(item)
        elif isinstance(value, list):
            for item in value:
                self.assert_hidden(item)

    def test_admin_edits_are_scheme_only_and_survive_new_version(self):
        self.solution.created_by = self.admin
        self.solution.save()
        updated = self.data(solution_items(self.request("put", {
            "a0_unit_price": "30.12", "bom_unit_price": 0,
        }, admin=True), item_id=self.item.id))
        self.assertEqual(updated["a0_unit_price"], 30.12)
        self.assertEqual(updated["bom_unit_price"], 0)
        self.item.refresh_from_db()
        version = self.data(solutions(self.request("post", self.payload(), admin=True),
                                      solution_id=self.solution.id, action="versions"), 201)
        self.assertEqual(version["items"][0]["a0_unit_price"], 30.12)
        self.assertEqual(version["a0_total"], 45.18)
        self.assertEqual(version["bom_total"], 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.a0_price, Decimal("20.00"))
        self.assertEqual(self.product.bom_price, Decimal("10.00"))
        Product.objects.filter(pk=self.product.pk).update(a0_price=99, bom_price=88)
        saved = Solution.objects.get(pk=version["id"])
        self.assertEqual(solution_out(saved, True)["a0_total"], 45.18)
        self.assertEqual(solution_out(saved, True)["bom_total"], 0)

    def test_ordinary_editor_cannot_override_or_receive_private_prices(self):
        response = solution_items(self.request("put", {
            "a0_unit_price": 999, "bom_unit_price": 999,
            "snapshot_json": {"a0_price": 888, "nested": {"bomPrice": 888}},
        }), item_id=self.item.pk)
        self.assert_hidden(self.data(response))
        self.item.refresh_from_db()
        self.assertEqual(self.item.a0_unit_price, Decimal("25.00"))
        self.assertEqual(self.item.bom_unit_price, Decimal("12.00"))
        self.assert_hidden(self.item.snapshot_json)

    def test_ordinary_draft_and_version_preserve_admin_overrides(self):
        payload = self.payload(a0_unit_price=999, bom_unit_price=999)
        self.data(solution_working_draft(self.request("put", payload), self.solution.pk))
        draft = SolutionWorkingDraft.objects.get(solution=self.solution, user=self.editor)
        self.assertEqual(draft.payload["items"][0]["a0_unit_price"], 25)
        self.assertEqual(draft.payload["items"][0]["bom_unit_price"], 12)
        self.assert_hidden(self.data(solution_working_draft(self.request("get"), self.solution.pk)))
        visible_payload = self.payload()
        visible_payload["items"][0].pop("a0_unit_price")
        visible_payload["items"][0].pop("bom_unit_price")
        version_data = self.data(solutions(self.request("post", visible_payload),
            solution_id=self.solution.pk, action="versions"), 201)
        self.assert_hidden(version_data)
        version_item = Solution.objects.get(pk=version_data["id"]).items.get()
        self.assertEqual(version_item.a0_unit_price, Decimal("25.00"))
        self.assertEqual(version_item.bom_unit_price, Decimal("12.00"))

    def test_catalog_proxy_and_diff_redaction_and_live_platform_admin(self):
        @api_view
        def example(request):
            return ok({"product": product_out(self.product, True), "detail": {
                "priceInfo": {"a0Auto": 20, "bomPrice": 10, "a1Auto": 50},
            }, "diff": [{"field": "a0_unit_price", "before": 20, "after": 25},
                        {"field": "a1_unit_price", "before": 50, "after": 60}]})
        response = example(self.request("get"))
        data = self.data(response)
        self.assert_hidden(data)
        self.assertEqual(len(data["diff"]), 1)
        self.assertEqual(data["detail"]["priceInfo"], {"a1Auto": 50})
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(self.data(example(self.request("get", admin=True)))["product"]["a0_price"], 20)
        self.editor.can_use_system_admin = True
        self.editor.save()
        self.assert_hidden(self.data(example(self.request("get"))))
        self.assertEqual(self.data(example(self.request("get", platform_admin=True)))["product"]["bom_price"], 10)

    def test_new_and_replaced_products_use_archive_prices_for_ordinary_editor(self):
        other = Product.objects.create(name="另一产品", category=self.category, a0_price=7, bom_price=0)
        payload = {"items": [self.row(product_id=other.pk, a0_unit_price=999, bom_unit_price=999)]}
        normalize_payload_prices(payload, self.editor, [self.row()])
        self.assertEqual(payload["items"][0]["a0_unit_price"], 7)
        self.assertEqual(payload["items"][0]["bom_unit_price"], 0)
        payload["items"][0]["product_id"] = None
        payload["items"][0]["snapshot_json"] = {"temp_product_id": 55}
        normalize_payload_prices(payload, self.editor, [self.row()])
        self.assertIsNone(payload["items"][0]["a0_unit_price"])

    def test_diff_only_response_cannot_leak_prices_in_qualified_field_names(self):
        @api_view
        def diff(request):
            return ok({"changes": [
                {"field": "row-id.a0_unit_price", "before": 20, "after": 30},
                {"field": "row-id.bom_unit_price", "before": 10, "after": 15},
                {"field": "row-id.quantity", "before": 1, "after": 2},
            ]})
        data = self.data(diff(self.request("get")))
        self.assertEqual(data["changes"], [{"field": "row-id.quantity", "before": 1, "after": 2}])
        self.assertEqual(len(self.data(diff(self.request("get", admin=True)))["changes"]), 3)

    def test_missing_upstream_prices_can_be_filled_later_and_zero_is_kept(self):
        self.product.a0_price = None
        self.product.save()
        self.item.a0_unit_price = None
        self.item.bom_unit_price = Decimal("0")
        self.item.save()
        payload = self.payload()
        normalize_payload_prices(payload, self.admin)
        self.assertIsNone(payload["items"][0]["a0_unit_price"])
        self.product.a0_price = Decimal("18")
        self.product.save()
        self.assertEqual(solution_item_out(self.item)["a0_unit_price"], 18)
        normalize_payload_prices(payload, self.admin)
        self.assertEqual(payload["items"][0]["a0_unit_price"], 18)
        self.assertEqual(payload["items"][0]["bom_unit_price"], 0)

    def test_legacy_statistics_prices_restore_from_source_without_overriding_edits(self):
        self.solution.version_no = 1
        self.solution.review_status = "approved"
        self.solution.is_current = True
        self.solution.save(update_fields=["version_no", "review_status", "is_current"])
        self.item.product = None
        self.item.a0_unit_price = None
        self.item.bom_unit_price = None
        self.item.snapshot_json = {
            "name": "精灵中控(丹麦客户)", "a0_price": "233.12", "bom_price": "139.87",
            "operation_statistics_import": {
                "source_file": "新导入.xlsx",
                "raw_cells": {"AA": "233.12", "Z": "139.87"},
            },
        }
        self.item.save()
        detail = solution_out(self.solution, True)
        self.assertEqual(detail["items"][0]["a0_unit_price"], 233.12)
        self.assertEqual(detail["items"][0]["bom_unit_price"], 139.87)
        self.assertEqual(detail["a0_total"], 349.68)
        self.assertEqual(detail["bom_total"], 209.80)
        admin_data = self.data(solutions(self.request("get", admin=True), solution_id=self.solution.pk))
        self.assertEqual(admin_data["items"][0]["a0_unit_price"], 233.12)
        ordinary_data = self.data(solutions(self.request("get"), solution_id=self.solution.pk))
        self.assert_hidden(ordinary_data)
        self.assertNotIn("raw_cells", ordinary_data["items"][0]["snapshot_json"]["operation_statistics_import"])
        internal_request = self.factory.post("/internal", data=json.dumps({
            "opportunityIds": [self.opportunity.source_opportunity_id],
        }), content_type="application/json")
        with patch("maijie_mall_api.views_internal.validate_internal_service_request", return_value={
            "ok": True, "appId": "crm", "serviceName": "crm-backend",
        }):
            crm_row = self.data(internal_crm_opportunity_amounts(internal_request))["items"][0]
        self.assertEqual(crm_row["a0Total"], 349.68)
        self.assertEqual(crm_row["bomTotal"], 209.80)

        payload = {"items": [self.row()]}
        payload["items"][0].pop("a0_unit_price")
        payload["items"][0].pop("bom_unit_price")
        normalize_payload_prices(payload, self.editor, [self.row()])
        self.assertEqual(payload["items"][0]["a0_unit_price"], 233.12)
        self.assertEqual(payload["items"][0]["bom_unit_price"], 139.87)

        self.item.a0_unit_price = Decimal("0")
        self.item.bom_unit_price = Decimal("9.00")
        self.item.save()
        self.assertEqual(solution_item_out(self.item)["a0_unit_price"], 0)
        self.assertEqual(solution_item_out(self.item)["bom_unit_price"], 9)

    def test_unmarked_snapshot_prices_do_not_replace_archive_prices(self):
        self.item.a0_unit_price = None
        self.item.bom_unit_price = None
        self.item.snapshot_json = {"a0_price": "999", "bom_price": "888"}
        self.item.save()
        row = solution_item_out(self.item)
        self.assertEqual(row["a0_unit_price"], 20)
        self.assertEqual(row["bom_unit_price"], 10)

    def test_project_totals_and_crm_use_scheme_prices_quantity_and_room_count(self):
        self.opportunity.order_type = "项目销售"
        self.opportunity.save()
        self.solution.review_status = "approved"
        self.solution.is_current = True
        self.solution.version_no = 1
        self.solution.classroom_configs = {"教室一": {"count": 3}}
        self.solution.save()
        detail = solution_out(self.solution, True)
        self.assertEqual(detail["a0_total"], 112.5)
        self.assertEqual(detail["bom_total"], 54)
        request = self.factory.post("/internal", data=json.dumps({
            "opportunityIds": [self.opportunity.source_opportunity_id],
        }), content_type="application/json")
        with patch("maijie_mall_api.views_internal.validate_internal_service_request", return_value={
            "ok": True, "appId": "crm", "serviceName": "crm-backend",
        }):
            row = self.data(internal_crm_opportunity_amounts(request))["items"][0]
        self.assertEqual(row["a0Total"], 112.5)
        self.assertEqual(row["bomTotal"], 54)
        self.assertEqual(row["salespersonQuoteTotal"], 450)
        self.assertEqual(row["a1Total"], 225)

    def test_template_instantiation_preserves_private_snapshot_for_nonadmin(self):
        template = SolutionTemplate.objects.create(
            name="测试公司模板", scope="company", business_type="product", created_by=self.admin,
            payload={"items": [self.row(a0_unit_price=33, bom_unit_price=11)]},
        )
        response = solution_templates(self.request("post", {
            "opportunity_id": self.opportunity.pk,
        }), template_id=template.pk, action="instantiate")
        detail = self.data(response, 201)
        self.assert_hidden(detail)
        item = Solution.objects.get(pk=detail["id"]).items.get()
        self.assertEqual(item.a0_unit_price, Decimal("33"))
        self.assertEqual(item.bom_unit_price, Decimal("11"))

    def test_nonadmin_template_edit_preserves_hidden_costs(self):
        template = SolutionTemplate.objects.create(
            name="个人模板", scope="personal", business_type="product", owner=self.editor,
            payload={"items": [self.row(a0_unit_price=33, bom_unit_price=11)]},
        )
        visible_row = self.row(quantity=2)
        visible_row.pop("a0_unit_price")
        visible_row.pop("bom_unit_price")
        response = solution_templates(self.request("put", {"name": template.name,
            "payload": {"items": [visible_row]},
            **with_current_draft_revision({}, f"/solution-templates/{template.pk}", self.editor.auth_user_id),
        }), template_id=template.pk)
        self.assert_hidden(self.data(response))
        template.refresh_from_db()
        self.assertEqual(template.payload["items"][0]["a0_unit_price"], 33)
        self.assertEqual(template.payload["items"][0]["bom_unit_price"], 11)

    def test_other_management_roles_are_not_mall_administrators(self):
        for role_code in ("product_manager", "project_manager"):
            role = Role.objects.get(code=role_code)
            self.editor.roles.add(role)
            self.assert_hidden(self.data(solutions(self.request("get"), solution_id=self.solution.pk)))

    def test_invalid_admin_cost_is_rejected(self):
        self.solution.created_by = self.admin
        self.solution.save()
        for invalid in ("NaN", "Infinity", -1, "10000000000"):
            response = solution_items(self.request("put", {"a0_unit_price": invalid}, admin=True), item_id=self.item.pk)
            self.assertEqual(response.status_code, 422, response.content)
            self.assertEqual(json.loads(response.content)["code"], "INVALID_ADMIN_PRICE")

    def test_classroom_and_template_copies_preserve_costs_without_exposing_them(self):
        source = self.row()
        copy = self.row(id="new-row", lineage_key=None, snapshot_json={
            "_scheme_price_source": {"lineage_key": str(self.item.lineage_key)},
        })
        copy.pop("a0_unit_price")
        copy.pop("bom_unit_price")
        normalize_payload_prices({"items": [copy]}, self.editor, [source])
        self.assertEqual(copy["a0_unit_price"], 25)
        template = SolutionTemplate.objects.create(
            name="带成本的公司模板", scope="company", business_type="project", created_by=self.admin,
            payload={"items": [self.row(a0_unit_price=40, bom_unit_price=8)]},
        )
        copy["snapshot_json"]["_scheme_price_source"] = {
            "template_id": template.pk, "lineage_key": str(self.item.lineage_key),
        }
        normalize_payload_prices({"items": [copy]}, self.editor)
        self.assertEqual(copy["a0_unit_price"], 40)
        self.assertEqual(copy["bom_unit_price"], 8)
        # Another user's personal template is not an authorized copy source.
        template.scope = "personal"
        template.owner = self.admin
        template.save()
        normalize_payload_prices({"items": [copy]}, self.editor)
        self.assertEqual(copy["a0_unit_price"], 20)
        self.assertEqual(copy["bom_unit_price"], 10)

    def test_archive_sync_accepts_canonical_and_nested_prices_without_a1_fallback(self):
        row = _normalize_row({"id": 998, "short_name": "目录测试", "a0_price": 0,
            "bom_price": 12.34, "a1_price": 99})
        _upsert_products([row], [])
        product = Product.objects.get(product_archive_id=998)
        self.assertEqual(product.a0_price, Decimal("0"))
        self.assertEqual(product.bom_price, Decimal("12.34"))
        _upsert_products([_normalize_row({"id": 998, "priceInfo": {"a0Auto": 22.22, "bomPrice": 11.11}})], [])
        product.refresh_from_db()
        self.assertEqual(product.a0_price, Decimal("22.22"))
        self.assertEqual(product.bom_price, Decimal("11.11"))
        _upsert_products([_normalize_row({"id": 998, "a1_price": 999})], [])
        product.refresh_from_db()
        self.assertIsNone(product.a0_price)
        self.assertIsNone(product.bom_price)
