import json
from copy import deepcopy
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from .api_utils import current_user, permission_codes
from .models import AuditLog, Role, RoleAssignmentConfig, RoleAssignmentRule, Solution, SolutionTemplate, SolutionWorkingDraft, TempProduct
from .role_assignments import fixed_roles
from .solution_a1_prices import can_edit_a1
from .solution_admin_prices import normalize_payload_prices, price_snapshot
from . import test_solution_admin_prices as fixtures
from . import test_temp_product_batch_import as batch_fixtures
from .working_drafts import draft_revision
from .test_solution_import_matching import workbook_bytes, upload_request
from .views_sales import solution_items, solution_working_draft, solutions, import_solution
from .views_templates import solution_template_working_draft, solution_templates
from .views_workflow import temp_products, temp_product_batch_import
from .views_catalog import discount_products


class A1PricePermissionTests(TestCase):
    setUp = fixtures.SolutionAdminPriceTests.setUp
    request = fixtures.SolutionAdminPriceTests.request
    row = fixtures.SolutionAdminPriceTests.row
    payload = fixtures.SolutionAdminPriceTests.payload
    data = fixtures.SolutionAdminPriceTests.data

    def grant(self):
        self.editor.roles.add(Role.objects.get(code="a1_price_editor"))

    def test_role_is_separate_and_does_not_grant_business_or_private_price_access(self):
        role = Role.objects.get(code="a1_price_editor")
        self.assertEqual(list(role.permissions.values_list("code", flat=True)), ["solution.a1.edit"])
        self.assertIn("a1_price_editor", [role["code"] for role in fixed_roles()])
        for code in ("salesperson", "project_manager", "product_manager", "solution_direct_importer"):
            self.editor.roles.set([Role.objects.get(code=code)])
            self.assertFalse(can_edit_a1(self.editor), code)
        self.grant()
        self.assertTrue(can_edit_a1(self.editor))
        self.assertNotIn("*", permission_codes(self.editor))
        self.assertTrue(can_edit_a1(self.admin))

    def test_department_inheritance_explicit_grant_exclusion_and_proxy_subject(self):
        role = Role.objects.get(code="a1_price_editor")
        self.editor.department_ids = ["child"]
        self.editor.department_ancestor_ids = ["parent", "child"]
        self.editor.org_synced_at = timezone.now()
        self.editor.save()
        RoleAssignmentConfig.objects.update_or_create(key="default", defaults={"configured": True})
        rule = RoleAssignmentRule.objects.create(role=role, scope_type="department", target_id="parent")
        self.assertFalse(can_edit_a1(self.editor))
        rule.scope_type = "departmentSub"; rule.save()
        self.assertTrue(can_edit_a1(self.editor))
        RoleAssignmentRule.objects.create(role=role, scope_type="employee", target_id=self.editor.auth_user_id)
        excluded = RoleAssignmentRule.objects.create(role=role, scope_type="excludedEmployee", target_id=self.editor.auth_user_id)
        self.assertFalse(can_edit_a1(self.editor))
        request = self.request("get")
        request.auth_is_proxy = True
        request.auth_actor_user_id = self.admin.auth_user_id
        self.assertFalse(can_edit_a1(current_user(request)))
        excluded.delete()
        self.assertTrue(can_edit_a1(current_user(request)))
        request.auth_can_use_system_admin = True
        self.assertTrue(can_edit_a1(current_user(request)))

    def test_direct_row_api_rejects_cost_alias_but_quote_and_quantity_still_save(self):
        for field in ("a1_unit_price", "cost_price"):
            response = solution_items(self.request("put", {field: 1}), self.item.pk)
            self.assertEqual(response.status_code, 403, response.content)
        result = self.data(solution_items(self.request("put", {"actual_factory_unit_price": 123, "quantity": 3}), self.item.pk))
        self.assertEqual(result["a1_unit_price"], 50)
        self.assertEqual(result["actual_factory_unit_price"], 123)

    def test_draft_and_version_keep_server_cost_even_when_client_tampers(self):
        payload = self.payload(a1_unit_price=1, cost_price=2)
        payload["items"][0]["snapshot_json"].update(a1_price=3, cost_price=4, manual_pricing=True)
        result = self.data(solution_working_draft(self.request("put", payload), self.solution.pk))
        self.assertEqual(result["price_updates"][0]["a1_unit_price"], 50)
        saved = SolutionWorkingDraft.objects.get(solution=self.solution, user=self.editor).payload["items"][0]
        self.assertEqual(saved["a1_unit_price"], 50)
        self.assertIsNone(saved["cost_price"])
        self.assertEqual(saved["snapshot_json"]["a1_price"], 50)
        result = self.data(solutions(self.request("post", payload), self.solution.pk, action="versions"), 201)
        self.assertEqual(result["items"][0]["a1_unit_price"], 50)

    def test_new_product_uses_server_archive_and_unbound_manual_row_stays_missing(self):
        row = self.row(id="new", lineage_key=None, a1_unit_price=1, cost_price=2)
        unbound = {"id": "manual", "a1_unit_price": 999, "cost_price": 998, "snapshot_json": {"manual_pricing": True}}
        normalize_payload_prices({"items": [row, unbound]}, self.editor)
        self.assertEqual((row["a1_unit_price"], row["cost_price"]), (50, 50))
        self.assertIsNone(unbound["a1_unit_price"])
        self.assertIsNone(unbound["cost_price"])

    def test_legacy_zero_missing_and_admin_override_survive_quantity_edit_and_copy(self):
        for value in (0, None, 73):
            self.item.a1_unit_price = value; self.item.cost_price = None; self.item.save()
            original = price_snapshot(self.item)
            row = self.row(a1_unit_price=999, quantity=8)
            copy = {**deepcopy(row), "id": "copy", "lineage_key": None,
                    "snapshot_json": {**row["snapshot_json"], "_scheme_price_source": {"lineage_key": str(self.item.lineage_key)}}}
            normalize_payload_prices({"items": [row, copy]}, self.editor, [original])
            self.assertEqual(row["a1_unit_price"], value)
            self.assertEqual(copy["a1_unit_price"], value)

    def test_authorized_editor_can_set_zero_but_cannot_change_a0_bom_or_archive(self):
        self.grant()
        result = self.data(solution_items(self.request("put", {"a1_unit_price": 0, "a0_unit_price": 1, "bom_unit_price": 1}), self.item.pk))
        self.assertEqual(result["a1_unit_price"], 0)
        self.item.refresh_from_db(); self.product.refresh_from_db()
        self.assertEqual(self.item.a0_unit_price, Decimal("25"))
        self.assertEqual(self.item.bom_unit_price, Decimal("12"))
        self.assertEqual(self.product.a1_price, Decimal("50"))

    def test_personal_template_draft_and_save_preserve_existing_a1(self):
        template = SolutionTemplate.objects.create(name="核价测试模板", scope="personal", owner=self.editor,
            business_type="product", payload={"items": [self.row()], "name": "核价测试模板"})
        payload = {"name": template.name, "items": [self.row(a1_unit_price=1, cost_price=2)], "_draft_revision": draft_revision(None, template)}
        request = self.request("put", payload)
        result = self.data(solution_template_working_draft(request, template.pk))
        self.assertEqual(result["price_updates"][0]["a1_unit_price"], 50)
        request = self.request("put", {"name": template.name, "payload": payload, "_draft_revision": result["revision"]})
        self.data(solution_templates(request, template.pk))
        template.refresh_from_db()
        self.assertEqual(template.payload["items"][0]["a1_unit_price"], 50)

    def test_unreadable_template_cannot_supply_price_and_authorized_copy_can(self):
        template = SolutionTemplate.objects.create(name="私有模板", scope="personal", owner=self.admin,
            business_type="product", payload={"items": [self.row(a1_unit_price=73)]})
        row = self.row(id="copy", lineage_key=None, snapshot_json={"_scheme_price_source": {
            "template_id": template.pk, "lineage_key": str(self.item.lineage_key)}})
        normalize_payload_prices({"items": [row]}, self.editor)
        self.assertEqual(row["a1_unit_price"], 50)
        template.scope = "company"; template.owner = None; template.save()
        normalize_payload_prices({"items": [row]}, self.editor)
        self.assertEqual(row["a1_unit_price"], 73)

    def test_temporary_product_prices_need_permission_and_other_owners_are_not_sources(self):
        denied = temp_products(self.request("post", {"name": "新产品", "cost_price": 1}))
        self.assertEqual(denied.status_code, 403, denied.content)
        temp = TempProduct.objects.create(name="临时产品", created_by=self.editor, cost_price=51)
        denied = temp_products(self.request("put", {"cost_price": 1}), temp.pk)
        self.assertEqual(denied.status_code, 403, denied.content)
        self.data(temp_products(self.request("put", {"name": "资料可编辑"}), temp.pk))
        row = {"id": "temp", "snapshot_json": {"temp_product_id": temp.pk}, "a1_unit_price": 1}
        normalize_payload_prices({"items": [row]}, self.editor)
        self.assertEqual(row["a1_unit_price"], 51)
        temp.created_by = self.admin; temp.save()
        normalize_payload_prices({"items": [row]}, self.editor)
        self.assertIsNone(row["a1_unit_price"])

    def test_excel_sales_quote_preserved_while_untrusted_cost_is_ignored(self):
        content = workbook_bytes([["无档案测试设备", "NEW-1", 1, 999, 200, 123]])
        request = upload_request(f"/solutions/{self.solution.pk}/import", content,
            admin=False, user_id=self.editor.auth_user_id, _draft_revision="0")
        with patch("maijie_mall_api.crm_source._start_background_crm_sync", return_value=False):
            result = self.data(import_solution(request, self.solution.pk))
        row = result["payload"]["items"][0]
        self.assertIsNone(row["a1_unit_price"])
        self.assertEqual(row["actual_factory_unit_price"], 123)
        self.assertEqual(result["a1_ignored_count"], 1)
        self.assertIsNone(TempProduct.objects.get(pk=row["snapshot_json"]["temp_product_id"]).cost_price)

    def test_revoked_permission_keeps_existing_draft_but_rejects_further_direct_changes(self):
        self.grant()
        self.data(solution_working_draft(self.request("put", self.payload(a1_unit_price=73)), self.solution.pk))
        self.editor.roles.remove(Role.objects.get(code="a1_price_editor"))
        result = self.data(solution_working_draft(self.request("put", self.payload(a1_unit_price=1)), self.solution.pk))
        self.assertEqual(result["price_updates"][0]["a1_unit_price"], 73)
        self.assertEqual(solution_items(self.request("put", {"a1_unit_price": 1}), self.item.pk).status_code, 403)

    def test_unbound_missing_a1_survives_creation_quantity_update_and_version(self):
        result = self.data(solution_items(self.request("post", {
            "solution_id": self.solution.pk, "snapshot_json": {"name": "待核价设备"},
            "actual_factory_unit_price": 123,
        })), 201)
        self.assertIsNone(result["a1_unit_price"])
        result = self.data(solution_items(self.request("put", {"quantity": 3}), result["id"]))
        self.assertIsNone(result["a1_unit_price"])
        payload = self.payload()
        payload["items"] = [result]
        version = self.data(solutions(self.request("post", payload), self.solution.pk, action="versions"), 201)
        self.assertIsNone(version["items"][0]["a1_unit_price"])

    def test_template_zero_a1_is_not_replaced_by_nonzero_legacy_cost(self):
        template = SolutionTemplate.objects.create(name="零核价模板", scope="personal", owner=self.editor,
            business_type="product", payload={"items": [self.row(a1_unit_price=0, cost_price=50)]})
        with patch("maijie_mall_api.views_templates._require_solution_opportunity", return_value=self.opportunity):
            response = solution_templates(self.request("post", {"opportunity_id": self.opportunity.pk}), template.pk, action="instantiate")
        result = self.data(response, 201)
        self.assertEqual(result["items"][0]["a1_unit_price"], 0)

    def test_authorized_temporary_product_a1_is_saved_with_audit(self):
        self.grant()
        result = self.data(temp_products(self.request("post", {"name": "核价产品", "cost_price": 51})), 201)
        self.data(temp_products(self.request("put", {"cost_price": 0}), result["id"]))
        self.assertEqual(TempProduct.objects.get(pk=result["id"]).cost_price, 0)
        logs = AuditLog.objects.filter(object_type="temp_product", object_id=str(result["id"]), action="update_a1")
        self.assertEqual(logs.count(), 2)

    def test_sales_temp_batch_import_ignores_a1_and_preserves_quote(self):
        content = batch_fixtures.TempProductBatchImportTests._workbook_bytes([
            ["批量待核价产品", "参数", "台", "迈杰", 999, 123, None, "A1-TEST"],
        ])
        request = upload_request("/temp-products/batch-import", content, admin=False, user_id=self.editor.auth_user_id)
        result = self.data(temp_product_batch_import(request))
        item = TempProduct.objects.get(name="批量待核价产品")
        self.assertEqual(result["a1_ignored_count"], 1)
        self.assertIsNone(item.cost_price)
        self.assertEqual(item.guide_price, 123)

    def test_local_product_manager_needs_a1_grant_and_updates_are_audited(self):
        self.editor.roles.add(Role.objects.get(code="product_manager"))
        self.assertEqual(discount_products(self.request("post", {"name": "本地折扣产品", "cost_price": 51})).status_code, 403)
        self.grant()
        result = self.data(discount_products(self.request("post", {"name": "本地折扣产品", "cost_price": 51})), 201)
        self.data(discount_products(self.request("put", {"cost_price": 0}), result["id"]))
        self.editor.roles.remove(Role.objects.get(code="a1_price_editor"))
        self.data(discount_products(self.request("put", {"name": "资料修改"}), result["id"]))
        self.assertEqual(discount_products(self.request("put", {"cost_price": 1}), result["id"]).status_code, 403)
        self.assertEqual(AuditLog.objects.filter(object_type="product", object_id=str(result["id"]), action="update_a1").count(), 2)
