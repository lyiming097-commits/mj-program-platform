import io
import json
from decimal import Decimal
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from openpyxl import load_workbook

from .models import AppUser, Opportunity, Role, Solution, SolutionAnomalyReview, SolutionWorkingDraft
from .solution_public_fees import opportunity_auxiliary_fees, public_fee_state, solution_auxiliary_fees
from . import test_manual_auxiliary_fees as manual_fee_tests
from .views_internal import _crm_amount_output, _current_solution_amount_breakdowns
from .views_sales import _normalize_auxiliary_fees, _recalculate, export_solution, import_solution, solution_working_draft, solutions
from .views_statistics import _statistics_cache_key


class PublicAuxiliaryFeesTests(TestCase):
    request = manual_fee_tests.ManualAuxiliaryFeesTests.request

    def setUp(self):
        manual_fee_tests.ManualAuxiliaryFeesTests.setUp(self)
        _recalculate(self.solution)
        self.peer = AppUser.objects.create(auth_user_id="fee-peer", name="协作用户")
        self.opportunity.participants = [self.peer.auth_user_id]
        self.opportunity.save(update_fields=["participants"])
        self.sync_patch = patch("maijie_mall_api.views_sales.sync_crm_opportunities", return_value=([], False))
        self.sync_patch.start()
        self.addCleanup(self.sync_patch.stop)

    def fee_request(self, method="put", fees=None, revision=0, user=None, admin=True):
        request = self.request(method, "/auxiliary-fees", {
            "auxiliary_fees": self.fees if fees is None else fees, "revision": revision,
        })
        if user:
            request.auth_user_id = user.auth_user_id
            request.auth_user_name = user.name
        request.auth_can_use_system_admin = admin
        return request

    def save_fees(self, fees=None, revision=0):
        response = solution_auxiliary_fees(self.fee_request(fees=fees, revision=revision), self.solution.id)
        self.assertEqual(response.status_code, 200, response.content)
        return json.loads(response.content)["data"]

    def test_unmatched_workspace_shares_only_fees_without_a_new_version(self):
        self.solution.version_no = 0
        self.solution.is_current = False
        self.solution.review_status = "draft"
        self.solution.save()
        self.rows[0].snapshot_json["import_unmatched"] = True
        self.rows[0].save()
        row_snapshot = list(self.solution.items.values())
        state = self.save_fees()
        self.assertEqual(state["revision"], 1)
        self.assertEqual(Solution.objects.count(), 1)
        self.assertEqual(list(self.solution.items.values()), row_snapshot)
        response = solution_auxiliary_fees(self.fee_request("get", user=self.peer, admin=False), self.solution.id)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(json.loads(response.content)["data"]["auxiliary_fees"], state["auxiliary_fees"])
        response = solutions(self.fee_request("get", user=self.peer), self.solution.id)
        self.assertEqual(response.status_code, 404)  # V0 products remain private even to an administrator.
        response = opportunity_auxiliary_fees(self.fee_request("get", user=self.peer, admin=False), self.opportunity.id)
        records = json.loads(response.content)["data"]
        self.assertEqual(records[0]["auxiliary_fees"], state["auxiliary_fees"])
        self.assertNotIn("items", records[0])
        self.opportunity.refresh_from_db()
        output = _crm_amount_output("fee-only", [self.opportunity], _current_solution_amount_breakdowns([self.opportunity.id]))
        self.assertFalse(output["breakdownComplete"])
        self.assertEqual(output["auxiliaryFeeTotal"], 100.3)
        self.assertIsNone(output["expectedOrderTotal"])

    def test_project_scope_and_edit_permission_are_independent(self):
        response = solution_auxiliary_fees(self.fee_request(user=self.peer, admin=False), self.solution.id)
        self.assertEqual(response.status_code, 403)
        stranger = AppUser.objects.create(auth_user_id="fee-stranger", name="无权用户")
        response = solution_auxiliary_fees(self.fee_request("get", user=stranger, admin=False), self.solution.id)
        self.assertEqual(response.status_code, 404)
        response = opportunity_auxiliary_fees(self.fee_request("get", user=stranger, admin=False), self.opportunity.id)
        self.assertEqual(response.status_code, 404)
        Role.objects.get(code="salesperson").users.add(self.peer)
        response = solution_auxiliary_fees(self.fee_request(user=self.peer, admin=False), self.solution.id)
        self.assertEqual(response.status_code, 200, response.content)

    def test_stale_revision_and_invalid_input_do_not_change_public_fees(self):
        state = self.save_fees()
        new_fees = {"mode": "manual", "items": [{"key": "freight", "amount": 999}]}
        response = solution_auxiliary_fees(self.fee_request(fees=new_fees), self.solution.id)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(json.loads(response.content)["code"], "AUXILIARY_FEES_CONFLICT")
        for value in (-1, "NaN", "Infinity", "abc", "1000000000000"):
            with self.subTest(value=value):
                invalid = {"mode": "manual", "items": [{"key": "freight", "amount": value}]}
                response = solution_auxiliary_fees(self.fee_request(fees=invalid, revision=1), self.solution.id)
                self.assertEqual(response.status_code, 422, response.content)
                self.assertEqual(public_fee_state(self.solution), state)

    def test_new_version_uses_public_fees_instead_of_stale_payload(self):
        self.save_fees()
        response = solutions(self.request("post", "/versions", {
            "items": [{"quantity": 2, "a1_unit_price": 10, "actual_factory_unit_price": 100,
                       "snapshot_json": {"name": "已匹配设备"}}],
            "change_description": "已完成匹配", "auxiliary_fees": {"mode": "manual", "items": []},
        }), self.solution.id, action="versions")
        self.assertEqual(response.status_code, 201, response.content)
        new = Solution.objects.get(pk=json.loads(response.content)["data"]["id"])
        self.assertEqual(new.auxiliary_fees, _normalize_auxiliary_fees(self.fees))
        self.assertEqual(new.total_cost, Decimal("120.30"))
        self.assertEqual(public_fee_state(new)["revision"], 1)

    def test_private_draft_cannot_roll_back_shared_fees(self):
        self.save_fees()
        response = solution_working_draft(self.request("put", "/working-draft", {
            "items": [], "auxiliaryFees": {"mode": "manual", "items": []},
        }), self.solution.id)
        self.assertEqual(response.status_code, 200, response.content)
        draft = SolutionWorkingDraft.objects.get(solution=self.solution, user=self.owner)
        self.assertNotIn("auxiliaryFees", draft.payload)
        self.assertEqual(public_fee_state(self.solution)["auxiliary_fees"], _normalize_auxiliary_fees(self.fees))

    def test_target_fees_survive_version_and_draft_without_affecting_actual_fees(self):
        self.opportunity.order_type = "项目销售"
        self.opportunity.save(update_fields=["order_type"])
        targets = {"salesperson": {"margin": 20, "auxiliary_amount": "40.50"},
                   "dealer": {"margin": 10}, "budget": {"amount": 1000}}
        response = solutions(self.request("post", "/versions", {
            "items": [{"quantity": 2, "a1_unit_price": 10, "actual_factory_unit_price": 100,
                       "snapshot_json": {"name": "已匹配设备"}}],
            "change_description": "独立报价目标", "quote_targets": targets,
        }), self.solution.id, action="versions")
        self.assertEqual(response.status_code, 201, response.content)
        saved_id = json.loads(response.content)["data"]["id"]
        saved = Solution.objects.get(pk=saved_id)
        self.assertEqual(saved.quote_targets["salesperson"]["auxiliary_amount"], 40.5)
        original_targets = saved.quote_targets.copy()

        self.save_fees({"mode": "manual", "items": [{"key": "freight", "amount": 11111}]})
        saved.refresh_from_db()
        self.assertEqual(saved.quote_targets, original_targets)
        self.assertEqual(saved.total_cost, Decimal("11131.00"))
        response = solutions(self.request("get", "/solution"), saved_id)
        self.assertEqual(response.status_code, 200, response.content)
        detail = json.loads(response.content)["data"]
        self.assertEqual(detail["quote_targets"]["salesperson"]["auxiliary_amount"], 40.5)
        self.assertEqual(detail["public_auxiliary_fees"]["auxiliary_fees"]["items"][0]["amount"], 11111)

        targets["salesperson"]["auxiliary_amount"] = 60.2
        response = solution_working_draft(self.request("put", "/working-draft", {
            "quoteTargets": targets, "items": [],
        }), saved_id)
        self.assertEqual(response.status_code, 200, response.content)
        response = solution_working_draft(self.request("get", "/working-draft"), saved_id)
        draft = json.loads(response.content)["data"]["payload"]
        self.assertEqual(draft["quoteTargets"]["salesperson"]["auxiliary_amount"], 60.2)
        self.assertNotIn("auxiliaryFees", draft)
        self.assertEqual(public_fee_state(saved)["auxiliary_fees"]["items"][0]["amount"], 11111)

    def test_totals_crm_and_statistics_refresh_without_rewriting_items(self):
        for business in ("产品销售", "项目销售"):
            with self.subTest(business=business):
                self.opportunity.order_type = business
                self.opportunity.save()
                self.solution.refresh_from_db()
                _recalculate(self.solution)
                original = list(self.solution.items.values())
                version_time = self.solution.updated_at
                before_key = _statistics_cache_key(self.owner, self.request("get", "/statistics"))
                fees = {"mode": "manual", "items": [{"key": "installation", "amount": 50}]}
                with self.captureOnCommitCallbacks(execute=True):
                    self.save_fees(fees, public_fee_state(self.solution)["revision"])
                self.solution.refresh_from_db()
                self.assertEqual(self.solution.total_cost, Decimal("80"))
                self.assertEqual(self.solution.sales_margin_rate, Decimal("73.3333"))
                self.assertEqual(list(self.solution.items.values()), original)
                self.assertEqual(self.solution.updated_at, version_time)
                after_key = _statistics_cache_key(self.owner, self.request("get", "/statistics"))
                self.assertNotEqual(before_key, after_key)
                output = _crm_amount_output("public-fees", [self.opportunity], _current_solution_amount_breakdowns([self.opportunity.id]))
                self.assertEqual(output["auxiliaryFeeTotal"], 50)
                self.assertEqual(output["a1Total"], 30)
                self.assertEqual(output["expectedOrderTotal"], 300)
                self.assertEqual(output["grossProfit"], 220)

    def test_clear_public_fees_keeps_zero_quantity_costs_correct(self):
        self.solution.items.update(quantity=0)
        _recalculate(self.solution)
        self.save_fees()
        state = self.save_fees({"mode": "manual", "items": []}, revision=1)
        self.assertEqual(state["auxiliary_fees"]["items"], [])
        self.solution.refresh_from_db()
        self.assertEqual(self.solution.total_cost, 0)
        self.assertEqual(self.solution.total_amount, 0)

    def test_history_reads_latest_public_fees_and_anomaly_decision_is_invalidated(self):
        old = Solution.objects.create(repository_id=self.solution.repository_id, opportunity=self.opportunity,
                                      version_no=0, created_by=self.owner, auxiliary_fees={})
        review = SolutionAnomalyReview.objects.create(solution=self.solution, content_revision="old",
                    reason="已核实", reviewer_user_id=self.owner.auth_user_id, reviewer_name=self.owner.name)
        new_fees = {"mode": "manual", "items": [{"key": "freight", "amount": 150}]}
        self.save_fees(new_fees)
        self.assertEqual(public_fee_state(old), public_fee_state(self.solution))
        old.refresh_from_db()
        self.assertEqual(old.auxiliary_fees, _normalize_auxiliary_fees(new_fees))
        review.refresh_from_db()
        self.assertIsNotNone(review.invalidated_at)

    def test_initial_publication_of_unchanged_fees_keeps_existing_anomaly_decision(self):
        from .solution_anomalies import content_revision
        persisted = Solution.objects.get(pk=self.solution.pk)
        review = SolutionAnomalyReview.objects.create(solution=self.solution, content_revision=content_revision(persisted),
                    reason="已核实", reviewer_user_id=self.owner.auth_user_id, reviewer_name=self.owner.name)
        self.save_fees()
        review.refresh_from_db()
        self.assertIsNone(review.invalidated_at)

    def test_export_ignores_old_private_fee_payload(self):
        self.save_fees()
        SolutionWorkingDraft.objects.create(solution=self.solution, user=self.owner, payload={
            "items": [], "auxiliaryFees": {"mode": "manual", "items": [{"key": "freight", "amount": 999}]},
        })
        response = export_solution(self.request("get", "/export", {
            "sections": "products", "product_field_mode": "full", "use_working_draft": "1",
        }), self.solution.id)
        self.assertEqual(response.status_code, 200, response.content[:100])
        sheet = load_workbook(io.BytesIO(response.content))["产品清单"]
        column = next(cell.column for cell in sheet[2] if cell.value == "辅助费用")
        self.assertEqual(sheet.cell(sheet.max_row, column).value, 100.3)

    def test_excel_fee_conflict_leaves_existing_private_draft_unchanged(self):
        self.opportunity.order_type = "项目销售"
        self.opportunity.save()
        for row in self.rows:
            row.classroom_type = "教室一"
            row.snapshot_json["classroom_category"] = {"group_key": "equipment", "group_name": "设备",
                                                         "child_key": "display", "child_name": "显示设备"}
            row.save()
        self.save_fees()
        draft = SolutionWorkingDraft.objects.create(solution=self.solution, user=self.owner, payload={"items": [], "name": "保留草稿"})
        response = export_solution(self.request("get", "/export", {
            "sections": "products,classrooms", "project_field_mode": "minimal",
        }), self.solution.id)
        request = self.factory.post("/import", {"file": SimpleUploadedFile("费用.xlsx", response.content), "import_mode": "direct",
                                                "auxiliary_fees_revision": 0})
        for key, value in vars(self.request("get", "/import")).items():
            if key.startswith("auth_"):
                setattr(request, key, value)
        response = import_solution(request, self.solution.id)
        self.assertEqual(response.status_code, 409, response.content)
        draft.refresh_from_db()
        self.assertEqual(draft.payload, {"items": [], "name": "保留草稿"})
        self.assertEqual(public_fee_state(self.solution)["revision"], 1)

    def test_pending_or_deleted_solution_is_protected(self):
        self.solution.review_status = "pending"
        self.solution.save()
        response = solution_auxiliary_fees(self.fee_request(), self.solution.id)
        self.assertEqual(response.status_code, 409)
        self.solution.is_deleted = True
        self.solution.save()
        response = solution_auxiliary_fees(self.fee_request(), self.solution.id)
        self.assertEqual(response.status_code, 404)
