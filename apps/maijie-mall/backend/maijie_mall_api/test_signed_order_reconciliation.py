import copy
import tempfile
from decimal import Decimal
from django.test import TestCase
from .models import Opportunity, Solution, SolutionItem, SolutionAnomalyReview, AuditLog
from .solution_anomalies import content_revision, review_is_effective
from .signed_order_reconciliation import reconcile_plan
from .views_internal import _current_solution_amount_breakdowns, _crm_amount_output


class SignedOrderReconciliationTests(TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.opportunity = Opportunity.objects.create(source_opportunity_id="signed-crm", name="项目", customer_name="客户", order_type="产品销售")
        self.base = Solution.objects.create(opportunity=self.opportunity, name="订单", version_no=1, is_current=True, review_status="approved")
        self.item = SolutionItem.objects.create(solution=self.base, quantity=2, a1_unit_price=60, cost_price=60, actual_factory_unit_price=100, bid_unit_price=100, snapshot_json={"name": "产品"})
        self.base.refresh_from_db()
        self.item.refresh_from_db()
        self.review = SolutionAnomalyReview.objects.create(solution=self.base, content_revision=content_revision(self.base), reason="原成本已经核实", reviewer_user_id="reviewer", reviewer_name="审核人", source_service="maijie-mall", request_key="review-before")
        self.review.role_notes = {role: {
            "content": "已核实正常", "userId": "reviewer", "userName": "审核人",
            "writtenAt": self.review.reviewed_at.isoformat(),
        } for role in ("sales_manager", "sales_supervisor", "business", "finance")}
        self.review.save(update_fields=["role_notes"])
        self.assertTrue(review_is_effective(self.base))
        self.plan = {"source_file": "文件档案.xlsx", "source_sha256": "a" * 64, "operations": [{"operation_key": "b" * 64, "crm_id": "signed-crm", "base_solution_id": self.base.pk, "expected_content_revision": content_revision(self.base), "source_rows": [2], "source_tax_total": "200.00", "documents": ["DOC-1"], "item_patches": {str(self.item.pk): {"a1_unit_price": "70.00", "cost_price": "70.00"}}, "new_items": []}]}

    def apply(self, plan=None):
        return reconcile_plan(plan or self.plan, apply=True, backup_dir=self.directory.name)

    def test_version_preserves_old_content_and_review_but_rechecks_new_cost(self):
        old_hash = content_revision(self.base)
        old_review_time = self.review.reviewed_at
        result = self.apply()
        new = Solution.objects.get(pk=result["results"][0]["solutionId"])
        self.base.refresh_from_db()
        self.item.refresh_from_db()
        self.review.refresh_from_db()
        self.assertEqual(content_revision(self.base), old_hash)
        self.assertEqual(self.item.a1_unit_price, Decimal("60"))
        self.assertEqual(new.items.get().a1_unit_price, Decimal("70"))
        self.assertEqual(new.base_version_id, self.base.pk)
        self.assertEqual(new.opportunity_id, self.base.opportunity_id)
        self.assertEqual(new.repository_id, self.base.repository_id)
        self.assertEqual(new.items.get().lineage_key, self.item.lineage_key)
        self.assertFalse(self.base.is_current)
        self.assertTrue(new.is_current)
        self.assertEqual(self.review.reason, "原成本已经核实")
        self.assertEqual(self.review.reviewed_at, old_review_time)
        self.assertEqual(self.review.reviewer_user_id, "reviewer")
        self.assertFalse(review_is_effective(self.base))
        data = _crm_amount_output("signed-crm", [self.opportunity], _current_solution_amount_breakdowns([self.opportunity.pk]))
        self.assertEqual(data["expectedOrderTotal"], 200)
        self.assertEqual(data["a1Total"], 140)
        self.assertTrue(data["hasPricingAnomaly"])
        self.assertEqual(data["pricingAnomalyReviews"], [])
        self.assertEqual(data["pricingAnomalyReviewHistory"][0]["solutionId"], self.base.pk)
        self.assertEqual(data["pricingAnomalyReviewHistory"][0]["reason"], self.review.reason)
        self.assertTrue(self.apply()["results"][0]["alreadyApplied"])
        self.assertEqual(Solution.objects.count(), 2)
        self.assertEqual(SolutionAnomalyReview.objects.count(), 1)

    def test_stale_plan_cannot_overwrite_manual_edit(self):
        self.item.a1_unit_price = 80
        self.item.save()
        with self.assertRaisesRegex(ValueError, "内容已改变"):
            self.apply()
        self.assertEqual(Solution.objects.count(), 1)
        self.base.refresh_from_db()
        self.assertTrue(self.base.is_current)

    def test_failure_rolls_back_version_switch_and_review_invalidation(self):
        plan = copy.deepcopy(self.plan)
        plan["operations"][0]["new_items"] = [{"product_id": 999999, "snapshot_json": {"kingdee_code": "missing"}}]
        with self.assertRaisesRegex(ValueError, "商品目录记录已变化"):
            self.apply(plan)
        self.base.refresh_from_db()
        self.review.refresh_from_db()
        self.assertTrue(self.base.is_current)
        self.assertTrue(review_is_effective(self.base))
        self.assertIsNone(self.review.invalidated_at)
        self.assertEqual(Solution.objects.count(), 1)
        self.assertFalse(AuditLog.objects.filter(action="reconcile_signed_orders").exists())

    def test_preview_never_invalidates_review(self):
        reconcile_plan(self.plan, backup_dir=self.directory.name)
        self.review.refresh_from_db()
        self.assertIsNone(self.review.invalidated_at)
        self.assertEqual(Solution.objects.count(), 1)
