"""Update only the payment confirmation step of the active expense workflow."""
import json
from types import SimpleNamespace

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from maijie_expense_api.access import has_module_access, organization
from maijie_expense_api.defaults import default_configuration
from maijie_expense_api.models import ExpenseConfiguration, ExpenseClaim, ExpenseApprovalAction
from maijie_expense_api.org_client import AuthOrgClientError
from maijie_expense_api.views import _normalize_configuration


class Command(BaseCommand):
    help = "预检两位付款确认人；--apply 保存新单流程；--claim-number 同步指定尚未付款会签的在途单"

    def add_arguments(self, parser):
        parser.add_argument("--names", nargs=2, required=True, metavar="NAME")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--actor-id", default="")
        parser.add_argument("--claim-number", action="append", default=[])

    @transaction.atomic
    def handle(self, *args, **options):
        names = options["names"]
        if len(set(names)) != 2:
            raise CommandError("付款确认需要两位不同人员")
        actor = options["actor_id"]
        request = SimpleNamespace(auth_user_id=actor, auth_can_use_system_admin=False)
        try:
            _, employees, _ = organization(request)
        except AuthOrgClientError as exc:
            raise CommandError(str(exc)) from exc
        if options["apply"] and actor not in employees and actor != "system:approved-release":
            raise CommandError("保存付款配置须提供有效操作人 --actor-id")
        signers = []
        for name in names:
            matches = [uid for uid, row in employees.items() if row.get("name") == name]
            if len(matches) != 1 or not has_module_access(request, matches[0]):
                raise CommandError(f"{name}须在有效组织目录中唯一匹配，且具有报销访问权限")
            signers.append(matches[0])

        if options["apply"]:
            guard, _ = ExpenseConfiguration.objects.get_or_create(key="claim-write-lock", defaults={"data": {}})
            ExpenseConfiguration.objects.select_for_update().get(pk=guard.pk)
        config = ExpenseConfiguration.objects.select_for_update().filter(key="workflow").first()
        workflow = config.data if config else default_configuration("workflow")
        nodes = [node for node in workflow if node.get("id") == "payment" and node.get("type") == "approval"]
        if len(nodes) != 1:
            raise CommandError("未找到唯一的付款确认节点")
        payment = dict(nodes[0])
        payment.pop("assignmentRule", None)
        payment.pop("companyAssignees", None)
        payment.update(mode="会签", required=True, assigneeIds=signers, assigneeNames=names,
                       description="指定人员全部确认，最后一位确认人登记付款信息并上传凭证")
        try:
            validated = _normalize_configuration("workflow", [payment if node is nodes[0] else node for node in workflow])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        payment = next(node for node in validated if node["id"] == "payment")
        updated = [payment if node is nodes[0] else node for node in workflow]
        claim_previews = []
        for number in dict.fromkeys(options["claim_number"]):
            claim = ExpenseClaim.objects.select_for_update().filter(claim_number=number).first()
            if not claim or claim.status not in {"approving", "finance", "payment"}:
                raise CommandError("指定单据不是在途申请")
            snapshot = claim.workflow_snapshot or []
            indices = [index for index, node in enumerate(snapshot) if node.get("id") == "payment"]
            if len(indices) != 1 or indices[0] < claim.workflow_index or hasattr(claim, "payment_record"):
                raise CommandError("指定单据付款节点不存在或已完成，不能自动变更")
            index = indices[0]
            old = snapshot[index]
            if claim.approval_actions.filter(node_id=old.get("id"), action__in=["approve", "return"], submission_round=claim.submission_round).exists():
                raise CommandError("指定单据本轮已有付款处理记录，不能自动变更")
            replacement = {**payment, "stage": "payment", "assignmentSource": "explicit"}
            claim_previews.append({"claimNumber": number, "before": old, "after": replacement})
            if options["apply"] and old != replacement:
                claim.workflow_snapshot = [replacement if position == index else node for position, node in enumerate(snapshot)]
                claim.revision += 1
                if index == claim.workflow_index:
                    claim.current_node = payment["name"]
                    claim.node_hint = "、".join(names)
                claim.save(update_fields=["workflow_snapshot", "revision", "current_node", "node_hint", "updated_at"])
                routing_change = {"paymentRouting": {"before": old, "after": replacement}}
                audit = {"note": "付款确认调整为" + "、".join(names) + "两人会签；其他审批节点及历史记录保持原值"}
                if any(field.name == "changes" for field in ExpenseApprovalAction._meta.fields):
                    audit["changes"] = routing_change
                else:
                    # A payment-only release need not publish the item-editing migration.
                    old_names = "、".join(old.get("assigneeNames") or []) or "原配置人员"
                    audit["note"] += f"；原付款确认：{old_names}（{old.get('mode') or '或签'}）"
                    if len(audit["note"]) > ExpenseApprovalAction._meta.get_field("note").max_length:
                        raise CommandError("旧版本审批记录无法完整保存该节点的变更审计，请先发布审批审计字段")
                ExpenseApprovalAction.objects.create(claim=claim, node=payment["name"], node_id=payment["id"],
                    submission_round=claim.submission_round, action="add_approver", actor_id=actor,
                    actor_name="系统发布（用户确认）" if actor == "system:approved-release" else employees[actor]["name"],
                    **audit)
        if options["apply"] and (not config or config.data != updated):
            config = config or ExpenseConfiguration(key="workflow", revision=0)
            config.data = updated
            config.revision += 1
            config.updated_by = actor
            config.save()
        self.stdout.write(json.dumps({"applied": options["apply"], "node": payment, "claims": claim_previews}, ensure_ascii=False))
