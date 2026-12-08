import json
from collections import defaultdict
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from ...models import AuditLog, Opportunity, Solution
from ...opportunity_matching import match_crm_opportunity
from ...views_sales import _refresh_opportunity_solution_totals
from .import_operation_statistics import IMPORT_MARKER


def _import_marker(solution):
    snapshot = solution.opportunity_snapshot
    if not isinstance(snapshot, dict):
        return None
    marker = snapshot.get(IMPORT_MARKER)
    return marker if isinstance(marker, dict) else None


def _opportunity_import_marker(opportunity):
    snapshot = opportunity.crm_raw_snapshot
    if not isinstance(snapshot, dict):
        return None
    marker = snapshot.get(IMPORT_MARKER)
    return marker if isinstance(marker, dict) else None


class Command(BaseCommand):
    help = "按商机名称/项目名称、单据编号/合同编号将经营统计表方案归并到 CRM 项目"

    def add_arguments(self, parser):
        parser.add_argument("source_file", help="导入时记录的 Excel 文件名或路径")
        parser.add_argument(
            "--commit",
            action="store_true",
            help="实际写入；不传时仅输出预览统计",
        )

    def handle(self, *args, **options):
        source_file = Path(options["source_file"]).name
        all_opportunities = list(Opportunity.objects.select_related("owner").all())
        active_crm_opportunities = [
            opportunity for opportunity in all_opportunities
            if opportunity.source_opportunity_id and not opportunity.is_deleted
        ]

        imported_solutions = []
        grouped_solutions = defaultdict(list)
        group_context = {}
        match_status_counts = defaultdict(int)
        unresolved_crm_links = []
        for solution in Solution.objects.filter(is_deleted=False).select_related(
            "opportunity", "opportunity__owner", "created_by",
        ).prefetch_related("items", "items__product"):
            marker = _import_marker(solution)
            if not marker or marker.get("source_file") != source_file:
                continue
            document_number = str(marker.get("document_number") or "").strip()
            project_name = str(marker.get("crm_opportunity_name") or "").strip()
            if not document_number:
                continue
            imported_solutions.append(solution)
            match = match_crm_opportunity(
                active_crm_opportunities,
                project_name=project_name,
                document_number=document_number,
            )
            match_status_counts[match.status] += 1
            if not match.matched:
                unresolved_crm_links.append({
                    "project_name": project_name,
                    "document_number": document_number,
                    "salesperson": str(marker.get("salesperson") or "").strip(),
                    "status": match.status,
                    "name_candidate_ids": [
                        row.source_opportunity_id for row in match.name_candidates
                    ],
                    "contract_candidate_ids": [
                        row.source_opportunity_id for row in match.contract_candidates
                    ],
                })
                continue
            crm_match = match.opportunity
            group_key = ("crm", crm_match.id)
            grouped_solutions[group_key].append(solution)
            group_context.setdefault(group_key, {
                "project_name": project_name,
                "salesperson": str(marker.get("salesperson") or "").strip(),
                "crm_match": crm_match,
                "marker": marker,
            })

        plans = []
        for group_key, solutions in grouped_solutions.items():
            context = group_context[group_key]
            crm_match = context["crm_match"]
            plans.append({
                **context,
                "solutions": solutions,
                "target": crm_match,
            })

        planned_solution_ids = {
            solution.id
            for plan in plans
            for solution in plan["solutions"]
        }
        target_ids = {plan["target"].id for plan in plans}
        source_ids = {
            solution.opportunity_id
            for plan in plans
            for solution in plan["solutions"]
        }
        vacated_projects_to_hide = []
        for opportunity in all_opportunities:
            if opportunity.id in target_ids or opportunity.is_deleted:
                continue
            remaining_solution_ids = set(
                opportunity.solutions.filter(is_deleted=False).values_list("id", flat=True)
            ) - planned_solution_ids
            marker = _opportunity_import_marker(opportunity)
            is_imported_local = (
                opportunity.id in source_ids
                and not opportunity.source_opportunity_id
                and isinstance(marker, dict)
                and marker.get("source_file") == source_file
            )
            if not remaining_solution_ids and is_imported_local:
                vacated_projects_to_hide.append(opportunity)

        report = {
            "source_file": source_file,
            "commit": bool(options["commit"]),
            "imported_solutions": len(imported_solutions),
            "project_groups": len(grouped_solutions) + len(unresolved_crm_links),
            "crm_project_groups": len(plans),
            "local_project_groups": 0,
            "solutions_to_move": sum(
                1 for plan in plans for solution in plan["solutions"]
                if solution.opportunity_id != plan["target"].id
            ),
            "solutions_to_rename": sum(
                1 for plan in plans for solution in plan["solutions"]
                if solution.name != str((_import_marker(solution) or {}).get("document_number") or "").strip()[:200]
            ),
            "local_projects_to_create": 0,
            "local_projects_to_restore": 0,
            "vacated_import_projects_to_hide": len(vacated_projects_to_hide),
            "unresolved_crm_links": len(unresolved_crm_links),
            "match_status_counts": dict(sorted(match_status_counts.items())),
            "unresolved_crm_sample": unresolved_crm_links[:20],
        }
        if not options["commit"]:
            self.stdout.write(json.dumps(report, ensure_ascii=False, indent=2))
            self.stdout.write(self.style.WARNING("当前为预览模式；确认后加 --commit 执行写入"))
            return

        now = timezone.now()
        affected_opportunity_ids = set(source_ids)
        repaired_targets = []
        with transaction.atomic():
            list(
                Solution.objects.select_for_update()
                .filter(id__in=planned_solution_ids)
                .values_list("id", flat=True)
            )
            list(
                Opportunity.objects.select_for_update()
                .filter(id__in=source_ids | target_ids)
                .values_list("id", flat=True)
            )
            for plan in plans:
                solutions = plan["solutions"]
                target = plan["target"]
                order_type = str(solutions[0].opportunity_snapshot.get("order_type") or "")

                for solution in solutions:
                    snapshot = dict(solution.opportunity_snapshot or {})
                    document_number = str((_import_marker(solution) or {}).get("document_number") or "").strip()
                    snapshot.update({
                        "id": target.id,
                        "name": target.name,
                        "customer_name": target.customer_name,
                        "order_type": target.order_type or order_type,
                    })
                    if document_number:
                        solution.name = document_number[:200]
                    solution.opportunity = target
                    solution.opportunity_snapshot = snapshot
                    solution.updated_at = now
                Solution.objects.bulk_update(
                    solutions,
                    ["name", "opportunity", "opportunity_snapshot", "updated_at"],
                    batch_size=200,
                )
                affected_opportunity_ids.add(target.id)
                repaired_targets.append(target)

            hide_ids = [row.id for row in vacated_projects_to_hide]
            if hide_ids:
                Opportunity.objects.filter(id__in=hide_ids).update(
                    linked_crm_opportunity_id="",
                    solution_amount=None,
                    own_product_a1_total=None,
                    is_deleted=True,
                    updated_at=now,
                )

            active_affected = Opportunity.objects.filter(
                id__in=affected_opportunity_ids,
                is_deleted=False,
            )
            for opportunity in active_affected:
                _refresh_opportunity_solution_totals(opportunity)
                marker = _opportunity_import_marker(opportunity)
                if not opportunity.source_opportunity_id and marker and marker.get("source_file") == source_file:
                    opportunity.expected_amount = opportunity.solution_amount
                    opportunity.our_amount = opportunity.solution_amount
                    opportunity.crm_total_amount = opportunity.solution_amount
                    opportunity.save(update_fields=[
                        "expected_amount", "our_amount", "crm_total_amount", "updated_at",
                    ])

            unique_targets = {target.id: target for target in repaired_targets}.values()
            AuditLog.objects.bulk_create([
                AuditLog(
                    object_type="opportunity",
                    object_id=target.id,
                    action="repair_operation_statistics_project_link",
                    operator_name="系统修复",
                    change_summary=f"经营统计表方案按名称/合同编号归并：{target.name}",
                    created_at=now,
                )
                for target in unique_targets
            ], batch_size=200)

        self.stdout.write(json.dumps(report, ensure_ascii=False, indent=2))
        self.stdout.write(self.style.SUCCESS("经营统计表方案已按名称/合同编号归并"))
