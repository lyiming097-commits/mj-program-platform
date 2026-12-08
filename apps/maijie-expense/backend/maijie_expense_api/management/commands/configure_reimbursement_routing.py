"""Plan/apply reviewed routing and optional explicit finance grants atomically."""
import json
from types import SimpleNamespace
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from maijie_expense_api.access import organization, role_members
from maijie_expense_api.assignment_rules import reimbursement_workflow
from maijie_expense_api.defaults import default_configuration
from maijie_expense_api.models import ExpenseConfiguration, ExpenseClaim, ExpenseApprovalAction, ExpenseRoleRule, ExpenseRoleAssignment
from maijie_expense_api.services import workflow_snapshot_for_claim, apply_workflow_step, next_approval_index
from maijie_expense_api.views import _normalize_configuration, _materialize_role_assignments


class Command(BaseCommand):
    help = "默认仅预检；--apply 保存新流程；--claim-number 可同步尚未有人处理的指定申请"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--actor-id", default="")
        parser.add_argument("--claim-number")
        parser.add_argument("--grant-required-finance", action="store_true", help="计划/补齐四位指定人员的财务岗位；不移除排除规则")
        parser.add_argument("--grant-department-managers", action="store_true", help="计划/补齐组织主管的审批岗位；不移除排除规则")

    @transaction.atomic
    def handle(self, *args, **options):
        request = SimpleNamespace(auth_user_id=options["actor_id"], auth_can_use_system_admin=False)
        departments, employees, revision = organization(request)
        service_actor = options["actor_id"] == "system:approved-release"
        if options["apply"] and options["actor_id"] not in employees and not service_actor:
            raise CommandError("正式保存必须提供有效操作人或 system:approved-release 服务审计身份 --actor-id")
        actor_name = "系统发布（用户确认）" if service_actor else employees.get(options["actor_id"], {}).get("name", "")
        config = ExpenseConfiguration.objects.select_for_update().filter(key="workflow").first()
        previous = config.data if config else default_configuration("workflow")
        try:
            workflow = _normalize_configuration("workflow", reimbursement_workflow(previous, employees))
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        grants = []
        manager_grants = []
        if options["grant_required_finance"] or options["grant_department_managers"]:
            role_state = ExpenseConfiguration.objects.select_for_update().filter(key="role-assignments").first()
            rules = list(ExpenseRoleRule.objects.values("role", "scope_type", "target_id", "target_name", "sort_order"))
            if not rules:
                rules = [{"role": row.role, "scope_type": "employee", "target_id": row.user_id, "target_name": row.user_name, "sort_order": 0} for row in ExpenseRoleAssignment.objects.all()]
            required_by_role = {}
            if options["grant_required_finance"]:
                required_by_role["finance"] = set(workflow[2]["assigneeIds"] + workflow[3]["assigneeIds"] + list(workflow[4]["companyAssignees"].values()))
            if options["grant_department_managers"]:
                required_by_role["approver"] = {str(uid) for department in departments.values() for uid in department.get("managerUserIds", []) if str(uid) in employees}
            for role, required in required_by_role.items():
                for uid in sorted(required - role_members(request, role)):
                    if any(rule["role"] == role and rule["scope_type"] == "excludedEmployee" and rule["target_id"] == uid for rule in rules):
                        raise CommandError(f"{employees[uid]['name']}被显式排除，请先由管理员核对排除规则")
                    rules.append({"role": role, "scope_type": "employee", "target_id": uid, "target_name": employees[uid]["name"], "sort_order": len(rules)})
                    (grants if role == "finance" else manager_grants).append(employees[uid]["name"])
            materialized = _materialize_role_assignments(rules, list(departments.values()), list(employees.values()), options["actor_id"])
            request.expense_role_members = {}
            for row in materialized:
                request.expense_role_members.setdefault(row.role, set()).add(row.user_id)
            if options["apply"] and (grants or manager_grants):
                for rule in rules:
                    ExpenseRoleRule.objects.get_or_create(role=rule["role"], scope_type=rule["scope_type"], target_id=rule["target_id"], defaults={"target_name": rule["target_name"], "sort_order": rule["sort_order"], "created_by": options["actor_id"]})
                ExpenseRoleAssignment.objects.all().delete()
                ExpenseRoleAssignment.objects.bulk_create(materialized)
                role_state = role_state or ExpenseConfiguration(key="role-assignments", revision=0)
                role_state.revision += 1
                role_state.data = {"configured": True}
                role_state.updated_by = options["actor_id"]
                role_state.save()
        if options["apply"]:
            config, _ = ExpenseConfiguration.objects.get_or_create(key="workflow", defaults={"data": previous})
            config.data = workflow
            config.revision += 1
            config.updated_by = options["actor_id"]
            config.save()
        claims = list(ExpenseClaim.objects.select_for_update().filter(status__in=["approving", "finance", "payment"]))
        previews = []
        try:
            for claim in claims:
                snapshot = workflow_snapshot_for_claim(claim, request, configured_workflow=workflow)
                previews.append({"claim": claim.claim_number, "nodes": [{"name": node["name"], "assignees": node.get("assigneeNames", [])} for node in snapshot]})
                if claim.claim_number != options["claim_number"]:
                    continue
                if claim.approval_actions.exclude(action="submit").exists():
                    raise CommandError("指定申请已有处理、撤回或改派历史，禁止自动重建流程")
                claim.workflow_snapshot = snapshot
                apply_workflow_step(claim, next_approval_index(snapshot))
                claim.revision += 1
                if options["apply"]:
                    claim.save(update_fields=["workflow_snapshot", "workflow_index", "status", "current_node", "node_hint", "revision", "updated_at"])
                    ExpenseApprovalAction.objects.create(claim=claim, node=claim.current_node, node_id=snapshot[claim.workflow_index]["id"], submission_round=claim.submission_round, action="add_approver", actor_id=options["actor_id"], actor_name=actor_name, note="按确认的部门主管、财务初复审及公司付款人规则重新分配；尚无审批处理记录")
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        if options["claim_number"] and not any(row["claim"] == options["claim_number"] for row in previews):
            raise CommandError("指定单据不是在途申请")
        self.stdout.write(json.dumps({"applied": options["apply"], "orgRevision": revision, "financeGrants": grants, "managerGrants": manager_grants, "workflow": workflow, "claims": previews}, ensure_ascii=False, indent=2))
