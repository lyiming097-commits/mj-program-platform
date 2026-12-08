"""Recall a submission or one's own effective approval, keeping the audit trail."""
import hashlib
import json

from django.db import transaction

from .access import can_read_claim, eligible_ids, is_admin, user_id
from .models import ExpenseApprovalAction, ExpenseClaim, ExpenseConfiguration, ExpensePaymentRecord
from .workflow_returns import active_node_actions

ACTIVE_STATUSES = {"approving", "finance", "payment"}


def withdrawal_targets(request, claim, actions=None):
    from .services import workflow_status_for_node
    if request is None or claim.status not in ACTIVE_STATUSES or getattr(claim, "payment_record", None) is not None:
        return []
    actor = user_id(request)
    if not actor:
        return []
    workflow = claim.workflow_snapshot or []
    actions = list(claim.approval_actions.all()) if actions is None else actions
    approvals = {index: [action for action in active_node_actions(claim, node, actions) if action.action == "approve"]
                 for index, node in enumerate(workflow) if node.get("type") == "approval"}
    # A later effective approval locks earlier approvals, including when a
    # later cosign node is only partially signed. Invalidated history is ignored.
    last_approved_index = max((index for index, rows in approvals.items() if rows), default=-1)
    targets = []
    if actor == claim.applicant_id:
        index = next((i for i, node in enumerate(workflow) if node.get("type") == "start"), 0)
        node = workflow[index] if workflow else {}
        targets.append({"key": "applicant", "nodeId": str(node.get("id") or "apply"), "name": "申请人（草稿）",
                        "type": "start", "workflowIndex": index, "sourceActionId": None})
    for index, node in enumerate(workflow[:claim.workflow_index + 1]):
        if node.get("type") != "approval" or index < last_approved_index:
            continue
        approved = next((action for action in reversed(approvals[index]) if action.actor_id == actor), None)
        if not approved:
            continue
        # Historical participation never grants a revoked node permission. Admins
        # may only recall their own approvals; payment cosign keeps named signers.
        payment_cosign = workflow_status_for_node(node) == "payment" and node.get("mode") == "会签"
        if actor not in eligible_ids(request, claim, node) and (payment_cosign or not is_admin(request)):
            continue
        targets.append({"key": f"approval:{approved.pk}", "nodeId": str(node.get("id") or ""),
                        "name": str(node.get("name") or "审批节点"), "type": "approval", "workflowIndex": index,
                        "sourceActionId": approved.pk})
    return targets


@transaction.atomic
def withdraw_claim(request, claim_id, payload):
    from .services import (ExpenseConflictError, ExpenseValidationError, apply_workflow_step,
                           current_workflow_node, request_user_name)
    if not isinstance(payload, dict):
        raise ExpenseValidationError("撤回请求格式错误")
    note = payload.get("note")
    if not isinstance(note, str) or not note.strip() or len(note.strip()) > 1000:
        raise ExpenseValidationError("请填写撤回理由（最多1000字）")
    key = payload.get("operationKey")
    if (not isinstance(key, str) or not key.strip() or len(key) > 80
            or any(type(payload.get(field)) is not int or payload[field] < 0 for field in ("revision", "submissionRound"))
            or not isinstance(payload.get("nodeId"), str) or not isinstance(payload.get("targetKey"), str)):
        raise ExpenseValidationError("撤回信息不完整，请刷新单据后重新操作")
    guard, _ = ExpenseConfiguration.objects.get_or_create(key="claim-write-lock", defaults={"data": {}})
    ExpenseConfiguration.objects.select_for_update().get(pk=guard.pk)
    claim = ExpenseClaim.objects.select_for_update().get(pk=claim_id)
    if not user_id(request) or not can_read_claim(request, claim):
        raise PermissionError("无权撤回此报销单")
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    previous = claim.approval_actions.filter(operation_key=key).first()
    if previous:
        if previous.action != "withdraw" or previous.actor_id != user_id(request) or previous.request_digest != digest:
            raise ExpenseConflictError("撤回操作编号已被使用，请重新打开单据核对")
        return claim
    if claim.status not in ACTIVE_STATUSES or ExpensePaymentRecord.objects.filter(claim=claim).exists():
        raise ExpenseConflictError("单据当前状态不能撤回，已结束或已付款的单据不支持撤回")
    node = current_workflow_node(claim)
    if (payload["revision"] != claim.revision or payload["submissionRound"] != claim.submission_round
            or payload["nodeId"] != str(node.get("id") or "")):
        raise ExpenseConflictError("单据或审批节点已变化，本次未撤回。请重新打开单据核对")
    target = next((row for row in withdrawal_targets(request, claim) if row["key"] == payload["targetKey"]), None)
    if target is None:
        raise PermissionError("只能撤回本人发起的申请，或本人已通过且后续审批节点尚未通过的有效审批")

    before = {"status": claim.status, "nodeId": str(node.get("id") or ""), "node": claim.current_node,
              "workflowIndex": claim.workflow_index, "revision": claim.revision}
    target = {**target, "revision": claim.revision + 1}
    downstream = {str(row.get("id") or "") for row in (claim.workflow_snapshot or [])[target["workflowIndex"]:]}
    invalidated = [action.pk for row in (claim.workflow_snapshot or [])[target["workflowIndex"]:]
                   for action in active_node_actions(claim, row) if action.action == "approve"]
    # Revisited CC nodes must run again. Archive their prior delivery/read state
    # in the immutable withdrawal action before removing the active deliveries.
    cc_rows = claim.cc_records.filter(submission_round=claim.submission_round, node_id__in=downstream)
    cc_before = [{"id": row.pk, "nodeId": row.node_id, "recipientId": row.recipient_id, "recipientName": row.recipient_name,
                  "createdAt": row.created_at.isoformat(), "readAt": row.read_at.isoformat() if row.read_at else ""} for row in cc_rows]
    if target["type"] == "start":
        claim.status = ExpenseClaim.STATUS_DRAFT
        claim.workflow_index = target["workflowIndex"]
        claim.current_node = "等待申请人提交"
        claim.submitted_at = None
        claim.invoice_reservations.all().delete()
    else:
        apply_workflow_step(claim, target["workflowIndex"])
    claim.node_hint = f"{request_user_name(request)}撤回 · {note.strip()}"[:128]
    claim.revision += 1
    claim.save(update_fields=["status", "workflow_index", "current_node", "node_hint", "submitted_at", "revision", "updated_at"])
    target_node = (claim.workflow_snapshot or [{}])[target["workflowIndex"]]
    ExpenseApprovalAction.objects.create(claim=claim, node=target_node.get("name") or target["name"], node_id=target["nodeId"],
        submission_round=claim.submission_round, action="withdraw", actor_id=user_id(request), actor_name=request_user_name(request),
        note=note.strip(), operation_key=key, request_digest=digest, return_target=target,
        changes={"actorId": str(getattr(request, "auth_actor_user_id", "") or user_id(request)),
                 "actorName": str(getattr(request, "auth_actor_name", "") or request_user_name(request)),
                 "before": before, "after": {"status": claim.status, "nodeId": target["nodeId"], "node": claim.current_node, "revision": claim.revision},
                 "invalidatedApprovalIds": invalidated, "recalledCcRecords": cc_before,
                 "fields": [{"field": "workflow", "label": "流程节点", "before": before["node"], "after": claim.current_node}]})
    cc_rows.delete()
    return claim
