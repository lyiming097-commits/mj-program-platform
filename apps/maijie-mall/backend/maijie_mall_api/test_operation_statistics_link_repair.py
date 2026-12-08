import io
import json
from decimal import Decimal

from django.core.management import call_command
from django.test import TestCase

from .management.commands.import_operation_statistics import IMPORT_MARKER
from .models import AppUser, Opportunity, Solution, SolutionItem


class OperationStatisticsLinkRepairTests(TestCase):
    source_file = "经营统计表（2026）(5).xlsx"

    def setUp(self):
        self.owner = AppUser.objects.create(auth_user_id="repair-owner", name="修复负责人")
        crm_owner = AppUser.objects.create(auth_user_id="crm-owner", name="CRM 负责人")
        self.crm_project = Opportunity.objects.create(
            source_opportunity_id="opp-import-final-open-university",
            name="2026年-开放大学音乐实训室",
            customer_name="开放大学",
            owner=crm_owner,
            order_type="产品销售",
        )
        self.document_projects = []
        self.solutions = []
        for index, (document_number, amount) in enumerate((
            ("MJ-2026-07-002-开放大学声乐实训室607教室项目", Decimal("114220.00")),
            ("MJ-2026-07-002-开放大学项目", Decimal("153780.00")),
            ("MJ-2026-07-002-开放大学项目-1", Decimal("0.00")),
        ), 1):
            marker = {
                "source_file": self.source_file,
                "document_number": document_number,
                "crm_opportunity_name": self.crm_project.name,
                "salesperson": self.owner.name,
            }
            document_project = Opportunity.objects.create(
                name=document_number,
                customer_name="开放大学",
                owner=self.owner,
                order_type="产品销售",
                linked_crm_opportunity_id=self.crm_project.source_opportunity_id,
                crm_raw_snapshot={IMPORT_MARKER: marker},
            )
            solution = Solution.objects.create(
                opportunity=document_project,
                name=f"{document_number}方案",
                total_amount=amount,
                is_current=True,
                version_no=1,
                review_status="approved",
                created_by=self.owner,
                opportunity_snapshot={
                    "id": document_project.id,
                    "name": document_project.name,
                    "customer_name": document_project.customer_name,
                    "order_type": "产品销售",
                    IMPORT_MARKER: marker,
                },
            )
            SolutionItem.objects.create(
                solution=solution,
                snapshot_json={"name": f"设备 {index}"},
                quantity=Decimal("1.000"),
                actual_factory_unit_price=amount,
                sort_order=0,
            )
            self.document_projects.append(document_project)
            self.solutions.append(solution)

    def test_preview_is_read_only_and_commit_moves_all_documents_to_the_crm_project(self):
        preview = io.StringIO()
        call_command(
            "repair_operation_statistics_opportunity_links",
            self.source_file,
            stdout=preview,
        )
        preview_report = json.loads(preview.getvalue().split("\n当前为预览模式", 1)[0])
        self.assertEqual(preview_report["imported_solutions"], 3)
        self.assertEqual(preview_report["project_groups"], 1)
        self.assertEqual(preview_report["crm_project_groups"], 1)
        self.assertEqual(preview_report["solutions_to_move"], 3)
        self.assertEqual(preview_report["solutions_to_rename"], 3)
        self.assertEqual(preview_report["vacated_import_projects_to_hide"], 3)
        self.assertEqual(self.crm_project.solutions.count(), 0)

        call_command(
            "repair_operation_statistics_opportunity_links",
            self.source_file,
            commit=True,
            stdout=io.StringIO(),
        )

        self.crm_project.refresh_from_db()
        self.assertEqual(self.crm_project.solutions.count(), 3)
        self.assertEqual(self.crm_project.solution_amount, Decimal("268000.00"))
        self.assertEqual(
            set(self.crm_project.solutions.values_list("name", flat=True)),
            {row.name for row in self.document_projects},
        )
        for solution in self.solutions:
            solution.refresh_from_db()
            self.assertEqual(solution.opportunity_id, self.crm_project.id)
            self.assertEqual(solution.opportunity_snapshot["id"], self.crm_project.id)
            self.assertEqual(solution.opportunity_snapshot["name"], self.crm_project.name)
        for document_project in self.document_projects:
            document_project.refresh_from_db()
            self.assertTrue(document_project.is_deleted)
            self.assertEqual(document_project.linked_crm_opportunity_id, "")
        self.crm_project.refresh_from_db()
        self.assertFalse(self.crm_project.is_deleted)

        second_preview = io.StringIO()
        call_command(
            "repair_operation_statistics_opportunity_links",
            self.source_file,
            stdout=second_preview,
        )
        second_report = json.loads(second_preview.getvalue().split("\n当前为预览模式", 1)[0])
        self.assertEqual(second_report["solutions_to_move"], 0)
        self.assertEqual(second_report["solutions_to_rename"], 0)
        self.assertEqual(second_report["vacated_import_projects_to_hide"], 0)
