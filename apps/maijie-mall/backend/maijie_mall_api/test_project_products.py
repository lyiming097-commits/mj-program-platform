import json
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier, local
from unittest.mock import patch

from django.db import close_old_connections, connection, connections
from django.test import RequestFactory, TestCase, TransactionTestCase, skipUnlessDBFeature
from django.test.utils import CaptureQueriesContext

from .models import AppUser, Category, Opportunity, Product, Role, Solution, SolutionItem
from .views_project_products import project_products


class ProjectProductStatisticsTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = AppUser.objects.create(auth_user_id="product-statistics-user", name="统计人员")
        self.user.roles.add(Role.objects.get(code="salesperson"), Role.objects.get(code="a1_price_editor"))
        self.other = AppUser.objects.create(auth_user_id="product-statistics-other", name="其他人员")
        self.product = Product.objects.create(name="显示屏", model="M1", unit="台", category=Category.objects.create(name="设备"))
        self.project = Opportunity.objects.create(name="甲项目", customer_name="甲客户", owner=self.user, order_type="项目销售")
        self.second = Opportunity.objects.create(name="乙项目", customer_name="乙客户", owner=self.user, order_type="产品销售")
        self.hidden = Opportunity.objects.create(name="保密项目", customer_name="保密客户", owner=self.other,
                                                 source_opportunity_id="crm-private", order_type="产品销售")
        self.solution = self.make_solution(self.project, classroom_configs={"教室A": {"count": 3}})
        self.second_solution = self.make_solution(self.second)
        self.hidden_solution = self.make_solution(self.hidden)
        self.first_item = self.make_item(self.solution, quantity="1.5", classroom_type="教室A")
        self.make_item(self.second_solution, quantity="2")
        self.make_item(self.hidden_solution, quantity="1000")

    def make_solution(self, project, **values):
        return Solution.objects.create(opportunity=project, name="设备方案", is_current=True,
                                       review_status="approved", version_no=1, **values)

    def make_item(self, solution, **values):
        defaults = {"product": self.product, "quantity": Decimal("1"), "actual_factory_unit_price": Decimal("10"),
                    "snapshot_json": {"name": "旧产品名称", "model": "旧型号", "unit": "台"}}
        defaults.update(values)
        return SolutionItem.objects.create(solution=solution, **defaults)

    def load(self, params=None, *, ids=None, platform_admin=False, user=None, expected=200):
        subject = user or self.user
        request = self.factory.get("/api/maijie-mall/project-products", params or {})
        request.auth_user_id, request.auth_user_name = subject.auth_user_id, subject.name
        request.auth_can_use_system_admin = platform_admin
        request.auth_actor_user_id = "platform-admin-actor"
        request.auth_is_proxy = True
        with patch("maijie_mall_api.views_statistics.sync_crm_opportunities", return_value=(ids, False)):
            response = project_products(request)
        self.assertEqual(response.status_code, expected, response.content)
        payload = json.loads(response.content)
        return payload.get("data", payload)

    def test_current_versions_and_quantities_share_consistent_aggregates(self):
        for changes in [{"is_current": False}, {"review_status": "pending"}, {"version_no": 0}, {"is_deleted": True}]:
            solution = self.make_solution(self.project)
            Solution.objects.filter(pk=solution.pk).update(**changes)
            self.make_item(solution, quantity=99)
        details = self.load()
        products = self.load({"view": "products"})
        self.assertEqual(details["total"], 2)
        self.assertEqual(details["summary"], products["summary"])
        self.assertEqual(products["summary"]["project_count"], 2)
        self.assertEqual(products["summary"]["amount"], "65.00")
        row = products["items"][0]
        self.assertEqual(row["name"], "显示屏")
        self.assertEqual(Decimal(row["quantity"]), Decimal("6.5"))
        self.assertEqual(row["project_count"], 2)
        self.assertEqual(sum(Decimal(project["amount"]) for project in row["projects"]), Decimal(row["amount"]))
        self.assertNotIn("cost", json.dumps(details))
        self.assertNotIn('"a0_unit_price"', json.dumps(details))

    def test_detail_kingdee_code_uses_catalog_then_snapshot(self):
        self.product.kingdee_code = "001.023"
        self.product.save(update_fields=["kingdee_code"])
        self.first_item.snapshot_json["kingdee_code"] = "OLD"
        self.first_item.save(update_fields=["snapshot_json"])
        temp = self.make_item(self.solution, product=None, snapshot_json={"name": "临时屏", "kingdee_code": "009.120"})
        missing = self.make_item(self.solution, product=None, snapshot_json={"name": "未匹配屏"})
        codes = {row["id"]: row["kingdee_code"] for row in self.load({"projects": self.project.id})["items"]}
        self.assertEqual(codes, {self.first_item.pk: "001.023", temp.pk: "009.120", missing.pk: ""})
        self.assertEqual(self.row_request(self.first_item.pk)["kingdee_code"], "001.023")

    def test_stage_reads_current_project_without_replacing_project_status(self):
        Opportunity.objects.filter(pk=self.project.pk).update(stage="方案渗透", crm_status=Opportunity.CRM_STATUS_FAILED)
        Opportunity.objects.filter(pk=self.second.pk).update(stage="contract_signed")
        self.make_item(self.solution)
        data = self.load()
        rows = [row for row in data["items"] if row["project_id"] == self.project.pk]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row["stage"] == "方案渗透" and row["stage_label"] == "方案渗透" for row in rows))
        self.assertTrue(all(row["status"] == "失败/放弃" for row in rows))
        second = next(row for row in data["items"] if row["project_id"] == self.second.pk)
        self.assertEqual(second["stage_label"], "合同签订")
        for stage, label in [("自定义阶段", "自定义阶段"), ("", "未设置"), ("contract_review", "项目待审"),
                             ("project_review", "项目待审"), ("project_signed", "项目签订")]:
            with self.subTest(stage=stage):
                Opportunity.objects.filter(pk=self.project.pk).update(stage=stage)
                refreshed = self.load({"projects": self.project.id})
                self.assertTrue(all(row["stage"] == stage and row["stage_label"] == label for row in refreshed["items"]))

    def test_stage_multiselect_filters_all_rows_totals_and_product_sources(self):
        Opportunity.objects.filter(pk=self.project.pk).update(stage="方案渗透")
        Opportunity.objects.filter(pk=self.second.pk).update(stage="contract_signed")
        Opportunity.objects.filter(pk=self.hidden.pk).update(stage="保密阶段")
        for _ in range(27):
            self.make_item(self.solution, quantity="1", classroom_type="教室A")
        all_stages = self.load({"stages": "方案渗透,合同签订", "page_size": 1, "page": 2})
        self.assertTrue(all_stages["stage_filtering"])
        self.assertEqual(all_stages["total"], 29)
        self.assertEqual(all_stages["summary"]["amount"], "875.00")
        self.assertEqual(len(all_stages["items"]), 1)
        options = all_stages["options"]["stages"]
        self.assertEqual({row["value"] for row in options}, {"方案渗透", "合同签订"})
        self.assertNotIn("保密阶段", json.dumps(all_stages, ensure_ascii=False))
        selected = self.load({"stages": "合同签订"})
        self.assertEqual(selected["summary"]["amount"], "20.00")
        self.assertEqual(selected["options"]["stages"], options)
        grouped = self.load({"view": "products", "stages": "合同签订"})
        self.assertEqual(grouped["summary"], selected["summary"])
        self.assertEqual([row["id"] for row in grouped["items"][0]["projects"]], [self.second.pk])
        sources = self.load({"product_key": grouped["items"][0]["key"], "stages": "合同签订"})
        self.assertEqual([row["project_id"] for row in sources["items"]], [self.second.pk])
        for params in [{"stages": "方案渗透", "projects": self.second.id}, {"stages": "保密阶段"}]:
            empty = self.load(params)
            self.assertEqual(empty["total"], 0)
            self.assertEqual(empty["summary"]["amount"], "0")

    def test_stage_options_merge_legacy_aliases_and_include_unset_and_custom_stages(self):
        Opportunity.objects.filter(pk=self.project.pk).update(stage="contract_review")
        Opportunity.objects.filter(pk=self.second.pk).update(stage="project_review")
        data = self.load({"stages": "项目待审"})
        self.assertEqual(data["total"], 2)
        self.assertEqual(data["options"]["stages"], [{"value": "项目待审", "label": "项目待审"}])
        for stage, label in [("", "未设置"), ("自定义阶段", "自定义阶段")]:
            Opportunity.objects.filter(pk=self.project.pk).update(stage=stage)
            self.assertEqual(self.load({"stages": label})["items"][0]["project_id"], self.project.pk)

    def test_all_current_repositories_and_solution_filter(self):
        alternative = self.make_solution(self.project)
        self.make_item(alternative, quantity=3)
        self.assertEqual(self.load()["summary"]["solution_count"], 3)
        data = self.load({"solutions": alternative.id})
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["solution_id"], alternative.id)

    def test_project_filter_recomputes_totals_and_product_drilldown(self):
        row = self.load({"view": "products", "projects": self.project.id})["items"][0]
        self.assertEqual(row["amount"], "45.00")
        self.assertEqual(row["project_count"], 1)
        details = self.load({"product_key": row["key"], "projects": self.project.id})
        self.assertEqual(details["total"], 1)
        self.assertEqual(details["items"][0]["classroom_count"], 3)
        self.assertEqual(details["items"][0]["amount"], row["amount"])

    def test_unauthorized_project_never_leaks_through_options_or_tampered_filters(self):
        data = self.load()
        self.assertNotIn("保密", json.dumps(data, ensure_ascii=False))
        for params in [{"projects": self.hidden.id}, {"solutions": self.hidden_solution.id}]:
            self.assertEqual(self.load(params)["total"], 0)

    def test_crm_snapshot_scope_applies_to_mall_admin_and_proxy_subject(self):
        self.user.roles.add(Role.objects.get(code="admin"))
        self.assertEqual(self.load(ids=[])["summary"]["project_count"], 0)
        self.assertEqual(self.load(ids=[self.project.id])["summary"]["project_count"], 1)
        self.assertEqual(self.load(ids=[], platform_admin=True)["summary"]["project_count"], 3)

    def test_local_owner_creator_participant_visibility(self):
        self.hidden.source_opportunity_id = None
        self.hidden.created_by = self.other
        self.hidden.participants = [self.user.auth_user_id]
        self.hidden.save()
        self.assertEqual(self.load(ids=[])["summary"]["project_count"], 1)

    def test_endpoint_rejects_missing_menu_permission_and_anonymous(self):
        self.load(user=self.other, expected=403)
        request = self.factory.get("/api/maijie-mall/project-products")
        self.assertEqual(project_products(request).status_code, 401)

    def test_same_name_different_product_and_configurations_do_not_merge(self):
        another = Product.objects.create(name=self.product.name, model=self.product.model, unit="台", category=self.product.category)
        self.make_item(self.second_solution, product=another)
        self.make_item(self.second_solution, snapshot_json={"option_selection": [{"product_id": 5}]})
        self.make_item(self.second_solution, snapshot_json={"quote_customization": {"enabled": True, "content": "定制尺寸"}})
        self.assertEqual(self.load({"view": "products"})["total"], 4)

    def test_temporary_and_unmatched_products_keep_identity(self):
        for solution in (self.solution, self.second_solution):
            self.make_item(solution, product=None, snapshot_json={"name": "临时屏", "model": "X", "temp_product_id": 42})
            self.make_item(solution, product=None, snapshot_json={"name": "未匹配屏", "model": "X"})
        data = self.load({"view": "products"})
        self.assertEqual(data["total"], 4)
        self.assertEqual(len([row for row in data["items"] if row["source"] == "temp"]), 1)
        self.assertEqual(len([row for row in data["items"] if row["source"] == "unmatched"]), 2)

    def test_same_configuration_ignores_option_prices_order_and_quantity_format(self):
        for index, solution in enumerate((self.solution, self.second_solution)):
            options = [{"archive_product_id": 51, "unit_price": index * 20, "quantity": "1.0" if index else 1},
                       {"archive_product_id": 52, "unit_price": index * 40}]
            self.make_item(solution, snapshot_json={"option_selection": [{"key": "options", "products": options if index else options[::-1]}]})
        data = self.load({"view": "products"})
        self.assertEqual(data["total"], 2)
        self.assertTrue(all(row["project_count"] == 2 for row in data["items"]))

    def test_custom_dimensions_and_legacy_customization_remain_distinct(self):
        for width in (1200, 1600):
            self.make_item(self.second_solution, snapshot_json={
                "name": "同名定制产品", "model": "CUSTOM", "custom_option_product": True,
                "custom_option_inputs": {"width": width},
            })
        for content in ("红色面板", "蓝色面板"):
            self.make_item(self.second_solution, snapshot_json={"customization": {"enabled": True, "content": content}})
        self.assertEqual(self.load({"view": "products"})["total"], 5)

    def test_retained_metadata_and_import_price_zero(self):
        self.make_item(self.second_solution, actual_factory_unit_price=None, dealer_unit_price=99,
                       snapshot_json={"name": "保留名称", "model": "手填型号", "unit": "套", "import_source": "excel",
                                      "manual_match_resolution": {"retained_fields": ["name", "model", "unit"]}})
        row = self.load({"q": "手填型号"})["items"][0]
        self.assertEqual(row["name"], "保留名称")
        self.assertEqual(row["amount"], "0.00")
        self.assertEqual(row["unit"], "套")
        self.first_item.actual_factory_unit_price = 0
        self.first_item.dealer_unit_price = 100
        self.first_item.save()
        self.assertEqual(self.load({"projects": self.project.id})["summary"]["amount"], "0.00")

    def test_non_product_import_placeholder_is_excluded(self):
        self.make_item(self.solution, product=None, snapshot_json={"name": "项目", "operation_statistics_import": {"id": "total"}}, quantity=100)
        self.assertEqual(self.load()["total"], 2)

    def test_filters_status_owner_keyword_and_validation(self):
        self.second.presales_completed = True
        self.second.save()
        self.assertEqual(self.load({"status": "completed"})["summary"]["project_count"], 1)
        self.assertEqual(self.load({"owner": self.user.id, "q": "m1"})["total"], 2)
        self.assertEqual(self.load({"q": "无匹配"})["total"], 0)
        for params in [{"page": "x"}, {"page_size": 101}, {"projects": "1,no"}, {"view": "bad"}, {"status": "bad"}]:
            self.load(params, expected=422)

    def test_pagination_is_stable_and_summary_is_not_page_subtotal(self):
        first = self.load({"page_size": 1})
        second = self.load({"page_size": 1, "page": 2})
        self.assertEqual(first["total"], 2)
        self.assertNotEqual(first["items"][0]["id"], second["items"][0]["id"])
        self.assertEqual(first["summary"], second["summary"])

    def test_queries_do_not_grow_per_item_or_solution(self):
        # Warm only the user/role assignment setup, not the statistics themselves.
        self.load()
        with CaptureQueriesContext(connection) as baseline:
            self.load()
        for _ in range(30):
            self.make_item(self.make_solution(self.project))
        with CaptureQueriesContext(connection) as expanded:
            data = self.load({"view": "products"})
        self.assertEqual(data["summary"]["line_count"], 32)
        self.assertLessEqual(len(expanded), len(baseline) + 1)

    def test_large_dataset_returns_only_page_rows_without_snapshot_payloads(self):
        SolutionItem.objects.bulk_create([
            SolutionItem(solution=self.second_solution, product=self.product, quantity=1,
                         actual_factory_unit_price=10,
                         snapshot_json={"name": "旧产品名称", "unused_archive_payload": "x" * 2048})
            for _ in range(2000)
        ])
        data = self.load({"page": 20})
        self.assertEqual(data["total"], 2002)
        self.assertEqual(len(data["items"]), 25)
        self.assertEqual(data["summary"]["amount"], "20065.00")
        serialized = json.dumps(data)
        self.assertNotIn("unused_archive_payload", serialized)
        self.assertLess(len(serialized), 35000)

    def row_request(self, item_id, changes=None, revision=None, *, user=None, platform_admin=False, expected=200):
        from .views_project_products import project_product_item
        subject = user or self.user
        payload = {"revision": revision, "changes": changes}
        request = (self.factory.get(f"/api/maijie-mall/project-products/items/{item_id}") if changes is None else
                   self.factory.patch(f"/api/maijie-mall/project-products/items/{item_id}", data=json.dumps(payload), content_type="application/json"))
        request.auth_user_id, request.auth_user_name = subject.auth_user_id, subject.name
        request.auth_can_use_system_admin = platform_admin
        request.auth_actor_user_id, request.auth_actor_name, request.auth_is_proxy = "operator-123", "代理操作人", True
        with patch("maijie_mall_api.views_statistics.sync_crm_opportunities", return_value=(None, False)):
            response = project_product_item(request, item_id)
        self.assertEqual(response.status_code, expected, response.content)
        payload = json.loads(response.content)
        return payload.get("data", payload)

    def test_price_missing_zero_and_private_field_filters(self):
        self.first_item.actual_factory_unit_price = None
        self.first_item.snapshot_json = {"name": "缺价测试", "import_source": "excel"}
        self.first_item.save()
        self.product.a0_price, self.product.bom_price = Decimal("0"), Decimal("42")
        self.product.save()
        row = self.row_request(self.first_item.pk, platform_admin=True)
        self.assertIsNone(row["quote_unit_price"])
        self.assertIsNone(row["a1_unit_price"])
        self.assertEqual(row["a0_unit_price"], "0.00")
        self.assertEqual(row["bom_unit_price"], "42.00")
        self.assertEqual(set(row["missing_prices"]), {"quote_unit_price", "a1_unit_price"})
        self.assertEqual(self.load({"quote_unit_price": "missing"})["total"], 1)
        self.assertEqual(self.load({"a0_unit_price": "zero"}, platform_admin=True)["total"], 3)
        self.assertEqual(self.load({"a0_unit_price": "missing"}, expected=403)["code"], "PRICE_FIELD_FORBIDDEN")
        ordinary = self.row_request(self.first_item.pk)
        self.assertNotIn("a0_unit_price", ordinary)
        self.assertNotIn("bom_unit_price", ordinary)
        self.assertNotIn("a0_unit_price", ordinary["editable_fields"])
        self.row_request(self.first_item.pk, {"a0_unit_price": "20"}, ordinary["revision"], expected=403)

    def test_row_save_updates_original_totals_and_only_submitted_inputs(self):
        from .models import AuditLog
        neighbor = self.make_item(self.solution, actual_factory_unit_price=None, dealer_unit_price=None, unit_price=None,
                                  a1_unit_price=None, classroom_type="教室A")
        neighbor_time = neighbor.updated_at
        version_time = self.solution.updated_at
        version_count = Solution.objects.count()
        row = self.row_request(self.first_item.pk, platform_admin=True)
        updated = self.row_request(self.first_item.pk, {"quote_unit_price": "50.00", "a1_unit_price": "20.00",
                                   "a0_unit_price": "0", "bom_unit_price": "10", "item_quantity": "2.5", "remark": "财务补录"},
                                   row["revision"], platform_admin=True)
        self.assertNotEqual(row["revision"], updated["revision"])
        self.assertEqual(updated["amount"], "375.00")
        self.assertEqual(updated["a0_unit_price"], "0.00")
        self.first_item.refresh_from_db()
        self.assertEqual(self.first_item.actual_factory_unit_price, Decimal("50"))
        self.assertEqual(self.first_item.remark, "财务补录")
        self.assertEqual(self.first_item.quantity, Decimal("2.5"))
        neighbor.refresh_from_db()
        self.assertIsNone(neighbor.a1_unit_price)
        self.assertIsNone(neighbor.dealer_unit_price)
        self.assertIsNone(neighbor.actual_factory_unit_price)
        self.assertEqual(neighbor.updated_at, neighbor_time)
        self.solution.refresh_from_db()
        self.project.refresh_from_db()
        self.assertEqual(self.solution.updated_at, version_time)
        self.assertEqual(self.solution.a1_total, Decimal("150"))
        self.assertEqual(self.project.solution_amount, Decimal("375"))
        self.assertEqual(Solution.objects.count(), version_count)
        self.product.refresh_from_db()
        self.assertIsNone(self.product.a0_price)
        log = AuditLog.objects.get(action="complete_project_product_row")
        self.assertEqual(log.operator_id, self.user.id)
        self.assertEqual(log.after_json["actor"]["user_id"], "operator-123")
        self.assertEqual(log.before_json["actual_factory_unit_price"], "10.00")
        self.assertEqual(log.after_json["actual_factory_unit_price"], "50.00")

    def test_row_conflicts_and_replay_cannot_overwrite(self):
        row = self.row_request(self.first_item.pk)
        self.row_request(self.first_item.pk, {"a1_unit_price": "7"}, row["revision"])
        conflict = self.row_request(self.first_item.pk, {"a1_unit_price": "8"}, row["revision"], expected=409)
        self.assertEqual(conflict["code"], "PROJECT_PRODUCT_ROW_CHANGED")
        self.first_item.refresh_from_db()
        self.assertEqual(self.first_item.a1_unit_price, Decimal("7"))
        fresh = self.row_request(self.first_item.pk)
        self.row_request(self.first_item.pk, {"a1_unit_price": "7"}, fresh["revision"])
        from .models import AuditLog
        self.assertEqual(AuditLog.objects.filter(action="complete_project_product_row").count(), 1)

    def test_single_row_permissions_and_field_validation(self):
        from .models import Permission
        read_role = Role.objects.create(code="statistics_readonly", name="统计只读")
        read_role.permissions.add(Permission.objects.get(code="opportunity.menu"))
        self.other.roles.add(read_role)
        self.project.participants = [self.other.auth_user_id]
        self.project.save()
        readonly = self.row_request(self.first_item.pk, user=self.other)
        self.assertEqual(readonly["editable_fields"], [])
        self.row_request(self.first_item.pk, {"a1_unit_price": "1"}, readonly["revision"], user=self.other, expected=403)
        self.row_request(self.hidden_solution.items.get().pk, expected=404)
        row = self.row_request(self.first_item.pk)
        for changes in ({"a1_unit_price": "NaN"}, {"quote_unit_price": "-1"}, {"quote_unit_price": "1.001"},
                        {"quote_unit_price": "10000000000"}, {"quote_unit_price": True}, {"item_quantity": "1.0001"},
                        {"item_quantity": ""}, {"remark": "x" * 2001}, {"product_id": self.product.id}, {"snapshot_json": {}}):
            self.row_request(self.first_item.pk, changes, row["revision"], expected=422)

    def test_sales_without_a1_grant_can_quote_but_cannot_change_a1(self):
        self.user.roles.remove(Role.objects.get(code="a1_price_editor"))
        row = self.row_request(self.first_item.pk)
        self.assertNotIn("a1_unit_price", row["editable_fields"])
        self.row_request(self.first_item.pk, {"a1_unit_price": "1"}, row["revision"], expected=403)
        self.row_request(self.first_item.pk, {"quote_unit_price": "50"}, row["revision"])

    def test_anomaly_notes_and_private_drafts_survive_price_correction(self):
        from .models import SolutionAnomalyReview, SolutionWorkingDraft
        from .solution_anomalies import content_revision
        notes = {key: {"content": key, "userId": "original", "userName": "原审核人", "writtenAt": "2026-11-01"}
                 for key in ("sales_manager", "sales_supervisor", "business", "finance")}
        review = SolutionAnomalyReview.objects.create(solution=self.solution, content_revision=content_revision(self.solution),
                reason="四方意见", role_notes=notes, anomaly_snapshot=[], reviewer_user_id="original", reviewer_name="原审核人")
        private = SolutionWorkingDraft.objects.create(solution=self.solution, user=self.other, payload={"items": [{"name": "私人草稿"}]})
        row = self.row_request(self.first_item.pk)
        self.row_request(self.first_item.pk, {"a1_unit_price": "3"}, row["revision"])
        review.refresh_from_db(); private.refresh_from_db()
        self.assertEqual(review.role_notes, notes)
        self.assertIsNotNone(review.invalidated_at)
        self.assertEqual(private.payload, {"items": [{"name": "私人草稿"}]})

    def test_price_save_rolls_back_with_audit_failure_or_total_overflow(self):
        row = self.row_request(self.first_item.pk)
        with patch("maijie_mall_api.views_project_products.audit", side_effect=RuntimeError("isolated audit failure")):
            self.row_request(self.first_item.pk, {"a1_unit_price": "1"}, row["revision"], expected=500)
        self.first_item.refresh_from_db()
        self.assertIsNone(self.first_item.a1_unit_price)
        self.row_request(self.first_item.pk, {"quote_unit_price": "9999999999.99", "item_quantity": "99999999999.999"}, row["revision"], expected=422)
        self.first_item.refresh_from_db()
        self.assertEqual(self.first_item.actual_factory_unit_price, Decimal("10"))

    def test_different_project_prices_are_retained_and_rows_are_pageable(self):
        self.second_solution.items.update(actual_factory_unit_price=Decimal("12"))
        grouped = self.load({"view": "products"})["items"][0]
        self.assertEqual(grouped["price_ranges"]["quote_unit_price"]["values"], ["10.00", "12.00"])
        self.assertEqual(grouped["price_ranges"]["quote_unit_price"]["distinct_count"], 2)
        self.assertEqual(grouped["missing_count"], 2)
        sources = self.load({"product_key": grouped["key"], "page_size": 1, "page": 2})
        self.assertEqual(sources["total"], 2)
        self.assertEqual(len(sources["items"]), 1)
        self.assertIn("revision", sources["items"][0])
        searched = self.load({"product_key": grouped["key"], "project_q": "乙"})
        self.assertEqual(searched["total"], 1)
        self.assertEqual(searched["items"][0]["project_id"], self.second.id)

    def test_draft_without_current_is_visible_only_with_existing_source_access(self):
        own = Solution.objects.create(opportunity=self.project, name="自己的未发布方案", version_no=0, review_status="draft", created_by=self.user)
        own_item = self.make_item(own)
        private = Solution.objects.create(opportunity=self.project, name="别人的私人方案", version_no=0, review_status="draft", created_by=self.other)
        self.make_item(private)
        self.assertEqual(self.load()["total"], 3)
        self.assertNotIn("别人的私人方案", json.dumps(self.load(platform_admin=True), ensure_ascii=False))
        self.assertTrue(self.row_request(own_item.pk)["editable_fields"])
        Solution.objects.filter(pk=own.pk).update(version_no=1, review_status="pending")
        row = self.row_request(own_item.pk)
        self.assertFalse(row["editable_fields"])
        self.row_request(own_item.pk, {"a1_unit_price": "4"}, row["revision"], expected=409)

    def test_older_full_editor_payload_cannot_overwrite_row_completion(self):
        from .project_product_prices import assert_product_rows_current
        from .api_utils import ApiError
        from .views_sales import solutions, solution_working_draft
        old = {"id": self.first_item.pk, "lineage_key": str(self.first_item.lineage_key), "product_id": self.product.pk,
               "snapshot_json": self.first_item.snapshot_json, "quantity": "1.5", "actual_factory_unit_price": "10"}
        row = self.row_request(self.first_item.pk)
        self.row_request(self.first_item.pk, {"a1_unit_price": "6"}, row["revision"])
        with self.assertRaises(ApiError) as error:
            assert_product_rows_current(self.solution, [old])
        self.assertEqual(error.exception.code, "PROJECT_PRODUCT_ROW_CHANGED")
        for view, method, payload, kwargs in (
            (solutions, "post", {"items": [old], "change_description": "旧草稿发版"}, {"action": "versions"}),
            (solution_working_draft, "put", {"items": [old]}, {}),
        ):
            request = getattr(self.factory, method)("/solutions/test", data=json.dumps(payload), content_type="application/json")
            request.auth_user_id, request.auth_user_name, request.auth_can_use_system_admin = self.user.auth_user_id, self.user.name, True
            response = view(request, solution_id=self.solution.pk, **kwargs)
            self.assertEqual(response.status_code, 409, response.content)
            self.assertEqual(json.loads(response.content)["code"], "PROJECT_PRODUCT_ROW_CHANGED")
        self.first_item.refresh_from_db()
        fresh = {**old, "snapshot_json": self.first_item.snapshot_json}
        assert_product_rows_current(self.solution, [fresh])

    def test_current_version_corrections_protect_drafts_based_on_history(self):
        from .project_product_prices import assert_product_rows_current
        from .api_utils import ApiError
        self.solution.is_current = False
        self.solution.save(update_fields=["is_current"])
        current = Solution.objects.create(opportunity=self.project, name="新版本", repository_id=self.solution.repository_id,
                                          version_no=2, is_current=True, review_status="approved")
        item = self.make_item(current, lineage_key=self.first_item.lineage_key)
        row = self.row_request(item.pk)
        self.row_request(item.pk, {"a1_unit_price": "9"}, row["revision"])
        with self.assertRaises(ApiError):
            assert_product_rows_current(self.solution, [{"lineage_key": str(self.first_item.lineage_key), "snapshot_json": {}}])

    def test_statistics_cache_generation_changes_only_after_commit(self):
        from django.core.cache import cache
        key = "maijie-mall:statistics-fees-generation"
        cache.set(key, "before-correction")
        row = self.row_request(self.first_item.pk)
        with self.captureOnCommitCallbacks(execute=True):
            self.row_request(self.first_item.pk, {"a1_unit_price": "5"}, row["revision"])
            self.assertEqual(cache.get(key), "before-correction")
        self.assertNotEqual(cache.get(key), "before-correction")
        cache.delete(key)


class ConcurrentProjectProductRowsTests(TransactionTestCase):
    def setUp(self):
        self.user = AppUser.objects.create(auth_user_id="row-concurrency", name="行补录并发测试")
        self.project = Opportunity.objects.create(name="隔离并发项目", customer_name="测试", owner=self.user, order_type="产品销售")
        self.product = Product.objects.create(name="并发测试产品", category=Category.objects.create(name="设备"))
        self.solution = Solution.objects.create(opportunity=self.project, name="方案", version_no=1, review_status="approved", is_current=True)
        self.item = SolutionItem.objects.create(solution=self.solution, product=self.product, quantity=1,
                                               actual_factory_unit_price=100, a1_unit_price=50, snapshot_json={"name": "并发测试产品"})
        self.item.refresh_from_db()
        from .project_product_prices import row_revision
        self.revision = row_revision(self.item, self.solution)

    def request(self, method, payload):
        request = getattr(RequestFactory(), method)("/isolated-row-edit", data=json.dumps(payload), content_type="application/json")
        request.auth_user_id, request.auth_user_name = self.user.auth_user_id, self.user.name
        request.auth_can_use_system_admin = True
        return request

    def race(self, jobs):
        from .solution_public_fees import lock_repository
        barrier = Barrier(len(jobs))
        thread_state = local()

        def lock(*args, **kwargs):
            if not getattr(thread_state, "arrived", False):
                thread_state.arrived = True
                barrier.wait(timeout=10)
            return lock_repository(*args, **kwargs)

        def run(job):
            close_old_connections()
            try:
                return job()
            finally:
                connections.close_all()

        with patch("maijie_mall_api.solution_public_fees.lock_repository", side_effect=lock), patch(
            "maijie_mall_api.views_statistics.sync_crm_opportunities", return_value=(None, False),
        ):
            with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
                return list(pool.map(run, jobs))

    def save(self, value, item=None, revision=None):
        from .views_project_products import project_product_item
        return project_product_item(self.request("patch", {"revision": revision or self.revision,
                                    "changes": {"a1_unit_price": value}}), (item or self.item).pk).status_code

    @skipUnlessDBFeature("has_select_for_update")
    def test_same_row_has_one_winner_and_one_conflict(self):
        statuses = self.race([lambda: self.save("60"), lambda: self.save("70")])
        self.assertCountEqual(statuses, [200, 409])
        self.item.refresh_from_db()
        self.assertIn(self.item.a1_unit_price, [Decimal("60"), Decimal("70")])
        from .models import AuditLog
        self.assertEqual(AuditLog.objects.filter(action="complete_project_product_row").count(), 1)

    @skipUnlessDBFeature("has_select_for_update")
    def test_different_rows_both_save_and_totals_include_both(self):
        from .project_product_prices import row_revision
        second = SolutionItem.objects.create(solution=self.solution, product=self.product, quantity=1,
                                             actual_factory_unit_price=100, a1_unit_price=40)
        second.refresh_from_db()
        revision = row_revision(second, self.solution)
        statuses = self.race([lambda: self.save("60"), lambda: self.save("70", second, revision)])
        self.assertCountEqual(statuses, [200, 200])
        self.solution.refresh_from_db()
        self.assertEqual(self.solution.a1_total, Decimal("130"))
        self.assertEqual(self.solution.total_amount, Decimal("200"))

    @skipUnlessDBFeature("has_select_for_update")
    def test_new_version_and_row_edit_cannot_overwrite_each_other(self):
        from .views_sales import solutions
        old_row = {"id": self.item.pk, "lineage_key": str(self.item.lineage_key), "product_id": self.product.pk,
                   "snapshot_json": self.item.snapshot_json, "quantity": "1", "actual_factory_unit_price": "100", "a1_unit_price": "50"}

        def version():
            response = solutions(self.request("post", {"items": [old_row], "change_description": "并发新版本"}),
                                 solution_id=self.solution.pk, action="versions")
            return 200 if response.status_code == 201 else response.status_code

        statuses = self.race([lambda: self.save("60"), version])
        self.assertCountEqual(statuses, [200, 409])
        current = Solution.objects.get(repository_id=self.solution.repository_id, is_current=True)
        self.assertEqual(current.items.get().a1_unit_price, Decimal("60") if statuses[0] == 200 else Decimal("50"))
