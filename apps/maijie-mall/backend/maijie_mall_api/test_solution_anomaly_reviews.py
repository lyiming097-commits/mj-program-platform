import hashlib
import json
from copy import deepcopy
from itertools import permutations
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch

from django.core.serializers.json import DjangoJSONEncoder
from django.db import IntegrityError, close_old_connections, connections, transaction
from django.test import Client, RequestFactory, TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.utils import timezone

from .models import AppUser, AuditLog, Opportunity, Permission, Role, Solution, SolutionAnomalyReview, SolutionItem
from .api_utils import ApiError
from .solution_anomalies import (
    EDIT_REVIEW_PERMISSION, REVOKE_REVIEW_PERMISSION, REVIEW_PERMISSION,
    change_anomaly_review, confirm_non_anomalous, solution_anomaly_output,
)
from .views_anomalies import internal_solution_anomaly_reviews, solution_anomaly_reviews
from .views_internal import internal_crm_opportunity_amounts, _current_solution_amount_breakdowns
from .views_sales import _create_solution_version, _recalculate


class SolutionAnomalyReviewTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.reviewer = AppUser.objects.create(auth_user_id="anomaly-reviewer", name="审核员")
        self.owner = AppUser.objects.create(auth_user_id="anomaly-owner", name="项目负责人")
        role = Role.objects.get(code="project_manager")
        role.users.add(self.reviewer)
        Role.objects.get(code="salesperson").users.add(self.owner)
        self.opportunity = Opportunity.objects.create(
            source_opportunity_id="review-crm", name="异常项目", customer_name="客户", owner=self.owner,
            order_type="产品销售",
        )
        self.solution = Solution.objects.create(
            opportunity=self.opportunity, name="异常方案", version_no=1,
            review_status="approved", is_current=True, created_by=self.owner,
        )
        self.item = SolutionItem.objects.create(
            solution=self.solution, snapshot_json={"name": "高毛利产品"},
            a1_unit_price=Decimal("60"), actual_factory_unit_price=Decimal("100"), quantity=2,
        )
        _recalculate(self.solution)

    def request(self, method="get", payload=None, *, admin=False, user_id="anomaly-reviewer", proxy=False):
        kwargs = {"data": payload or {}} if method == "get" else {"data": json.dumps(payload or {}), "content_type": "application/json"}
        request = getattr(self.factory, method)("/api/maijie-mall/solution-anomaly-reviews", **kwargs)
        request.auth_user_id = user_id
        request.auth_user_name = "审核员"
        request.auth_can_use_system_admin = admin
        request.auth_is_proxy = proxy
        request.auth_actor_user_id = "proxy-actor" if proxy else ""
        request.auth_actor_name = "代理操作者" if proxy else ""
        return request

    @staticmethod
    def data(response):
        return json.loads(response.content)

    def detail(self, solution=None):
        return solution_anomaly_output(Solution.objects.get(pk=(solution or self.solution).pk), detail=True)

    def confirm(self, payload=None, **request_options):
        payload = payload or {"reason": "已核实为合理报价", "contentRevision": self.detail()["contentRevision"], "requestKey": "review-1"}
        payload = {"noteRole": "finance", **payload}
        return solution_anomaly_reviews(self.request("post", payload, **request_options), self.solution.pk, "confirm")

    def amount(self):
        with patch("maijie_mall_api.views_internal.validate_internal_service_request", return_value={"serviceName": "crm-backend"}):
            response = internal_crm_opportunity_amounts(self.factory.post(
                "/api/internal/maijie-mall/v1/crm-opportunity-amounts",
                data=json.dumps({"opportunityIds": ["review-crm"]}), content_type="application/json",
            ))
        self.assertEqual(response.status_code, 200, self.data(response))
        return self.data(response)["data"]["items"][0]

    def complete_remaining(self):
        for role in ("sales_manager", "sales_supervisor", "business", "finance"):
            state = self.detail()
            if role in state["review"]["roleNotes"]:
                continue
            response = self.confirm({
                "noteRole": role, "reason": f"{role}已核实", "contentRevision": state["contentRevision"],
                "reviewRevision": state["review"]["revision"], "requestKey": f"fill-{role}",
            })
            self.assertEqual(response.status_code, 200, self.data(response))
        return self.detail()

    def test_margin_boundaries_agree_in_detail_review_list_and_crm(self):
        cases_by_type = {
            "产品销售": (
                ("79.99", True, 20.01),
                ("80.00", False, 20),
                ("80.01", False, 19.99),
                ("99.99", False, 0.01),
                ("100.00", False, 0),
                ("100.01", True, -0.01),
            ),
            "项目销售": (
                ("64.99", True, 35.01),
                ("65.00", False, 35),
                ("65.01", False, 34.99),
                ("79.99", False, 20.01),
                ("80.00", False, 20),
                ("80.01", True, 19.99),
                ("100.00", True, 0),
                ("100.01", True, -0.01),
            ),
        }
        for order_type, cases in cases_by_type.items():
            Opportunity.objects.filter(pk=self.opportunity.pk).update(order_type=order_type)
            for a1, abnormal, margin in cases:
                with self.subTest(order_type=order_type, a1=a1):
                    SolutionItem.objects.filter(pk=self.item.pk).update(a1_unit_price=Decimal(a1))
                    expected_codes = ["GROSS_MARGIN_ABNORMAL"] if abnormal else []
                    detail = self.detail()
                    self.assertEqual(detail["rawAnomalyCodes"], expected_codes)
                    self.assertEqual(detail["hasPricingAnomaly"], abnormal)
                    self.assertEqual(detail["status"], "pending" if abnormal else "normal")
                    if abnormal:
                        self.assertEqual(detail["anomalies"][0]["grossMarginRate"], margin)
                    else:
                        self.assertEqual(detail["anomalies"], [])
                    response = solution_anomaly_reviews(self.request())
                    self.assertEqual(response.status_code, 200, self.data(response))
                    self.assertEqual(self.data(response)["data"]["total"], int(abnormal))
                    amount = self.amount()
                    self.assertEqual(amount["hasPricingAnomaly"], abnormal)
                    self.assertEqual(amount["pricingAnomalyCodes"], expected_codes)

    def test_product_margin_uses_weighted_order_total_not_individual_products(self):
        SolutionItem.objects.filter(pk=self.item.pk).update(quantity=1)
        SolutionItem.objects.create(
            solution=self.solution, snapshot_json={"name": "零毛利产品"},
            a1_unit_price=100, actual_factory_unit_price=100, quantity=9,
        )
        detail = self.detail()
        self.assertEqual(detail["anomalies"], [])
        self.assertEqual(detail["anomalyItemCount"], 0)
        self.assertEqual(self.amount()["grossMarginRate"], 4)
        self.assertEqual(self.amount()["pricingAnomalyCodes"], [])
        self.assertEqual(self.data(solution_anomaly_reviews(self.request()))["data"]["total"], 0)

    def test_product_normal_order_does_not_flag_high_or_negative_product_margin(self):
        SolutionItem.objects.filter(pk=self.item.pk).update(a1_unit_price=10, quantity=1)
        SolutionItem.objects.create(
            solution=self.solution, snapshot_json={"name": "负毛利产品"},
            a1_unit_price=170, actual_factory_unit_price=100, quantity=1,
        )
        self.assertEqual(self.detail()["anomalies"], [])
        self.assertEqual(self.amount()["grossMarginRate"], 10)
        self.assertFalse(self.amount()["hasPricingAnomaly"])

    def test_product_order_fees_apply_once_at_exact_margin_boundaries(self):
        Solution.objects.filter(pk=self.solution.pk).update(classroom_configs={"默认教室": {"count": 10}})
        for fee, margin, abnormal in (
            ("39.99", 20.005, True), ("40", 20, False),
            ("80", 0, False), ("80.01", -0.005, True),
        ):
            with self.subTest(fee=fee):
                Solution.objects.filter(pk=self.solution.pk).update(auxiliary_fees={
                    "mode": "manual", "items": [{"id": "freight", "key": "freight", "amount": fee}],
                })
                detail = self.detail()
                self.assertEqual(detail["hasPricingAnomaly"], abnormal)
                self.assertEqual(detail["anomalyItemCount"], 0)
                if abnormal:
                    self.assertEqual(len(detail["anomalies"]), 1)
                    row = detail["anomalies"][0]
                    self.assertIsNone(row["itemId"])
                    self.assertEqual(row["productName"], "整单 A1 综合毛利")
                    self.assertEqual(row["grossMarginRate"], margin)
                    self.assertEqual(Decimal(row["quoteTotal"]), 200)
                else:
                    self.assertEqual(detail["anomalies"], [])
                amount = self.amount()
                self.assertEqual(amount["grossMarginRate"], margin)
                self.assertEqual(amount["hasPricingAnomaly"], abnormal)
                self.assertEqual(self.data(solution_anomaly_reviews(self.request()))["data"]["total"], int(abnormal))

    def test_pending_list_excludes_order_now_normal_under_total_margin_rule(self):
        SolutionItem.objects.filter(pk=self.item.pk).update(quantity=1)
        SolutionItem.objects.create(solution=self.solution, a1_unit_price=100, actual_factory_unit_price=100, quantity=9)
        # Simulate a partial review saved under the former per-product rule.
        record = SolutionAnomalyReview.objects.create(
            solution=self.solution, content_revision=self.detail()["contentRevision"],
            reason="原单品异常说明", reviewer_user_id=self.reviewer.auth_user_id,
            reviewer_name=self.reviewer.name,
            role_notes={"finance": {"content": "原单品异常说明"}},
            anomaly_snapshot=[{"itemId": self.item.id, "codes": ["GROSS_MARGIN_ABNORMAL"]}],
        )
        before = SolutionAnomalyReview.objects.values().get(pk=record.pk)
        self.assertFalse(self.detail()["hasPricingAnomaly"])
        self.assertFalse(self.amount()["hasPricingAnomaly"])
        self.assertEqual(self.data(solution_anomaly_reviews(self.request()))["data"]["total"], 0)
        self.assertEqual(SolutionAnomalyReview.objects.values().get(pk=record.pk), before)

        # A rule change must not hide editing for an unchanged saved review.
        detail = self.data(solution_anomaly_reviews(self.request(), self.solution.pk))["data"]
        self.assertTrue(detail["canEdit"])
        self.assertFalse(detail["canConfirm"])
        owner_detail = self.data(solution_anomaly_reviews(
            self.request(user_id=self.owner.auth_user_id), self.solution.pk,
        ))["data"]
        self.assertFalse(owner_detail["canEdit"])
        self.assertEqual(self.change("edit", user_id=self.owner.auth_user_id).status_code, 403)
        response = self.change("edit")
        self.assertEqual(response.status_code, 200, self.data(response))
        self.assertTrue(self.data(response)["data"]["canEdit"])
        self.assertEqual(self.detail()["review"]["roleNotes"]["finance"]["content"], "协作修改说明")
        self.assertFalse(self.amount()["hasPricingAnomaly"])

    def test_project_margin_weights_prices_quantities_and_classroom_counts(self):
        Opportunity.objects.filter(pk=self.opportunity.pk).update(order_type="项目销售")
        Solution.objects.filter(pk=self.solution.pk).update(
            classroom_configs={"教室一": {"count": 2}, "教室二": {"count": 4}},
        )
        SolutionItem.objects.filter(pk=self.item.pk).update(
            a1_unit_price=20, quantity=1, classroom_type="教室一",
        )
        SolutionItem.objects.create(
            solution=self.solution, snapshot_json={"name": "低毛利产品"},
            a1_unit_price=180, actual_factory_unit_price=200,
            quantity=Decimal("1.5"), classroom_type="教室二",
        )
        detail = self.detail()
        self.assertEqual(detail["rawAnomalyCodes"], [])
        self.assertEqual(detail["anomalies"], [])
        amount = self.amount()
        self.assertEqual(amount["expectedOrderTotal"], 1400)
        self.assertEqual(amount["a1Total"], 1120)
        self.assertEqual(amount["grossMarginRate"], 20)
        self.assertEqual(amount["pricingAnomalyCodes"], [])

    def test_project_normal_total_does_not_flag_high_or_negative_product_margin(self):
        Opportunity.objects.filter(pk=self.opportunity.pk).update(order_type="项目销售")
        SolutionItem.objects.filter(pk=self.item.pk).update(a1_unit_price=10, quantity=1)
        SolutionItem.objects.create(
            solution=self.solution, snapshot_json={"name": "负毛利产品"},
            a1_unit_price=130, actual_factory_unit_price=100, quantity=1,
        )
        self.assertEqual(self.detail()["anomalies"], [])
        self.assertEqual(self.amount()["grossMarginRate"], 30)
        self.assertFalse(self.amount()["hasPricingAnomaly"])

    def test_project_margin_includes_order_fees_once_and_keeps_product_details_normal(self):
        Opportunity.objects.filter(pk=self.opportunity.pk).update(order_type="项目销售")
        for fee, margin, abnormal in (
            ("9.99", 35.005, True), ("10", 35, False),
            ("40", 20, False), ("40.01", 19.995, True),
        ):
            with self.subTest(fee=fee):
                Solution.objects.filter(pk=self.solution.pk).update(auxiliary_fees={
                    "mode": "manual", "items": [{"id": "freight", "key": "freight", "amount": fee}],
                })
                before = Solution.objects.values().get(pk=self.solution.pk)
                detail = self.detail()
                self.assertEqual(detail["hasPricingAnomaly"], abnormal)
                self.assertEqual(detail["anomalyItemCount"], 0)
                if abnormal:
                    self.assertEqual(len(detail["anomalies"]), 1)
                    row = detail["anomalies"][0]
                    self.assertIsNone(row["itemId"])
                    self.assertEqual(row["productName"], "整单 A1 综合毛利")
                    self.assertEqual(row["grossMarginRate"], margin)
                    self.assertEqual(Decimal(row["quoteTotal"]), 200)
                else:
                    self.assertEqual(detail["anomalies"], [])
                amount = self.amount()
                self.assertEqual(amount["grossMarginRate"], margin)
                self.assertEqual(amount["hasPricingAnomaly"], abnormal)
                self.assertEqual(amount["auxiliaryFeeTotal"], float(fee))
                self.assertEqual(Solution.objects.values().get(pk=self.solution.pk), before)

    def test_missing_a1_and_unmatched_checks_remain_for_both_sales_types(self):
        for order_type in ("产品销售", "项目销售"):
            with self.subTest(order_type=order_type):
                Opportunity.objects.filter(pk=self.opportunity.pk).update(order_type=order_type)
                SolutionItem.objects.filter(pk=self.item.pk).update(
                    a1_unit_price=None, snapshot_json={"name": "待匹配产品", "import_unmatched": True},
                )
                expected = ["A1_MISSING", "PRODUCT_UNMATCHED"]
                self.assertEqual(self.detail()["rawAnomalyCodes"], expected)
                self.assertEqual(self.amount()["pricingAnomalyCodes"], expected)

    def test_zero_quote_does_not_divide_by_zero_for_either_sales_type(self):
        for order_type in ("产品销售", "项目销售"):
            with self.subTest(order_type=order_type):
                Opportunity.objects.filter(pk=self.opportunity.pk).update(order_type=order_type)
                SolutionItem.objects.filter(pk=self.item.pk).update(actual_factory_unit_price=0)
                self.assertEqual(self.detail()["rawAnomalyCodes"], [])
                self.assertEqual(self.amount()["pricingAnomalyCodes"], [])

    def test_project_order_margin_keeps_existing_review_and_revocation_flow(self):
        Opportunity.objects.filter(pk=self.opportunity.pk).update(order_type="项目销售")
        self.assertEqual(self.confirm().status_code, 200)
        self.assertTrue(self.detail()["hasPricingAnomaly"])
        self.assertFalse(self.complete_remaining()["hasPricingAnomaly"])
        self.assertFalse(self.amount()["hasPricingAnomaly"])
        review = SolutionAnomalyReview.objects.get(solution=self.solution)
        self.assertIsNone(review.anomaly_snapshot[0]["itemId"])
        self.assertEqual(self.change("revoke").status_code, 200)
        self.assertTrue(self.detail()["hasPricingAnomaly"])
        self.assertTrue(self.amount()["hasPricingAnomaly"])

    def test_linked_project_orders_do_not_cancel_each_others_margin_anomalies(self):
        Opportunity.objects.filter(pk=self.opportunity.pk).update(order_type="项目销售")
        linked = Opportunity.objects.create(
            name="另一商城订单", linked_crm_opportunity_id="review-crm", order_type="项目销售",
        )
        solution = Solution.objects.create(
            opportunity=linked, name="低毛利订单", is_current=True, review_status="approved", version_no=1,
        )
        SolutionItem.objects.create(
            solution=solution, snapshot_json={"name": "低毛利产品"},
            a1_unit_price=90, actual_factory_unit_price=100, quantity=2,
        )
        self.assertTrue(self.detail()["hasPricingAnomaly"])
        self.assertTrue(self.detail(solution)["hasPricingAnomaly"])
        amount = self.amount()
        self.assertEqual(amount["grossMarginRate"], 25)
        self.assertEqual(amount["pricingAnomalyCodes"], ["GROSS_MARGIN_ABNORMAL"])

    def test_anomaly_amounts_for_product_sales_use_list_quantity(self):
        self.item.quantity = Decimal("2.5")
        self.item.snapshot_json["import_unmatched"] = True
        self.item.save(update_fields=["quantity", "snapshot_json"])
        self.solution.classroom_configs = {"未分组": {"count": 10}}
        self.solution.save(update_fields=["classroom_configs"])
        result = self.detail()["anomalies"][0]
        self.assertEqual(Decimal(result["totalQuantity"]), Decimal("2.5"))
        self.assertEqual(Decimal(result["quoteUnitPrice"]), Decimal("100"))
        self.assertEqual(Decimal(result["quoteTotal"]), Decimal("250.00"))

    def test_anomaly_amounts_for_project_sales_include_classroom_count(self):
        self.opportunity.order_type = "项目销售"
        self.opportunity.save(update_fields=["order_type"])
        self.solution.classroom_configs = {"多间教室": {"count": 4}, "零数量教室": 3}
        self.solution.save(update_fields=["classroom_configs"])
        self.item.classroom_type = "多间教室"
        self.item.quantity = Decimal("2.5")
        self.item.actual_factory_unit_price = Decimal("100.23")
        self.item.snapshot_json["import_unmatched"] = True
        self.item.save(update_fields=["classroom_type", "quantity", "actual_factory_unit_price", "snapshot_json"])
        zero_item = SolutionItem.objects.create(
            solution=self.solution, snapshot_json={"name": "零数量产品"},
            quantity=0, classroom_type="零数量教室", a1_unit_price=None,
            actual_factory_unit_price=Decimal("100"),
        )
        results = {row["itemId"]: row for row in self.detail()["anomalies"]}
        self.assertEqual(Decimal(results[self.item.id]["totalQuantity"]), Decimal("10"))
        self.assertEqual(Decimal(results[self.item.id]["quoteTotal"]), Decimal("1002.30"))
        self.assertEqual(Decimal(results[zero_item.id]["totalQuantity"]), Decimal("0"))
        self.assertEqual(Decimal(results[zero_item.id]["quoteTotal"]), Decimal("0.00"))

    def historical_revision(self, *, before_admin_prices=True):
        # Reproduce the deployed pre-fix serializer independently of the new
        # explicit field contract, including the pre-0061 database schema.
        solution = Solution.objects.get(pk=self.solution.pk)
        excluded = {
            "created_at", "updated_at", "created_by", "review_status", "reviewed_by",
            "reviewed_at", "review_comment", "submitted_by", "submitted_at",
            "is_current", "is_deleted", "a1_total", "dealer_total", "total_amount",
            "total_cost", "bid_adjusted_total", "sales_margin_rate", "dealer_margin_rate",
            "budget_discount_rate",
        }
        item_excluded = {"created_at", "updated_at", "subtotal"}
        if before_admin_prices:
            item_excluded.update({"a0_unit_price", "bom_unit_price"})
        data = {
            "solution": {
                field.attname: getattr(solution, field.attname)
                for field in Solution._meta.concrete_fields if field.name not in excluded
            },
            "orderType": solution.opportunity.order_type,
            "items": [{
                field.attname: getattr(item, field.attname)
                for field in SolutionItem._meta.concrete_fields if field.name not in item_excluded
            } for item in solution.items.order_by("pk")],
        }
        return hashlib.sha256(json.dumps(
            data, cls=DjangoJSONEncoder, sort_keys=True, separators=(",", ":"),
        ).encode()).hexdigest()

    def historical_review(self):
        return SolutionAnomalyReview.objects.create(
            solution=self.solution, content_revision=self.historical_revision(),
            reason="历史核实报价正常", reviewer_user_id=self.reviewer.auth_user_id,
            reviewer_name=self.reviewer.name, request_key="historical-review",
            anomaly_snapshot=self.detail()["anomalies"],
            role_notes={role: {"content": "历史核实报价正常", "userId": self.reviewer.auth_user_id,
                              "userName": self.reviewer.name, "writtenAt": timezone.now().isoformat()}
                        for role in ("sales_manager", "sales_supervisor", "business", "finance")},
        )

    def test_pre_admin_price_review_is_effective_in_detail_list_and_crm_without_writes(self):
        before_amount = self.amount()
        record = self.historical_review()
        before_record = SolutionAnomalyReview.objects.values().get(pk=record.pk)
        self.assertNotEqual(record.content_revision, self.detail()["contentRevision"])
        result = self.detail()
        self.assertEqual(result["status"], "confirmed_normal")
        self.assertFalse(result["canConfirm"])
        self.assertFalse(result["hasPricingAnomaly"])
        self.assertEqual(result["rawAnomalyCodes"], ["GROSS_MARGIN_ABNORMAL"])
        response = solution_anomaly_reviews(self.request(payload={"status": "confirmed_normal"}))
        self.assertEqual(self.data(response)["data"]["total"], 1)
        self.assertEqual(self.data(solution_anomaly_reviews(self.request()))["data"]["total"], 0)
        after_amount = self.amount()
        self.assertFalse(after_amount["hasPricingAnomaly"])
        self.assertEqual(after_amount["pricingAnomalyReasons"], [])
        for key in ("expectedOrderTotal", "a1Total", "grossProfit"):
            self.assertEqual(before_amount[key], after_amount[key])
        self.assertEqual(SolutionAnomalyReview.objects.values().get(pk=record.pk), before_record)
        self.assertEqual(self.confirm().status_code, 409)
        self.assertEqual(AuditLog.objects.filter(action="confirm_non_anomalous").count(), 0)

    def test_post_admin_price_hash_format_remains_compatible(self):
        for prices in ({}, {"a0_unit_price": Decimal("50"), "bom_unit_price": Decimal("40")}):
            with self.subTest(prices=prices):
                if prices:
                    SolutionItem.objects.filter(pk=self.item.pk).update(**prices)
                revision = self.historical_revision(before_admin_prices=False)
                self.assertEqual(self.detail()["contentRevision"], revision)
                record = SolutionAnomalyReview.objects.create(
                    solution=self.solution, content_revision=revision, reason="升级后审核",
                    role_notes={role: {"content": "升级后审核"} for role in ("sales_manager", "sales_supervisor", "business", "finance")},
                )
                self.assertEqual(self.detail()["status"], "confirmed_normal")
                record.delete()

    def test_legacy_review_rejects_actual_item_edits_including_zero_admin_prices(self):
        self.historical_review()
        for field, value in (
            ("a0_unit_price", Decimal("0")), ("a0_unit_price", Decimal("50")),
            ("bom_unit_price", Decimal("0")), ("bom_unit_price", Decimal("40")),
            ("quantity", Decimal("3")), ("a1_unit_price", Decimal("50")),
            ("actual_factory_unit_price", Decimal("101")),
            ("remark", "修改备注"), ("snapshot_json", {"name": "替换产品"}),
        ):
            with self.subTest(field=field, value=value):
                original = getattr(SolutionItem.objects.get(pk=self.item.pk), field)
                SolutionItem.objects.filter(pk=self.item.pk).update(**{field: value})
                self.assertEqual(self.detail()["status"], "invalidated")
                self.assertTrue(self.amount()["hasPricingAnomaly"])
                SolutionItem.objects.filter(pk=self.item.pk).update(**{field: original})
        self.assertEqual(self.detail()["status"], "confirmed_normal")

    def test_legacy_review_rejects_solution_and_order_type_changes(self):
        self.historical_review()
        Solution.objects.filter(pk=self.solution.pk).update(remark="新备注")
        self.assertEqual(self.detail()["status"], "invalidated")
        Solution.objects.filter(pk=self.solution.pk).update(remark="")
        Opportunity.objects.filter(pk=self.opportunity.pk).update(order_type="项目销售")
        self.assertEqual(self.detail()["status"], "invalidated")

    def test_legacy_review_checks_admin_prices_on_every_item(self):
        other = SolutionItem.objects.create(solution=self.solution, a1_unit_price=70, actual_factory_unit_price=100)
        self.historical_review()
        self.assertEqual(self.detail()["status"], "confirmed_normal")
        SolutionItem.objects.filter(pk=other.pk).update(bom_unit_price=0)
        self.assertEqual(self.detail()["status"], "invalidated")

    def test_legacy_review_is_permanently_invalidated_by_a_saved_price_edit(self):
        record = self.historical_review()
        self.item.bom_unit_price = Decimal("0")
        self.item.save()
        record.refresh_from_db()
        self.assertIsNotNone(record.invalidated_at)
        self.item.bom_unit_price = None
        self.item.save()
        self.assertEqual(self.detail()["status"], "invalidated")

    def test_legacy_review_recalculation_does_not_mark_it_invalidated(self):
        record = self.historical_review()
        _recalculate(Solution.objects.get(pk=self.solution.pk))
        record.refresh_from_db()
        self.assertIsNone(record.invalidated_at)
        self.assertEqual(self.detail()["status"], "confirmed_normal")

    def test_legacy_review_cannot_revive_explicitly_invalidated_or_inactive_versions(self):
        record = self.historical_review()
        for changes in ({"is_current": False}, {"is_deleted": True}, {"review_status": "draft"}, {"version_no": 0}):
            with self.subTest(changes=changes):
                Solution.objects.filter(pk=self.solution.pk).update(**changes)
                self.assertEqual(self.detail()["status"], "invalidated")
                Solution.objects.filter(pk=self.solution.pk).update(
                    is_current=True, is_deleted=False, review_status="approved", version_no=1,
                )
        Opportunity.objects.filter(pk=self.opportunity.pk).update(is_deleted=True)
        self.assertEqual(self.detail()["status"], "invalidated")
        Opportunity.objects.filter(pk=self.opportunity.pk).update(is_deleted=False)
        SolutionAnomalyReview.objects.filter(pk=record.pk).update(invalidated_at=timezone.now())
        self.assertEqual(self.detail()["status"], "invalidated")

    def test_seed_permission_only_for_existing_review_roles(self):
        self.assertTrue(self.reviewer.roles.filter(permissions__code=REVIEW_PERMISSION).exists())
        self.assertFalse(Role.objects.get(code="salesperson").permissions.filter(code=REVIEW_PERMISSION).exists())

    def test_four_roles_write_own_columns_and_only_last_note_clears_anomaly(self):
        roles = ("sales_manager", "sales_supervisor", "business", "finance")
        for index, role in enumerate(roles):
            user = AppUser.objects.create(auth_user_id=f"note-{role}", name=role)
            Role.objects.get(code=f"anomaly_{role}").users.add(user)
            state = self.detail()
            payload = {
                "noteRole": role, "reason": f"{role}核实说明", "contentRevision": state["contentRevision"],
                "reviewRevision": state["review"]["revision"] if state["review"] else 0,
                "requestKey": f"own-{role}",
            }
            forbidden = self.confirm({**payload, "noteRole": roles[(index + 1) % 4]}, user_id=user.auth_user_id)
            self.assertEqual(forbidden.status_code, 403)
            response = self.confirm(payload, user_id=user.auth_user_id)
            self.assertEqual(response.status_code, 200, self.data(response))
            state = self.data(response)["data"]
            self.assertEqual(state["canWriteNoteRoles"], {key: key == role for key in roles})
            self.assertEqual(len(state["review"]["roleNotes"]), index + 1)
            self.assertEqual(state["hasPricingAnomaly"], index < 3)
            self.assertEqual(self.amount()["hasPricingAnomaly"], index < 3)
            for previous in roles[:index + 1]:
                note = state["review"]["roleNotes"][previous]
                self.assertEqual(note["userId"], f"note-{previous}")
                self.assertTrue(note["writtenAt"])
            if role == "finance":
                # Service credentials cannot write another role on behalf of finance.
                response = self.internal({**payload, "noteRole": "business", "reviewerUserId": user.auth_user_id})
                self.assertEqual(response.status_code, 403)
                changed = self.change("edit", user_id=user.auth_user_id)
                self.assertEqual(changed.status_code, 200, self.data(changed))
                self.assertEqual(self.detail()["status"], "confirmed_normal")
        self.assertEqual(self.detail()["status"], "confirmed_normal")
        self.assertEqual(len(self.amount()["pricingAnomalyReviews"][0]["roleNotes"]), 4)

    def test_old_single_explanation_is_finance_and_remains_pending(self):
        record = SolutionAnomalyReview.objects.create(
            solution=self.solution, content_revision=self.detail()["contentRevision"],
            reason="历史单栏说明", reviewer_user_id=self.reviewer.auth_user_id,
            reviewer_name=self.reviewer.name,
        )
        state = self.detail()
        self.assertEqual(state["status"], "pending")
        self.assertEqual(state["review"]["completedRoles"], ["finance"])
        note = self.amount()["pricingAnomalyReviews"][0]["roleNotes"]["finance"]
        self.assertEqual(note["content"], "历史单栏说明")
        self.assertEqual(note["userId"], self.reviewer.auth_user_id)
        self.assertEqual(note["writtenAt"], record.reviewed_at.isoformat())
        self.complete_remaining()
        self.assertFalse(self.amount()["hasPricingAnomaly"])

    def test_note_role_is_required_and_cannot_be_forged(self):
        for role in ("", "unknown", None):
            self.assertEqual(self.confirm({
                "noteRole": role, "reason": "核实说明", "requestKey": "missing-role",
                "contentRevision": self.detail()["contentRevision"],
            }).status_code, 422)
        self.assertFalse(SolutionAnomalyReview.objects.exists())

    def change(self, action, *, payload=None, **request_options):
        state = self.detail()
        payload = payload or {
            "reason": "协作修改说明" if action == "edit" else "需要重新核实",
            "contentRevision": state["contentRevision"], "reviewRevision": state["review"]["revision"],
            "requestKey": f"{action}-{state['review']['revision']}",
        }
        payload = {"noteRole": "finance", **payload}
        return solution_anomaly_reviews(self.request("post", payload, **request_options), self.solution.pk, action)

    def test_anomaly_reviewer_role_can_edit_other_peoples_explanation_with_history(self):
        self.confirm()
        before = self.amount()
        colleague = AppUser.objects.create(auth_user_id="finance-reviewer", name="财务审核员")
        Role.objects.get(code="anomaly_reviewer").users.add(colleague)
        response = self.change("edit", user_id=colleague.auth_user_id)
        self.assertEqual(response.status_code, 200, self.data(response))
        state = self.data(response)["data"]
        self.assertEqual(state["review"]["roleNotes"]["finance"]["content"], "协作修改说明")
        self.assertEqual(state["review"]["reviewerUserId"], colleague.auth_user_id)
        self.assertEqual(state["review"]["roleNotes"]["finance"]["userId"], colleague.auth_user_id)
        self.assertEqual(state["review"]["revision"], 2)
        self.assertTrue(state["hasPricingAnomaly"])
        self.assertEqual(state["history"][0]["previousReason"], "财务：已核实为合理报价")
        audit = AuditLog.objects.get(action="edit_anomaly_review")
        self.assertEqual(audit.operator_id, colleague.id)
        after = self.amount()
        self.assertEqual(after["pricingAnomalyReviews"][0]["roleNotes"]["finance"]["content"], "协作修改说明")
        self.assertEqual(
            {key: value for key, value in before.items() if key != "pricingAnomalyReviews"},
            {key: value for key, value in after.items() if key != "pricingAnomalyReviews"},
        )

    def test_finance_can_repeatedly_edit_without_new_version_or_changing_others_and_draft(self):
        from .models import SolutionWorkingDraft

        self.assertEqual(self.confirm().status_code, 200)
        before = self.complete_remaining()
        finance = AppUser.objects.create(auth_user_id="note-finance", name="财务人员")
        Role.objects.get(code="anomaly_finance").users.add(finance)
        draft = SolutionWorkingDraft.objects.create(
            solution=self.solution, user=finance,
            payload={"name": "尚未发布的方案草稿", "items": []},
        )
        saved_solutions = list(Solution.objects.values())
        saved_items = list(SolutionItem.objects.values())
        saved_draft = SolutionWorkingDraft.objects.values().get(pk=draft.pk)
        other_notes = {key: note for key, note in before["review"]["roleNotes"].items() if key != "finance"}
        for index in range(2):
            state = self.detail()
            response = self.change("edit", user_id=finance.auth_user_id, payload={
                "noteRole": "finance", "reason": f"财务第 {index + 1} 次补充说明",
                "contentRevision": state["contentRevision"],
                "reviewRevision": state["review"]["revision"], "requestKey": f"finance-edit-{index}",
            })
            self.assertEqual(response.status_code, 200, self.data(response))
            changed = self.data(response)["data"]
            self.assertEqual(changed["status"], "confirmed_normal")
            self.assertEqual(changed["contentRevision"], before["contentRevision"])
            self.assertEqual(changed["review"]["id"], before["review"]["id"])
            self.assertEqual(changed["review"]["revision"], before["review"]["revision"] + index + 1)
            self.assertEqual(changed["review"]["roleNotes"]["finance"]["content"], f"财务第 {index + 1} 次补充说明")
            self.assertEqual(
                {key: note for key, note in changed["review"]["roleNotes"].items() if key != "finance"},
                other_notes,
            )
            self.assertEqual(list(Solution.objects.values()), saved_solutions)
            self.assertEqual(list(SolutionItem.objects.values()), saved_items)
            self.assertEqual(SolutionWorkingDraft.objects.values().get(pk=draft.pk), saved_draft)
        self.assertEqual(AuditLog.objects.filter(action="edit_anomaly_review", operator=finance).count(), 2)

    def test_crm_explanation_survives_confirmation_and_tracks_revoke_and_invalidation(self):
        self.assertEqual(self.amount()["pricingAnomalyReviews"], [])
        self.assertEqual(self.confirm().status_code, 200)
        self.assertTrue(self.amount()["hasPricingAnomaly"])
        self.complete_remaining()
        row = self.amount()
        self.assertFalse(row["hasPricingAnomaly"])
        review = row["pricingAnomalyReviews"][0]
        self.assertEqual(review["solutionId"], self.solution.pk)
        self.assertEqual(review["status"], "confirmed_normal")
        self.assertEqual(len(review["roleNotes"]), 4)
        self.assertEqual(review["roleNotes"]["finance"]["content"], "已核实为合理报价")
        self.assertEqual(self.change("revoke").status_code, 200)
        row = self.amount()
        self.assertTrue(row["hasPricingAnomaly"])
        self.assertEqual(row["pricingAnomalyReviews"][0]["status"], "revoked")
        self.assertEqual(row["pricingAnomalyReviews"][0]["roleNotes"], review["roleNotes"])
        SolutionAnomalyReview.objects.filter(solution=self.solution).update(
            revoked_at=None, invalidated_at=timezone.now(),
        )
        self.assertEqual(self.amount()["pricingAnomalyReviews"][0]["status"], "invalidated")
        Solution.objects.filter(pk=self.solution.pk).update(is_current=False)
        self.assertEqual(self.amount()["pricingAnomalyReviews"], [])

    def test_crm_combines_explanations_from_linked_projects_without_per_solution_queries(self):
        self.confirm()
        linked = Opportunity.objects.create(
            name="另一商城单据", linked_crm_opportunity_id="review-crm", order_type="产品销售",
        )
        current = Solution.objects.create(
            opportunity=linked, name="另一方案", is_current=True, review_status="approved", version_no=1,
        )
        SolutionAnomalyReview.objects.create(
            solution=current, reason="另一单据已核实", content_revision=self.detail(current)["contentRevision"],
        )
        # One bounded query adds superseded review history for all repositories.
        # Products, snapshots and review history remain batched; the fourth
        # query reads public fees that can exist before a saved version.
        with self.assertNumQueries(4):
            _current_solution_amount_breakdowns([self.opportunity.pk, linked.pk])
        self.assertEqual(
            [review["reason"] for review in self.amount()["pricingAnomalyReviews"]],
            ["财务：已核实为合理报价", "另一单据已核实"],
        )
        linked.is_deleted = True
        linked.save(update_fields=["is_deleted"])
        self.assertEqual(len(self.amount()["pricingAnomalyReviews"]), 1)

    def test_revoke_restores_anomaly_and_can_be_confirmed_again_without_losing_history(self):
        self.confirm()
        self.assertEqual(self.change("edit").status_code, 200)
        before = self.amount()
        response = self.change("revoke")
        self.assertEqual(response.status_code, 200, self.data(response))
        state = self.data(response)["data"]
        self.assertEqual(state["status"], "revoked")
        self.assertTrue(state["canConfirm"])
        self.assertTrue(state["canEdit"])
        self.assertFalse(state["canRevoke"])
        self.assertTrue(self.amount()["hasPricingAnomaly"])
        self.assertEqual(self.amount()["expectedOrderTotal"], before["expectedOrderTotal"])
        self.assertEqual(self.data(solution_anomaly_reviews(self.request()))["data"]["total"], 1)
        revoked = solution_anomaly_reviews(self.request(payload={"status": "revoked"}))
        self.assertEqual(self.data(revoked)["data"]["total"], 1)
        result = self.change("edit", payload={
            "reason": "商务再次核实无异常", "contentRevision": state["contentRevision"],
            "reviewRevision": state["review"]["revision"], "requestKey": "reconfirm-1",
        })
        self.assertEqual(result.status_code, 200, self.data(result))
        state = self.data(result)["data"]
        self.assertEqual(state["status"], "pending")
        self.assertEqual(state["review"]["revision"], 4)
        self.assertEqual(len(state["history"]), 4)
        self.assertEqual(SolutionAnomalyReview.objects.count(), 1)
        self.assertTrue(self.amount()["hasPricingAnomaly"])
        self.assertEqual(set(state["review"]["roleNotes"]), {"finance"})

    def test_edit_and_revoke_enforce_separate_permissions_and_hide_unavailable_actions(self):
        self.confirm()
        for action, permission in (("edit", EDIT_REVIEW_PERMISSION), ("revoke", REVOKE_REVIEW_PERMISSION)):
            with self.subTest(action=action):
                role = Role.objects.create(code=f"only-{action}", name=action)
                role.permissions.add(Permission.objects.get(code=permission))
                role.users.add(self.owner)
                detail = solution_anomaly_reviews(self.request(user_id="anomaly-owner"), self.solution.pk)
                self.assertEqual(detail.status_code, 200)
                state = self.data(detail)["data"]
                self.assertEqual(state["canEdit"], action == "edit")
                self.assertEqual(state["canRevoke"], action == "revoke")
                self.assertEqual(state["canConfirm"], action == "edit")
                self.assertEqual(self.change("revoke" if action == "edit" else "edit", user_id="anomaly-owner").status_code, 403)
                self.assertEqual(self.change(action, user_id="anomaly-owner").status_code, 200)
                role.users.remove(self.owner)

    def test_stale_review_revision_is_rejected_instead_of_overwriting(self):
        self.confirm()
        state = self.detail()
        payload = {"reason": "销售补充说明", "contentRevision": state["contentRevision"], "reviewRevision": 1, "requestKey": "stale-edit"}
        self.assertEqual(self.change("edit").status_code, 200)
        for action in ("edit", "revoke"):
            result = self.change(action, payload=payload)
            self.assertEqual(result.status_code, 409)
            self.assertEqual(self.data(result)["code"], "REVIEW_CHANGED")
        self.assertEqual(self.detail()["review"]["roleNotes"]["finance"]["content"], "协作修改说明")

    def test_edit_and_revoke_retries_do_not_duplicate_history_or_revision(self):
        self.confirm()
        for action in ("edit", "revoke"):
            state = self.detail()
            payload = {"reason": "审核操作原因", "contentRevision": state["contentRevision"], "reviewRevision": state["review"]["revision"], "requestKey": f"retry-{action}"}
            self.assertEqual(self.change(action, payload=payload).status_code, 200)
            result = self.change(action, payload=payload)
            self.assertEqual(result.status_code, 200)
            self.assertTrue(self.data(result)["data"]["idempotent"])
            self.assertEqual(self.detail()["review"]["revision"], state["review"]["revision"] + 1)
        self.assertEqual(AuditLog.objects.count(), 3)

    def test_old_confirm_retry_after_revocation_cannot_restore_review(self):
        payload = {"reason": "原审核", "contentRevision": self.detail()["contentRevision"], "requestKey": "original"}
        self.assertEqual(self.confirm(payload).status_code, 200)
        self.assertEqual(self.change("revoke").status_code, 200)
        self.assertEqual(self.confirm(payload).status_code, 409)
        self.assertEqual(self.detail()["status"], "revoked")

    def submit_role(self, role, *, reason=None, key=None, state=None):
        state = state or self.detail()
        action = "edit" if role in (state["review"] or {}).get("roleNotes", {}) else "confirm"
        response = solution_anomaly_reviews(self.request("post", {
            "noteRole": role, "reason": reason or f"{role}说明",
            "contentRevision": state["contentRevision"],
            "reviewRevision": state["review"]["revision"] if state["review"] else 0,
            "requestKey": key or f"independent-{role}-{state['review']['revision'] if state['review'] else 0}",
        }), self.solution.pk, action)
        self.assertEqual(response.status_code, 200, self.data(response))
        return self.data(response)["data"]

    def test_finance_survives_invalidation_and_business_save_without_reconfirmation(self):
        first = self.submit_role("finance", reason="财务原始正文\n第二行")
        original = deepcopy(first["review"]["roleNotes"]["finance"])
        self.item.actual_factory_unit_price = 110
        self.item.save()
        invalid = self.detail()
        self.assertTrue(invalid["supportsIndependentRoleNotes"])
        self.assertEqual(invalid["review"]["completedRoles"], ["finance"])
        self.assertTrue(invalid["canEdit"])
        second = self.submit_role("business", reason="商务新报价说明")
        self.assertEqual(second["review"]["roleNotes"]["finance"], original)
        self.assertEqual(set(second["review"]["completedRoles"]), {"finance", "business"})
        self.assertEqual(second["review"]["historicalRoleNotes"], {})
        self.assertEqual(self.detail()["review"], second["review"])
        amount = self.amount()
        self.assertEqual(amount["pricingAnomalyReviews"][0]["roleNotes"]["finance"], original)
        self.assertIn(original["content"], amount["pricingAnomalyReviews"][0]["reason"])
        audit = AuditLog.objects.filter(action="confirm_non_anomalous").latest("id")
        self.assertEqual(audit.before_json["roleNotes"]["finance"], original)
        self.assertEqual(audit.after_json["roleNotes"]["finance"], original)
        self.submit_role("sales_supervisor")
        final = self.submit_role("sales_manager")
        self.assertEqual(final["status"], "confirmed_normal")
        self.assertEqual(final["review"]["roleNotes"]["finance"], original)
        self.assertFalse(self.amount()["hasPricingAnomaly"])

    def test_all_role_edit_orders_after_invalidation_preserve_other_entries(self):
        roles = ("finance", "business", "sales_supervisor", "sales_manager")
        for index, order in enumerate(permutations(roles)):
            with self.subTest(order=order):
                self.solution = Solution.objects.create(
                    opportunity=self.opportunity, name=f"独立说明{index}", version_no=1,
                    review_status="approved", is_current=True, created_by=self.owner,
                )
                self.item = SolutionItem.objects.create(solution=self.solution, quantity=2,
                    a1_unit_price=60, actual_factory_unit_price=100, snapshot_json={"name": "测试产品"})
                for role in roles:
                    self.submit_role(role, reason=f"{role}原正文")
                originals = deepcopy(self.detail()["review"]["roleNotes"])
                self.item.actual_factory_unit_price = 110
                self.item.save()
                invalid = self.detail()
                self.assertEqual(set(invalid["review"]["completedRoles"]), set(roles))
                self.assertTrue(invalid["review"]["roleNotesComplete"])
                self.assertFalse(invalid["review"]["effective"])
                for position, role in enumerate(order):
                    after = self.submit_role(role)
                    self.assertEqual(set(after["review"]["completedRoles"]), set(roles))
                    for untouched in order[position+1:]:
                        self.assertEqual(after["review"]["roleNotes"][untouched], originals[untouched])
                    self.assertFalse(after["hasPricingAnomaly"])

    def test_multiple_invalidations_and_edits_keep_original_provenance(self):
        finance = self.submit_role("finance")
        original = deepcopy(finance["review"]["roleNotes"]["finance"])
        self.item.actual_factory_unit_price = 110
        self.item.save()
        business = self.submit_role("business")
        business_note = deepcopy(business["review"]["roleNotes"]["business"])
        self.item.actual_factory_unit_price = 120
        self.item.save()
        after = self.submit_role("sales_supervisor")
        self.assertEqual(after["review"]["roleNotes"]["finance"], original)
        self.assertEqual(after["review"]["roleNotes"]["business"], business_note)
        self.assertEqual(set(after["review"]["completedRoles"]), {"finance", "business", "sales_supervisor"})
        self.assertEqual(self.detail()["review"], after["review"])

    def test_revocation_retains_explanations_and_completed_roles(self):
        first = self.submit_role("finance")
        self.assertEqual(self.change("revoke").status_code, 200)
        revoked = self.detail()
        self.assertEqual(revoked["review"]["completedRoles"], ["finance"])
        after = self.submit_role("business")
        self.assertEqual(after["review"]["roleNotes"]["finance"], first["review"]["roleNotes"]["finance"])
        self.assertEqual(set(after["review"]["completedRoles"]), {"business", "finance"})
        self.assertTrue(after["hasPricingAnomaly"])

    def test_retained_notes_survive_stale_submits_and_idempotent_retries(self):
        self.submit_role("finance")
        self.item.actual_factory_unit_price = 110
        self.item.save()
        stale = self.detail()
        after = self.submit_role("business", state=stale, key="retained-retry")
        before_count = AuditLog.objects.count()
        retried = self.submit_role("business", state=stale, key="retained-retry")
        self.assertTrue(retried["idempotent"])
        self.assertEqual(AuditLog.objects.count(), before_count)
        self.assertEqual(retried["review"], after["review"])
        response = self.confirm({"noteRole": "sales_manager", "reason": "旧请求", "requestKey": "retained-stale",
            "contentRevision": stale["contentRevision"], "reviewRevision": stale["review"]["revision"]})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.detail()["review"], after["review"])

    def test_fingerprint_mismatch_without_signal_keeps_notes(self):
        first = self.submit_role("finance")
        SolutionItem.objects.filter(pk=self.item.pk).update(actual_factory_unit_price=110)
        self.assertIsNone(SolutionAnomalyReview.objects.get(solution=self.solution).invalidated_at)
        self.assertEqual(self.detail()["review"]["completedRoles"], ["finance"])
        after = self.submit_role("business")
        self.assertEqual(after["review"]["roleNotes"]["finance"], first["review"]["roleNotes"]["finance"])

    def test_legacy_single_reason_remains_finance_without_reconfirmation(self):
        record = SolutionAnomalyReview.objects.create(solution=self.solution,
            content_revision=self.detail()["contentRevision"], reason="旧版财务正文",
            reviewer_user_id="original-finance", reviewer_name="原财务")
        self.item.actual_factory_unit_price = 110
        self.item.save()
        after = self.submit_role("business")
        note = after["review"]["roleNotes"]["finance"]
        self.assertEqual(note["content"], "旧版财务正文")
        self.assertEqual(note["userId"], "original-finance")
        self.assertEqual(note["writtenAt"], record.reviewed_at.isoformat())
        self.assertEqual(set(after["review"]["completedRoles"]), {"finance", "business"})

    def test_previously_archived_notes_are_immediately_readable_without_database_rewrite(self):
        finance = {"content": "已归档的财务说明", "userId": "old-finance", "userName": "原财务", "writtenAt": "2026-11-11T08:00:00+00:00", "contentRevision": "a"*64}
        first = self.submit_role("business")
        record = SolutionAnomalyReview.objects.get(solution=self.solution)
        record.historical_role_notes = {"finance": finance}
        record.save()
        state = self.detail()
        self.assertEqual(state["review"]["roleNotes"]["finance"], {k:v for k,v in finance.items() if k != "contentRevision"})
        self.assertEqual(set(state["review"]["completedRoles"]), {"finance", "business"})
        record.refresh_from_db()
        self.assertEqual(record.historical_role_notes["finance"], finance)
        after = self.submit_role("sales_supervisor")
        self.assertEqual(after["review"]["roleNotes"]["finance"], state["review"]["roleNotes"]["finance"])
        record.refresh_from_db()
        self.assertEqual(record.historical_role_notes, {})

    def test_invalidated_note_can_be_edited_without_new_confirmation(self):
        first = self.submit_role("finance")
        self.item.actual_factory_unit_price = 110
        self.item.save()
        self.assertEqual(self.change("edit").status_code, 200)
        self.assertEqual(self.detail()["status"], "pending")
        self.assertEqual(set(self.detail()["review"]["roleNotes"]), {"finance"})

    def test_new_versions_keep_latest_notes_without_inheriting_approval(self):
        first = self.submit_role("finance", reason="财务不需再次确认")
        original = deepcopy(first["review"]["roleNotes"]["finance"])
        base = self.solution
        payload = {"change_description": "改报价", "items": [{
            "snapshot_json": self.item.snapshot_json, "a1_unit_price": 60,
            "actual_factory_unit_price": 110, "quantity": 3,
        }]}
        second = _create_solution_version(self.request("post", admin=True), base, payload, self.reviewer)
        self.solution = second
        state = self.detail()
        self.assertEqual(state["review"]["roleNotes"]["finance"], original)
        self.assertEqual(state["review"]["completedRoles"], ["finance"])
        self.assertEqual(state["status"], "invalidated")
        self.assertTrue(state["hasPricingAnomaly"])
        business = self.submit_role("business", reason="商务第二版说明")
        third = _create_solution_version(self.request("post", admin=True), base, payload, self.reviewer)
        self.solution = third
        after = self.submit_role("sales_manager")
        self.assertEqual(after["review"]["roleNotes"]["finance"], original)
        self.assertEqual(after["review"]["roleNotes"]["business"], business["review"]["roleNotes"]["business"])
        self.assertEqual(set(after["review"]["completedRoles"]), {"finance", "business", "sales_manager"})
        self.assertTrue(after["hasPricingAnomaly"])
        self.assertEqual(self.detail(base)["review"]["roleNotes"], first["review"]["roleNotes"])
        self.assertEqual(AuditLog.objects.filter(action="inherit_anomaly_notes").count(), 2)
        self.submit_role("sales_supervisor")
        self.assertFalse(self.amount()["hasPricingAnomaly"])

    def test_unrelated_scheme_in_same_project_does_not_inherit_notes(self):
        self.submit_role("finance")
        unrelated = Solution.objects.create(opportunity=self.opportunity, name="独立方案库",
            version_no=1, review_status="approved", is_current=True, created_by=self.owner)
        version = _create_solution_version(self.request("post", admin=True), unrelated, {
            "change_description": "独立方案", "items": [{"snapshot_json": {"name": "产品"},
                "a1_unit_price": 60, "actual_factory_unit_price": 110, "quantity": 1}],
        }, self.reviewer)
        self.assertIsNone(self.detail(version)["review"])

    def test_blank_reasons_and_missing_revision_cannot_modify_review(self):
        self.confirm()
        for action in ("edit", "revoke"):
            for extra in ({"reason": " "}, {"reviewRevision": None}, {"reviewRevision": False}):
                payload = {"reason": "说明", "contentRevision": self.detail()["contentRevision"], "reviewRevision": 1, "requestKey": "invalid-input", **extra}
                self.assertEqual(self.change(action, payload=payload).status_code, 422)
        self.assertEqual(self.detail()["review"]["revision"], 1)

    def test_legacy_compatible_review_can_be_edited_and_revoked(self):
        record = self.historical_review()
        self.assertEqual(self.change("edit").status_code, 200)
        record.refresh_from_db()
        self.assertEqual(record.content_revision, self.detail()["contentRevision"])
        self.assertEqual(self.detail()["status"], "confirmed_normal")
        self.assertEqual(self.change("revoke").status_code, 200)
        self.assertTrue(self.amount()["hasPricingAnomaly"])

    def test_proxy_edit_audits_target_and_actual_actor(self):
        self.confirm()
        self.assertEqual(self.change("edit", user_id="anomaly-owner", proxy=True).status_code, 403)
        self.assertEqual(self.change("edit", proxy=True).status_code, 200)
        history = self.detail()["history"][0]
        self.assertEqual(history["actorName"], "代理操作者")
        self.assertEqual(AuditLog.objects.get(action="edit_anomaly_review").operator_id, self.reviewer.pk)

    def test_confirms_entire_version_and_preserves_money_and_raw_anomalies(self):
        SolutionItem.objects.create(solution=self.solution, snapshot_json={"name": "未匹配产品", "import_unmatched": True}, actual_factory_unit_price=100, quantity=0)
        before = self.amount()
        self.assertEqual(len(before["pricingAnomalyCodes"]), 3)
        response = self.confirm()
        self.assertEqual(response.status_code, 200, self.data(response))
        result = self.data(response)["data"]
        self.assertEqual(result["status"], "pending")
        self.assertTrue(result["canConfirm"])
        self.assertTrue(self.amount()["hasPricingAnomaly"])
        result = self.complete_remaining()
        self.assertEqual(result["status"], "confirmed_normal")
        self.assertFalse(result["canConfirm"])
        self.assertEqual(len(result["rawAnomalyCodes"]), 3)
        after = self.amount()
        self.assertFalse(after["hasPricingAnomaly"])
        self.assertEqual(after["pricingAnomalyReasons"], [])
        for key in ("expectedOrderTotal", "a1Total", "grossProfit"):
            self.assertEqual(before[key], after[key])
        self.assertEqual(AuditLog.objects.filter(action="confirm_non_anomalous").count(), 4)

    def test_reason_required_and_server_ignores_client_reviewer(self):
        payload = {"reason": "  ", "contentRevision": self.detail()["contentRevision"], "requestKey": "r1"}
        self.assertEqual(self.confirm(payload).status_code, 422)
        payload.update(reason="合理报价", reviewerUserId="forged", reviewerName="伪造审核人")
        self.assertEqual(self.confirm(payload).status_code, 200)
        record = SolutionAnomalyReview.objects.get()
        self.assertEqual(record.reviewer_user_id, self.reviewer.auth_user_id)

    def test_required_revision_and_request_key(self):
        for missing in ("contentRevision", "requestKey"):
            payload = {"reason": "合理报价", "contentRevision": self.detail()["contentRevision"], "requestKey": "r1"}
            payload.pop(missing)
            self.assertEqual(self.confirm(payload).status_code, 422)

    def test_same_request_replays_without_another_review_or_audit(self):
        self.assertEqual(self.confirm().status_code, 200)
        result = self.confirm()
        self.assertEqual(result.status_code, 200)
        self.assertTrue(self.data(result)["data"]["idempotent"])
        self.assertEqual(SolutionAnomalyReview.objects.count(), 1)
        self.assertEqual(AuditLog.objects.filter(action="confirm_non_anomalous").count(), 1)

    def test_new_request_cannot_overwrite_review(self):
        self.confirm()
        result = self.confirm({"reason": "替换原因", "contentRevision": self.detail()["contentRevision"], "requestKey": "review-2"})
        self.assertEqual(result.status_code, 409)
        self.assertEqual(SolutionAnomalyReview.objects.get().role_notes["finance"]["content"], "已核实为合理报价")

    def test_database_enforces_one_review_per_version(self):
        self.confirm()
        with self.assertRaises(IntegrityError), transaction.atomic():
            SolutionAnomalyReview.objects.create(solution=self.solution, reason="重复", content_revision="x")

    def test_changes_invalidate_even_after_content_is_reverted(self):
        self.confirm()
        self.item.a1_unit_price = Decimal("50")
        self.item.save()
        self.assertEqual(self.detail()["status"], "invalidated")
        self.assertTrue(self.amount()["hasPricingAnomaly"])
        self.item.a1_unit_price = Decimal("60")
        self.item.save()
        self.assertEqual(self.detail()["status"], "invalidated")
        self.assertEqual(self.confirm().status_code, 409)

    def test_bulk_change_cannot_keep_old_review_effective(self):
        self.confirm()
        SolutionItem.objects.filter(pk=self.item.pk).update(quantity=3)
        self.assertEqual(self.detail()["status"], "invalidated")
        self.assertTrue(self.amount()["hasPricingAnomaly"])

    def test_old_content_revision_rejected_before_first_review(self):
        revision = self.detail()["contentRevision"]
        self.item.quantity = 3
        self.item.save()
        result = self.confirm({"reason": "合理", "contentRevision": revision, "requestKey": "r1"})
        self.assertEqual(result.status_code, 409)
        self.assertFalse(SolutionAnomalyReview.objects.exists())

    def test_new_version_requires_new_review_and_history_is_preserved(self):
        self.confirm()
        version = _create_solution_version(self.request("post", admin=True), self.solution, {
            "change_description": "更新数量", "items": [{
                "snapshot_json": self.item.snapshot_json, "a1_unit_price": 60,
                "actual_factory_unit_price": 100, "quantity": 3,
            }],
        }, self.reviewer)
        self.assertEqual(self.detail()["status"], "invalidated")
        self.assertIsNotNone(SolutionAnomalyReview.objects.get(solution=self.solution).invalidated_at)
        self.assertEqual(self.detail(version)["status"], "invalidated")
        self.assertEqual(self.detail(version)["review"]["roleNotes"], self.detail()["review"]["roleNotes"])
        self.assertTrue(self.amount()["hasPricingAnomaly"])
        self.assertEqual(self.confirm().status_code, 409)

    def test_recalculation_and_private_working_drafts_do_not_invalidate(self):
        self.confirm()
        _recalculate(Solution.objects.get(pk=self.solution.pk))
        from .models import SolutionWorkingDraft
        SolutionWorkingDraft.objects.create(solution=self.solution, user=self.owner, payload={"items": []})
        self.assertEqual(self.detail()["status"], "pending")
        self.assertTrue(self.detail()["review"]["versionMatches"])
        self.assertIsNone(self.detail()["review"]["invalidatedAt"])

    def test_new_or_removed_items_and_metadata_changes_invalidate(self):
        self.confirm()
        self.solution.remark = "内容已修改"
        self.solution.save()
        self.assertEqual(self.detail()["status"], "invalidated")

    def test_another_project_for_same_crm_opportunity_stays_anomalous(self):
        other_project = Opportunity.objects.create(name="另一单据", customer_name="客户", linked_crm_opportunity_id="review-crm")
        other = Solution.objects.create(opportunity=other_project, name="另一方案", version_no=1, review_status="approved", is_current=True)
        SolutionItem.objects.create(solution=other, a1_unit_price=None, snapshot_json={})
        self.confirm()
        self.complete_remaining()
        self.assertEqual(self.amount()["pricingAnomalyCodes"], ["A1_MISSING"])

    def test_normal_and_unsaved_versions_cannot_be_reviewed(self):
        self.item.a1_unit_price = 90
        self.item.save()
        self.assertEqual(self.confirm().status_code, 409)
        self.solution.version_no = 0
        self.solution.save()
        self.assertEqual(self.confirm().status_code, 404)

    def test_unauthorized_user_cannot_list_or_confirm(self):
        for response in (solution_anomaly_reviews(self.request(user_id="anomaly-owner")), self.confirm(user_id="anomaly-owner")):
            self.assertEqual(response.status_code, 403)
        self.assertFalse(SolutionAnomalyReview.objects.exists())

    def test_detail_enforces_project_visibility(self):
        with patch("maijie_mall_api.views_sales._crm_visible_opportunity_ids", return_value=[]):
            response = solution_anomaly_reviews(self.request(user_id="anomaly-owner"), self.solution.id)
        self.assertEqual(response.status_code, 404)

    def test_proxy_uses_target_permission_and_records_actor(self):
        self.assertEqual(self.confirm(user_id="anomaly-owner", proxy=True).status_code, 403)
        self.assertEqual(self.confirm(proxy=True).status_code, 200)
        record = SolutionAnomalyReview.objects.get()
        self.assertEqual(record.reviewer_user_id, "anomaly-reviewer")
        self.assertEqual(record.actor_user_id, "proxy-actor")

    def test_platform_admin_proxy_target_keeps_live_auth_capability(self):
        self.assertEqual(self.confirm(admin=True, user_id="platform-admin-target", proxy=True).status_code, 200)

    def test_list_filter_pagination_and_history(self):
        response = solution_anomaly_reviews(self.request(payload={"crmOpportunityId": "review-crm", "anomalyCode": "GROSS_MARGIN_ABNORMAL", "limit": 1}))
        self.assertEqual(self.data(response)["data"]["total"], 1)
        self.confirm()
        self.assertEqual(self.data(solution_anomaly_reviews(self.request()))["data"]["total"], 1)
        self.complete_remaining()
        self.assertEqual(self.data(solution_anomaly_reviews(self.request()))["data"]["total"], 0)
        response = solution_anomaly_reviews(self.request(payload={"status": "confirmed_normal"}))
        self.assertEqual(self.data(response)["data"]["total"], 1)
        self.item.delete()
        response = solution_anomaly_reviews(self.request(payload={"status": "invalidated"}))
        self.assertEqual(self.data(response)["data"]["total"], 1)
        self.assertEqual(self.detail()["review"]["anomalies"][0]["productName"], "整单 A1 综合毛利")

    def test_pending_list_includes_complete_review_invalidated_by_public_fees(self):
        from .solution_public_fees import save_public_fees

        self.assertEqual(self.confirm().status_code, 200)
        original = self.complete_remaining()
        self.assertEqual(original["status"], "confirmed_normal")
        save_public_fees(self.request("put"), self.solution, {
            "mode": "manual", "items": [
                {"id": "cooperation", "key": "other", "name": "合作费", "amount": 10},
            ],
        }, 0, self.reviewer)
        state = self.detail()
        self.assertEqual(state["status"], "invalidated")
        self.assertTrue(state["hasPricingAnomaly"])
        self.assertTrue(state["review"]["roleNotesComplete"])
        self.assertEqual(set(state["review"]["completedRoles"]), set(original["review"]["roleNotes"]))
        self.assertEqual(state["review"]["roleNotes"], original["review"]["roleNotes"])
        self.assertEqual(state["review"]["roleNotes"], original["review"]["roleNotes"])
        self.assertTrue(self.amount()["hasPricingAnomaly"])

        filters = {"crmOpportunityId": "review-crm", "anomalyCode": "GROSS_MARGIN_ABNORMAL", "limit": 1}
        for status in (None, "pending", "invalidated", "all"):
            with self.subTest(status=status):
                params = {**filters, **({"status": status} if status else {})}
                response = solution_anomaly_reviews(self.request(payload=params))
                self.assertEqual(response.status_code, 200, self.data(response))
                result = self.data(response)["data"]
                self.assertEqual(result["total"], 1)
                self.assertEqual(result["items"][0]["solutionId"], self.solution.id)
                self.assertEqual(result["items"][0]["status"], "invalidated")
                self.assertTrue(result["items"][0]["canConfirm"])
        for params, total in (({"offset": 1}, 1), ({"anomalyCode": "A1_MISSING"}, 0), ({"status": "confirmed_normal"}, 0)):
            result = self.data(solution_anomaly_reviews(self.request(payload={**filters, **params})))["data"]
            self.assertEqual(result["total"], total)
            self.assertEqual(result["items"], [])

        request = self.factory.get(
            "/api/internal/maijie-mall/v1/solution-anomaly-reviews",
            data={"userId": "anomaly-reviewer", **filters},
            HTTP_X_INTERNAL_SERVICE="crm-backend", HTTP_X_INTERNAL_AUTH_SECRET="test-service-credential",
        )
        with patch("maijie_mall_api.service_auth.urllib.request.urlopen") as upstream:
            upstream.return_value.__enter__.return_value.read.return_value = json.dumps({"ok": True, "serviceName": "crm-backend"}).encode()
            response = internal_solution_anomaly_reviews(request)
        self.assertEqual(response.status_code, 200, self.data(response))
        self.assertEqual(self.data(response)["data"]["total"], 1)
        self.assertEqual(self.data(response)["data"]["items"][0]["solutionId"], self.solution.id)

    def test_pending_list_excludes_invalidated_review_with_no_remaining_anomaly(self):
        self.confirm()
        self.complete_remaining()
        self.item.a1_unit_price = 90
        self.item.save()
        self.assertEqual(self.detail()["status"], "invalidated")
        self.assertFalse(self.detail()["hasPricingAnomaly"])
        self.assertEqual(self.data(solution_anomaly_reviews(self.request()))["data"]["total"], 0)
        self.assertEqual(self.data(solution_anomaly_reviews(self.request(payload={"status": "invalidated"})))["data"]["total"], 1)

    def test_pending_list_includes_revoked_current_review_but_not_superseded_review(self):
        self.confirm()
        self.complete_remaining()
        self.assertEqual(self.change("revoke").status_code, 200)
        result = self.data(solution_anomaly_reviews(self.request()))["data"]
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["items"][0]["status"], "revoked")
        version = _create_solution_version(self.request("post", admin=True), self.solution, {
            "change_description": "更新数量", "items": [{
                "snapshot_json": self.item.snapshot_json, "a1_unit_price": 60,
                "actual_factory_unit_price": 100, "quantity": 3,
            }],
        }, self.reviewer)
        result = self.data(solution_anomaly_reviews(self.request()))["data"]
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["items"][0]["solutionId"], version.id)

    def internal(self, payload=None, *, method="post", user_id="anomaly-reviewer", service="crm-backend", action="confirm"):
        payload = payload or {"reason": "外部核实合理", "contentRevision": self.detail()["contentRevision"], "reviewerUserId": user_id}
        payload = {"noteRole": "finance", **payload}
        kwargs = {"data": {"userId": user_id}} if method == "get" else {"data": json.dumps(payload), "content_type": "application/json"}
        request = getattr(self.factory, method)("/api/internal/maijie-mall/v1/solutions/1/anomaly-review", HTTP_X_INTERNAL_SERVICE=service, HTTP_X_INTERNAL_AUTH_SECRET="test-service-credential", HTTP_IDEMPOTENCY_KEY="external-1", **kwargs)
        with patch("maijie_mall_api.service_auth.urllib.request.urlopen") as upstream:
            upstream.return_value.__enter__.return_value.read.return_value = json.dumps({"ok": True, "serviceName": service}).encode()
            return internal_solution_anomaly_reviews(request, solution_id=self.solution.id, action=action if method == "post" else None)

    def test_external_edit_after_revocation_shares_mall_history(self):
        self.assertEqual(self.internal().status_code, 200)
        for action in ("edit", "revoke", "edit"):
            state = self.detail()
            payload = {
                "reason": f"外部{action}", "contentRevision": state["contentRevision"],
                "reviewRevision": state["review"]["revision"], "reviewerUserId": "anomaly-reviewer",
            }
            response = self.internal(payload=payload, action=action)
            self.assertEqual(response.status_code, 200, self.data(response))
        self.assertEqual(self.detail()["status"], "pending")
        self.assertEqual(len(self.detail()["history"]), 4)
        self.assertTrue(all(row["sourceService"] == "crm-backend" for row in self.detail()["history"]))

    def test_external_edit_and_revoke_cannot_use_cached_admin_or_wrong_service(self):
        self.confirm()
        self.owner.can_use_system_admin = True
        self.owner.save()
        for action in ("edit", "revoke"):
            self.assertEqual(self.internal(action=action, user_id="anomaly-owner").status_code, 403)
            self.assertEqual(self.internal(action=action, service="untrusted-backend").status_code, 403)

    def test_external_review_and_mall_share_same_record(self):
        response = self.internal()
        self.assertEqual(response.status_code, 200, self.data(response))
        self.assertEqual(self.detail()["status"], "pending")
        self.assertEqual(self.detail()["review"]["sourceService"], "crm-backend")
        self.assertEqual(self.confirm().status_code, 409)
        self.assertTrue(self.data(self.internal())["data"]["idempotent"])

    def test_external_service_and_reviewer_permissions_are_both_required(self):
        self.assertEqual(self.internal(service="untrusted-backend").status_code, 403)
        self.assertEqual(self.internal(user_id="anomaly-owner").status_code, 403)
        self.owner.can_use_system_admin = True
        self.owner.save()
        self.assertEqual(self.internal(user_id="anomaly-owner").status_code, 403)

    def test_external_read_requires_authorized_reviewer(self):
        self.assertEqual(self.internal(method="get").status_code, 200)
        self.assertEqual(self.internal(method="get", user_id="anomaly-owner").status_code, 403)

    @override_settings(SOLUTION_ANOMALY_REVIEW_SERVICES=())
    def test_empty_external_allowlist_fails_closed(self):
        self.assertEqual(self.internal().status_code, 403)

    def test_internal_route_is_service_authenticated_not_cookie_csrf(self):
        client = Client(enforce_csrf_checks=True)
        for action in ("confirm", "edit", "revoke"):
            response = client.post(f"/api/internal/maijie-mall/v1/solutions/{self.solution.id}/anomaly-review/{action}", data="{}", content_type="application/json")
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.json()["code"], "MISSING_INTERNAL_CREDENTIALS")


class ConcurrentAnomalyReviewTests(TransactionTestCase):
    def setUp(self):
        role, _ = Role.objects.get_or_create(code="anomaly_reviewer", defaults={"name": "异常审核员"})
        for code in (REVIEW_PERMISSION, EDIT_REVIEW_PERMISSION, REVOKE_REVIEW_PERMISSION):
            permission, _ = Permission.objects.get_or_create(code=code, defaults={"name": code, "type": "action"})
            role.permissions.add(permission)

    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_edit_and_revoke_cannot_overwrite_each_other(self):
        reviewer = AppUser.objects.create(auth_user_id="parallel-editor", name="并发审核员")
        Role.objects.get(code="anomaly_reviewer").users.add(reviewer)
        project = Opportunity.objects.create(name="并发编辑", customer_name="客户")
        solution = Solution.objects.create(opportunity=project, name="方案", version_no=1, review_status="approved", is_current=True)
        SolutionItem.objects.create(solution=solution, a1_unit_price=None, snapshot_json={"name": "产品"})
        solution.refresh_from_db()
        revision = solution_anomaly_output(solution)["contentRevision"]
        confirm_non_anomalous(solution.pk, {"noteRole": "finance", "reason": "已核实", "requestKey": "initial", "contentRevision": revision}, reviewer=reviewer)
        barrier = Barrier(2)

        def submit(action):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                change_anomaly_review(solution.pk, {
                    "reason": action, "requestKey": f"race-{action}",
                    "contentRevision": revision, "reviewRevision": 1,
                    "noteRole": "finance",
                }, action=action, reviewer=reviewer)
                return "saved"
            except ApiError as exc:
                return exc.code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(submit, ["edit", "revoke"]))
        self.assertCountEqual(results, ["saved", "REVIEW_CHANGED"])
        self.assertEqual(SolutionAnomalyReview.objects.get().revision, 2)
        self.assertEqual(AuditLog.objects.filter(object_id=solution.pk).count(), 2)

    @skipUnlessDBFeature("has_select_for_update")
    def test_two_reviewers_cannot_review_the_same_version_twice(self):
        reviewer = AppUser.objects.create(auth_user_id="parallel-reviewer", name="并发审核员")
        Role.objects.get(code="anomaly_reviewer").users.add(reviewer)
        project = Opportunity.objects.create(name="并发测试", customer_name="客户")
        solution = Solution.objects.create(opportunity=project, name="并发方案", version_no=1, review_status="approved", is_current=True)
        SolutionItem.objects.create(solution=solution, a1_unit_price=None, snapshot_json={"name": "测试产品"})
        solution.refresh_from_db()
        revision = solution_anomaly_output(solution)["contentRevision"]
        barrier = Barrier(2)

        def submit(index):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                confirm_non_anomalous(solution.pk, {
                    "reason": f"并发审核原因{index}", "requestKey": f"request-{index}", "contentRevision": revision,
                    "noteRole": "finance",
                }, reviewer=reviewer)
                return "confirmed"
            except ApiError as exc:
                return exc.code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(submit, [1, 2]))
        self.assertCountEqual(results, ["confirmed", "REVIEW_CHANGED"])
        self.assertEqual(SolutionAnomalyReview.objects.count(), 1)
        self.assertEqual(AuditLog.objects.filter(action="confirm_non_anomalous").count(), 1)
