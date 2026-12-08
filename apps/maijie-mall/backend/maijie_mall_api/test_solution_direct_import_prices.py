import io
import json
from copy import deepcopy
from decimal import Decimal

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from .models import (
    AppUser, AuditLog, Opportunity, Solution, SolutionItem, SolutionTemplate,
    SolutionTemplateWorkingDraft, SolutionWorkingDraft,
)
from .solution_direct_import import apply_direct_import_price_defaults


def direct_row(**changes):
    row = {
        "product_id": None, "a1_unit_price": 100, "quantity": 2.5,
        "unit_price": None, "dealer_unit_price": None,
        "actual_factory_unit_price": None, "bid_unit_price": None,
        "dealer_margin_rate": None, "budget_audit_margin_rate": None,
        "snapshot_json": {
            "name": "直接录入设备", "import_source": "excel",
            "import_direct": True, "import_match_status": "direct",
            "pricing_overrides": {"proposed_budget_unit_price": 160},
            "_excel_import": {"provided_fields": ["a1", "budget"]},
        },
    }
    row.update(changes)
    return row


class DirectImportPriceDefaultsTests(SimpleTestCase):
    def test_existing_quotes_and_explicit_zero_are_not_overwritten(self):
        row = direct_row(actual_factory_unit_price=0, dealer_unit_price=130, bid_unit_price=150)
        self.assertTrue(apply_direct_import_price_defaults(row))
        self.assertEqual(row["actual_factory_unit_price"], 0)
        self.assertEqual(row["dealer_unit_price"], 130)
        self.assertEqual(row["bid_unit_price"], 150)
        self.assertEqual(row["a1_unit_price"], 100)
        self.assertEqual(row["dealer_margin_rate"], 100)
        self.assertEqual(row["budget_audit_margin_rate"], 6.25)
        self.assertFalse(apply_direct_import_price_defaults(row))

    def test_existing_bid_override_is_preserved_and_rates_remain_consistent(self):
        row = direct_row()
        row["snapshot_json"]["pricing_overrides"]["proposed_bid_unit_price"] = 200
        apply_direct_import_price_defaults(row)
        self.assertEqual(row["bid_unit_price"], 200)
        self.assertEqual(row["dealer_margin_rate"], 20)
        self.assertEqual(row["budget_audit_margin_rate"], -25)

    def test_matched_rows_and_missing_budget_remain_unchanged(self):
        for changes in (
            {"product_id": 123},
            {"temp_product_id": 123},
            {"manual_match_resolution": {"name": "keep"}},
            {"import_match_status": "matched"},
            {"import_direct": False, "import_match_status": "unmatched"},
            {"pricing_overrides": {}},
        ):
            with self.subTest(changes=changes):
                row = direct_row()
                if "product_id" in changes:
                    row.update(changes)
                else:
                    row["snapshot_json"].update(changes)
                before = deepcopy(row)
                self.assertFalse(apply_direct_import_price_defaults(row))
                self.assertEqual(row, before)


class DirectImportPriceBackfillTests(TestCase):
    def test_preview_commit_crm_projection_drafts_templates_and_idempotence(self):
        user = AppUser.objects.create(auth_user_id="backfill-direct", name="录入用户")
        opportunity = Opportunity.objects.create(name="录入项目", owner=user, order_type="项目销售")
        solution = Solution.objects.create(
            opportunity=opportunity, name="录入方案", review_status="approved", is_current=True,
            classroom_configs={"教室": {"count": 3}},
        )
        row = direct_row()
        item = SolutionItem.objects.create(
            solution=solution, snapshot_json=row["snapshot_json"], quantity=2.5,
            a1_unit_price=100, classroom_type="教室",
        )
        ordinary = SolutionItem.objects.create(
            solution=solution, snapshot_json={"import_source": "excel"}, quantity=0,
        )
        draft = SolutionWorkingDraft.objects.create(
            solution=solution, user=user, payload={"items": [row]},
        )
        template = SolutionTemplate.objects.create(
            name="录入模板", scope="personal", business_type="project", owner=user,
            payload={"items": [deepcopy(row)]},
        )
        template_draft = SolutionTemplateWorkingDraft.objects.create(
            template=template, user=user, payload={"items": [deepcopy(row)]},
        )

        def run(*args):
            output = io.StringIO()
            call_command("backfill_direct_import_prices", *args, stdout=output)
            return json.loads(output.getvalue())

        preview = run()
        self.assertEqual(preview["solution_items"], 1)
        self.assertEqual(preview["working_drafts"], 1)
        item.refresh_from_db()
        self.assertIsNone(item.actual_factory_unit_price)
        self.assertEqual(AuditLog.objects.count(), 0)

        committed = run("--commit")
        self.assertEqual(committed["solutions"], 1)
        for key in ("working_drafts", "templates", "template_drafts"):
            self.assertEqual(committed[key], 1)
        item.refresh_from_db()
        ordinary.refresh_from_db()
        solution.refresh_from_db()
        opportunity.refresh_from_db()
        self.assertEqual(item.actual_factory_unit_price, Decimal("160"))
        self.assertEqual(item.dealer_unit_price, Decimal("160"))
        self.assertEqual(item.bid_unit_price, Decimal("160"))
        self.assertEqual(item.a1_unit_price, Decimal("100"))
        self.assertIsNone(ordinary.actual_factory_unit_price)
        self.assertEqual(solution.total_amount, Decimal("1200"))
        self.assertEqual(solution.total_cost, Decimal("750"))
        self.assertEqual(opportunity.solution_amount, Decimal("1200"))
        for record in (draft, template, template_draft):
            record.refresh_from_db()
            self.assertEqual(record.payload["items"][0]["actual_factory_unit_price"], 160)
        self.assertEqual(draft.revision, 2)
        self.assertEqual(AuditLog.objects.filter(action="backfill_direct_import_prices").count(), 4)
        repeated = run("--commit")
        self.assertEqual(repeated["solution_items"], 0)
        self.assertEqual(repeated["solutions"], 0)
        self.assertEqual(repeated["working_drafts"], 0)
        self.assertEqual(repeated["templates"], 0)
        self.assertEqual(repeated["template_drafts"], 0)
