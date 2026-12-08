"""Delete a current-node expense with version checks and a retained audit."""
import hashlib
import json

from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import Sum
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .access import can_amend_claim
from .item_amendments import audit_snapshot, delete_files
from .models import ExpenseApprovalAction, ExpenseAttachment, ExpenseClaim, ExpenseConfiguration, ExpenseInvoiceReservation, ExpenseItem
from .org_client import AuthOrgClientError
from .services import ExpenseConflictError, ExpenseValidationError, current_workflow_node, request_user_id, request_user_name, serialize_claim


def delete_expense_item(request, claim_id, item_id, payload):
    required = {"operationKey", "revision", "nodeId", "submissionRound", "itemVersion"}
    if (not isinstance(payload, dict) or set(payload) != required
            or not isinstance(payload["operationKey"], str) or not payload["operationKey"].strip()
            or len(payload["operationKey"]) > 80
            or any(type(payload[field]) is not int or payload[field] < 0 for field in ("revision", "submissionRound"))
            or not isinstance(payload["nodeId"], str) or not isinstance(payload["itemVersion"], str)):
        raise ExpenseValidationError("删除数据格式错误，请重新打开费用详情")
    digest = hashlib.sha256(json.dumps([item_id, payload], sort_keys=True).encode()).hexdigest()
    with transaction.atomic():
        guard, _ = ExpenseConfiguration.objects.get_or_create(key="claim-write-lock", defaults={"data": {}})
        ExpenseConfiguration.objects.select_for_update().get(pk=guard.pk)
        claim = ExpenseClaim.objects.select_for_update().get(pk=claim_id)
        if not can_amend_claim(request, claim):
            raise PermissionError("仅管理员或当前待审核人员可删除审核中的费用")
        previous = claim.approval_actions.filter(operation_key=payload["operationKey"]).first()
        if previous:
            if (previous.action != "edit_item" or previous.changes.get("operation") != "delete"
                    or previous.actor_id != request_user_id(request) or previous.request_digest != digest):
                raise ExpenseConflictError("操作编号已被使用，请重新打开费用详情")
            return claim
        item = ExpenseItem.objects.select_for_update().get(pk=item_id, claim=claim)
        node_id = str(current_workflow_node(claim).get("id") or "")
        if (payload["revision"] != claim.revision or payload["nodeId"] != node_id
                or payload["submissionRound"] != claim.submission_round
                or payload["itemVersion"] != item.updated_at.isoformat()):
            raise ExpenseConflictError("费用或审批节点已变化，本次未删除，请重新打开单据核对")
        if claim.items.count() <= 1:
            raise ExpenseValidationError("报销单至少需要保留一条费用，不能删除最后一条费用")
        before = audit_snapshot(item, claim)
        item_pk, stable_id, position = item.pk, str(item.stable_id), item.sort_order + 1
        # Review rows cascade with the item. Retain their complete history here.
        reviews = json.loads(json.dumps(list(item.review_events.values()), cls=DjangoJSONEncoder))
        files = [(entry.file.storage, entry.file.name) for entry in item.attachments.all()]
        item.delete()
        remaining = list(claim.items.order_by("sort_order", "id"))
        for index, row in enumerate(remaining):
            row.sort_order = index
        # Renumbering must not invalidate reviews of unaffected expenses.
        ExpenseItem.objects.bulk_update(remaining, ["sort_order"])
        keys = {"".join(number.upper().split()) for number in claim.items.values_list("invoice_no", flat=True) if number}
        ExpenseInvoiceReservation.objects.filter(claim=claim).exclude(invoice_key__in=keys).delete()
        totals = claim.items.aggregate(amount=Sum("amount"), tax=Sum("deductible_tax"))
        claim.total_amount, claim.deductible_tax = totals["amount"], totals["tax"]
        claim.invoice_count = ExpenseAttachment.objects.filter(item__claim=claim, kind="receipt").count()
        claim.revision += 1
        claim.save(update_fields=["total_amount", "deductible_tax", "invoice_count", "revision", "updated_at"])
        ExpenseApprovalAction.objects.create(
            claim=claim, node=claim.current_node, node_id=node_id, submission_round=claim.submission_round,
            operation_key=payload["operationKey"], request_digest=digest, action="edit_item",
            actor_id=request_user_id(request), actor_name=request_user_name(request),
            note=f"删除第 {position} 条费用，已重新汇总金额",
            changes={"operation": "delete", "itemId": str(item_pk), "stableId": stable_id, "revision": claim.revision,
                     "actorId": str(getattr(request, "auth_actor_user_id", "") or request_user_id(request)),
                     "actorName": str(getattr(request, "auth_actor_name", "") or request_user_name(request)),
                     "before": before, "after": None, "reviewEvents": reviews,
                     "fields": [{"field": "deleted", "label": "费用明细", "before": f"第 {position} 条 · {before['description']}", "after": "已删除"}]},
        )
        transaction.on_commit(lambda: delete_files(files))
        return claim


@csrf_exempt
@require_POST
def item_deletion(request, claim_id, item_id):
    from .views import _error, _json_body
    try:
        claim = delete_expense_item(request, claim_id, item_id, _json_body(request))
    except (ExpenseClaim.DoesNotExist, ExpenseItem.DoesNotExist):
        return _error("单据或费用明细不存在", status=404, code="EXPENSE_ITEM_NOT_FOUND")
    except PermissionError as exc:
        return _error(str(exc), status=403, code="APPROVAL_NODE_PERMISSION_REQUIRED")
    except ExpenseConflictError as exc:
        return _error(str(exc), status=409, code="APPROVAL_ITEM_CONFLICT")
    except ExpenseValidationError as exc:
        return _error(str(exc), status=400, code="INVALID_EXPENSE_ITEM")
    except AuthOrgClientError as exc:
        return _error(str(exc), status=exc.status_code, code="DIRECTORY_UNAVAILABLE")
    return JsonResponse({"ok": True, "item": serialize_claim(claim, request=request)})
