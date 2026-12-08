import hashlib
import json
import uuid

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .access import can_approve_claim
from .models import ExpenseClaim, ExpenseItem, ExpenseItemReview
from .org_client import AuthOrgClientError
from .workflow_returns import current_review_events
from .accounting_departments import validate_pending_expense_ownership

ACTIVE_STATUSES = {"approving", "finance", "payment"}


def review_state(item, event=None):
    valid = event is not None and event.item_updated_at == item.updated_at
    return {
        "version": event.pk if event else 0,
        "reviewed": bool(valid and event.reviewed),
        "reviewer": event.user_name if valid else "",
        "reviewedAt": event.created_at.isoformat() if valid else "",
        "nodeName": event.node_name if valid else "",
    }


def reviews_for_claim(claim):
    from .services import current_workflow_node
    if claim.status in {"draft", "returned"}:
        return {}
    query = claim.item_reviews.filter(submission_round=claim.submission_round)
    if claim.status in ACTIVE_STATUSES:
        query = current_review_events(claim, current_workflow_node(claim))
    result = {}
    for event in query:
        result.setdefault(event.item_id, event)
    return result


def review_event(request, claim, item, reviewed, *, operation_key, digest=""):
    from .services import current_workflow_node, request_user_id, request_user_name
    node = current_workflow_node(claim)
    return ExpenseItemReview(
        claim=claim, item=item, node_id=str(node.get("id") or ""), node_name=claim.current_node,
        submission_round=claim.submission_round, claim_revision=claim.revision, item_updated_at=item.updated_at,
        reviewed=reviewed, user_id=request_user_id(request), user_name=request_user_name(request),
        actor_id=str(getattr(request, "auth_actor_user_id", "") or request_user_id(request)),
        actor_name=str(getattr(request, "auth_actor_name", "") or request_user_name(request)),
        operation_key=operation_key, request_digest=digest,
    )


def record_review(request, claim, item, reviewed, *, operation_key, digest=""):
    event = review_event(request, claim, item, reviewed, operation_key=operation_key, digest=digest)
    event.save()
    return event


def revoke_returned_item_reviews(request, claim, return_items):
    """Old clients returning a previously reviewed row must also revoke its OK."""
    reviews = reviews_for_claim(claim)
    for item in claim.items.filter(pk__in=[issue["itemId"] for issue in return_items]):
        if review_state(item, reviews.get(item.pk))["reviewed"]:
            record_review(request, claim, item, False, operation_key=f"return-{uuid.uuid4().hex}")


@csrf_exempt
@require_POST
def item_review(request, claim_id, item_id):
    from .services import ExpenseValidationError, current_workflow_node, request_user_id
    from .views import _json_body, _error
    payload = _json_body(request)
    if not isinstance(payload, dict) or not isinstance(payload.get("reviewed"), bool):
        return _error("已阅状态格式错误", status=400, code="INVALID_ITEM_REVIEW")
    key = str(payload.get("operationKey") or "").strip()
    if not key or len(key) > 80 or any(type(payload.get(field)) is not int or payload[field] < 0 for field in ("reviewVersion", "revision", "submissionRound")):
        return _error("请重新打开单据后核对", status=400, code="ITEM_REVIEW_CONTEXT_REQUIRED")
    digest = hashlib.sha256(json.dumps({**payload, "itemId": item_id}, sort_keys=True).encode()).hexdigest()
    try:
        with transaction.atomic():
            claim = ExpenseClaim.objects.select_for_update().get(pk=claim_id)
            if not can_approve_claim(request, claim):
                return _error("当前账号不能核对该审批节点的费用", status=403, code="APPROVAL_NODE_PERMISSION_REQUIRED")
            node_id = str(current_workflow_node(claim).get("id") or "")
            if payload.get("revision") != claim.revision or payload.get("nodeId") != node_id or payload.get("submissionRound") != claim.submission_round:
                return _error("审批节点或单据已变化，请重新打开后核对", status=409, code="APPROVAL_CONTEXT_CHANGED")
            item = ExpenseItem.objects.select_for_update().get(pk=item_id, claim=claim)
            if payload.get("itemVersion") != item.updated_at.isoformat():
                return _error("费用内容已修改，请重新打开后核对", status=409, code="ITEM_REVIEW_CONTENT_CHANGED")
            previous = claim.item_reviews.filter(operation_key=key).first()
            latest = current_review_events(claim, current_workflow_node(claim)).filter(item=item).first()
            if previous:
                if previous.user_id != request_user_id(request) or previous.request_digest != digest:
                    return _error("操作编号已被使用", status=409, code="ITEM_REVIEW_OPERATION_CONFLICT")
                return JsonResponse({"ok": True, "itemId": str(item.pk), "review": review_state(item, latest)})
            if payload["reviewVersion"] != (latest.pk if latest else 0):
                return _error("已阅状态已被其他操作更新，请重新打开单据", status=409, code="ITEM_REVIEW_CONFLICT")
            if payload["reviewed"]:
                validate_pending_expense_ownership([item])
            event = record_review(request, claim, item, payload["reviewed"], operation_key=key, digest=digest)
            return JsonResponse({"ok": True, "itemId": str(item.pk), "review": review_state(item, event)})
    except (ExpenseClaim.DoesNotExist, ExpenseItem.DoesNotExist):
        return _error("单据或费用明细不存在", status=404, code="EXPENSE_ITEM_NOT_FOUND")
    except AuthOrgClientError as exc:
        return _error(str(exc), status=exc.status_code, code="AUTH_ORG_UNAVAILABLE")
    except ExpenseValidationError as exc:
        return _error(str(exc), status=400, code="EXPENSE_OWNERSHIP_INCOMPLETE")


@csrf_exempt
@require_POST
def item_reviews_batch(request, claim_id):
    """Validate the entire batch before writing its audit events in one transaction."""
    from .services import ExpenseValidationError, current_workflow_node, request_user_id
    from .views import _json_body, _error
    payload = _json_body(request)
    if not isinstance(payload, dict) or payload.get("reviewed") is not True:
        return _error("批量已阅格式错误", status=400, code="INVALID_ITEM_REVIEW_BATCH")
    key = payload.get("operationKey")
    rows = payload.get("items")
    if (not isinstance(key, str) or not key.strip() or len(key) > 80
            or any(type(payload.get(field)) is not int or payload[field] < 0 for field in ("revision", "submissionRound"))
            or not isinstance(rows, list) or not rows):
        return _error("请重新打开单据后批量核对", status=400, code="ITEM_REVIEW_CONTEXT_REQUIRED")
    requested = {}
    for row in rows:
        if (not isinstance(row, dict) or not isinstance(row.get("itemId"), str)
                or len(row["itemId"]) > 19 or not row["itemId"].isascii() or not row["itemId"].isdigit()
                or not 0 < int(row["itemId"]) <= 9223372036854775807
                or int(row["itemId"]) in requested
                or not isinstance(row.get("itemVersion"), str) or not row["itemVersion"]
                or type(row.get("reviewVersion")) is not int or row["reviewVersion"] < 0):
            return _error("批量费用明细格式错误或存在重复项", status=400, code="INVALID_ITEM_REVIEW_BATCH")
        requested[int(row["itemId"])] = row
    digest = hashlib.sha256(json.dumps({**payload, "action": "review-batch"}, sort_keys=True).encode()).hexdigest()
    try:
        with transaction.atomic():
            claim = ExpenseClaim.objects.select_for_update().get(pk=claim_id)
            if not can_approve_claim(request, claim):
                return _error("当前账号不能核对该审批节点的费用", status=403, code="APPROVAL_NODE_PERMISSION_REQUIRED")
            node = current_workflow_node(claim)
            if (payload["revision"] != claim.revision or payload.get("nodeId") != str(node.get("id") or "")
                    or payload["submissionRound"] != claim.submission_round):
                return _error("审批节点或单据已变化，请重新打开后核对", status=409, code="APPROVAL_CONTEXT_CHANGED")
            items = list(claim.items.select_for_update().filter(pk__in=requested).order_by("pk"))
            if len(items) != len(requested):
                return _error("单据或费用明细不存在，本批次未保存", status=404, code="EXPENSE_ITEM_NOT_FOUND")
            for item in items:
                if requested[item.pk]["itemVersion"] != item.updated_at.isoformat():
                    return _error("费用内容已修改，本批次未保存，请重新打开后核对", status=409, code="ITEM_REVIEW_CONTENT_CHANGED")
            # The first event owns the client's key, so reuse for a different batch
            # (even a completely disjoint set of items) cannot create a second write.
            keys = [key if index == 0 else "batch-" + hashlib.sha256(f"{key}:{item.pk}".encode()).hexdigest()
                    for index, item in enumerate(items)]
            previous = list(claim.item_reviews.filter(operation_key__in=keys))
            latest = {}
            for event in current_review_events(claim, node).filter(item_id__in=requested):
                latest.setdefault(event.item_id, event)
            if previous:
                if (len(previous) != len(items) or any(event.user_id != request_user_id(request)
                        or event.request_digest != digest for event in previous)):
                    return _error("操作编号已被使用", status=409, code="ITEM_REVIEW_OPERATION_CONFLICT")
            else:
                for item in items:
                    event = latest.get(item.pk)
                    if requested[item.pk]["reviewVersion"] != (event.pk if event else 0):
                        return _error("已阅状态已被其他操作更新，本批次未保存，请重新打开单据", status=409, code="ITEM_REVIEW_CONFLICT")
                validate_pending_expense_ownership(items)
                events = ExpenseItemReview.objects.bulk_create([
                    review_event(request, claim, item, True, operation_key=event_key, digest=digest)
                    for item, event_key in zip(items, keys)
                ])
                latest = {event.item_id: event for event in events}
            return JsonResponse({"ok": True, "items": [
                {"itemId": str(item.pk), "review": review_state(item, latest.get(item.pk))} for item in items
            ]})
    except ExpenseClaim.DoesNotExist:
        return _error("单据不存在", status=404, code="EXPENSE_ITEM_NOT_FOUND")
    except AuthOrgClientError as exc:
        return _error(str(exc), status=exc.status_code, code="AUTH_ORG_UNAVAILABLE")
    except ExpenseValidationError as exc:
        return _error(str(exc), status=400, code="EXPENSE_OWNERSHIP_INCOMPLETE")
