"""Audited basic-information corrections by the current expense reviewer."""
from .invoice_requirement import invoice_details_required
import hashlib
import json

from django.db import transaction
from django.db.models import Sum
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .access import can_amend_claim
from .invoice_buyer import invoice_buyer_error
from .models import ExpenseApprovalAction, ExpenseClaim, ExpenseConfiguration, ExpenseItem
from .org_client import AuthOrgClientError
from .services import (ExpenseConflictError, ExpenseValidationError, current_workflow_node,
                       date_value, invoice_deduction_result, parse_request_payload,
                       request_user_id, request_user_name, resolve_claim_identities,
                       serialize_claim, text_value)

FIELDS = {
    "company": "公司抬头", "companyId": "公司标识", "reason": "报销事由", "note": "申报备注",
    "expenseStartDate": "费用开始日期", "expenseEndDate": "费用结束日期",
    "travelDays": "出差天数", "cashSubject": "现金科目", "recipients": "收款人",
}
EDIT_FIELDS = set(FIELDS) - {"travelDays"}


def basic_snapshot(claim):
    cash = list(dict.fromkeys(claim.items.values_list("cash_subject", flat=True)))
    return {"company": claim.company, "companyId": claim.company_id,
            "reason": claim.reason, "note": claim.note, "travelDays": claim.travel_days,
            "expenseStartDate": claim.expense_start_date.isoformat() if claim.expense_start_date else "",
            "expenseEndDate": claim.expense_end_date.isoformat() if claim.expense_end_date else "",
            "cashSubject": cash,
            "recipients": claim.recipients or ([{"id": claim.recipient_id, "name": claim.recipient}] if claim.recipient else [])}


def display(field, value):
    if field == "recipients":
        return "、".join(row["name"] for row in value) or "未填写"
    if field == "cashSubject":
        return "、".join({"cash": "现金", "mj-cmb": "CMB"}.get(key, "未填写") for key in value) or "未填写"
    return str(value) if value not in (None, "") else "未填写"


@transaction.atomic
def save_basic_amendment(request, claim_id, payload):
    guard, _ = ExpenseConfiguration.objects.get_or_create(key="claim-write-lock", defaults={"data": {}})
    ExpenseConfiguration.objects.select_for_update().get(pk=guard.pk)
    claim = ExpenseClaim.objects.select_for_update().get(pk=claim_id)
    if not can_amend_claim(request, claim):
        raise PermissionError("仅管理员或当前待审核人员可修改审核中的基本信息；其他已提交人员请先撤回")
    key = payload.get("operationKey")
    basic = payload.get("basic")
    field = payload.get("editField")
    expected = {"company", "companyId"} if field == "company" else {field} if isinstance(field, str) and field in EDIT_FIELDS - {"companyId"} else EDIT_FIELDS if field is None else set()
    if (not isinstance(key, str) or not key.strip() or len(key) > 80
            or any(type(payload.get(field)) is not int or payload[field] < 0 for field in ("revision", "submissionRound"))
            or not expected or not isinstance(basic, dict) or set(basic) != expected):
        raise ExpenseValidationError("基本信息格式错误，请重新打开单据")
    if any(not isinstance(basic[field], str) for field in expected - {"recipients"}):
        raise ExpenseValidationError("基本信息字段格式错误")
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    previous = claim.approval_actions.filter(operation_key=key).first()
    if previous:
        if previous.action != "edit_basic" or previous.actor_id != request_user_id(request) or previous.request_digest != digest:
            raise ExpenseConflictError("操作编号已被使用，请重新打开单据核对")
        return claim
    node_id = str(current_workflow_node(claim).get("id") or "")
    if (payload["revision"] != claim.revision or payload.get("nodeId") != node_id
            or payload["submissionRound"] != claim.submission_round):
        raise ExpenseConflictError("单据或审批节点已变化，本次未保存。请保留修改内容并重新打开单据核对")

    for name in expected - {"note"}:
        if not basic[name] or isinstance(basic[name], str) and not basic[name].strip():
            raise ExpenseValidationError(f"{FIELDS[name]}不能为空")
    before = basic_snapshot(claim)
    # Scoped requests validate and write only their declared field. Legacy full
    # requests apply only actual changes, preserving unedited identity snapshots.
    changed = {name for name in basic if basic[name] != before[name]}
    if "cashSubject" in basic:
        if before["cashSubject"] == [basic["cashSubject"]]:
            changed.discard("cashSubject")
    fields = {"revision", "updated_at"}
    tax_changes = []
    if changed & {"reason", "note"}:
        for name, limit in (("reason", 80), ("note", 200)):
            if name in changed:
                setattr(claim, name, text_value(basic, name, FIELDS[name], limit))
                fields.add(name)
    if changed & {"expenseStartDate", "expenseEndDate"}:
        for name, model in (("expenseStartDate", "expense_start_date"), ("expenseEndDate", "expense_end_date")):
            if name in changed:
                setattr(claim, model, date_value(basic[name], FIELDS[name]) if basic[name] else None)
                fields.add(model)
        start, end = claim.expense_start_date, claim.expense_end_date
        if start and end and end < start:
            raise ExpenseValidationError("费用结束日期不能早于开始日期")
        claim.travel_days = (end - start).days + 1 if start and end else 0
        fields.add("travel_days")
    identities = None
    if changed & {"company", "companyId", "recipients"}:
        identity_input = {"company": claim.company, "companyId": claim.company_id,
            "bearer": claim.bearer, "bearerId": claim.bearer_id,
            "bearerDepartment": claim.bearer_department, "bearerDepartmentId": claim.bearer_department_id,
            "recipients": before["recipients"]}
        identity_input.update({name: basic[name] for name in changed & {"company", "companyId", "recipients"}})
        identities = resolve_claim_identities(request, identity_input, claim, submit=False)
        if changed & {"company", "companyId"}:
            for name in ("company", "company_id"):
                setattr(claim, name, identities[name])
                fields.add(name)
        if "recipients" in changed:
            for name in ("recipients", "recipient", "recipient_id"):
                setattr(claim, name, identities[name])
                fields.add(name)
    company_changed = claim.company != before["company"] or claim.company_id != before["companyId"]
    if "cashSubject" in changed and basic["cashSubject"] and basic["cashSubject"] not in dict(ExpenseItem.CASH_SUBJECT_CHOICES):
        raise ExpenseValidationError("现金科目请选择现金或CMB")
    items = list(claim.items.select_for_update())
    item_fields = {"updated_at"}
    for item in items:
        if company_changed:
            error = invoice_buyer_error(item.invoice_type, item.buyer_name, claim.company,
                requires_invoice=invoice_details_required(item), from_company=item.recognition_data.get("buyerNameFromCompany", False))
            if error:
                raise ExpenseValidationError(f"第 {item.sort_order + 1} 条费用：{error}")
            result = invoice_deduction_result(category=(item.recognition_data or {}).get("calculationCategory", item.category), company=claim.company,
                invoice_type=item.invoice_type, invoice_no=item.invoice_no, buyer_name=item.buyer_name,
                invoice_amount=item.invoice_amount, amount_without_tax=item.amount_without_tax,
                tax_amount=item.tax_amount, requires_invoice=invoice_details_required(item),
                tax_meta=item.recognition_data.get("invoiceTaxMeta"), description=item.description)
            old_tax = item.deductible_tax
            item.deductible_tax = result["deductible_tax"]
            overrides = item.recognition_data.get("approvalAmounts", {})
            if "deductibleTax" in overrides:
                item.recognition_data = {**item.recognition_data, "approvalAmounts": {k: v for k, v in overrides.items() if k != "deductibleTax"}}
            item_fields.update(["deductible_tax", "recognition_data"])
            if old_tax != item.deductible_tax:
                tax_changes.append({"field": f"item:{item.pk}:deductibleTax", "label": f"第 {item.sort_order + 1} 条可抵扣税额",
                                    "before": str(old_tax), "after": str(item.deductible_tax)})
        if "cashSubject" in changed:
            item.cash_subject = basic["cashSubject"]
            item_fields.add("cash_subject")
        # Basic corrections invalidate review, without rewriting other row data.
        item.updated_at = timezone.now()
    ExpenseItem.objects.bulk_update(items, list(item_fields))
    if company_changed:
        claim.deductible_tax = claim.items.aggregate(total=Sum("deductible_tax"))["total"] or 0
        fields.add("deductible_tax")
    claim.revision += 1
    claim.save(update_fields=list(fields))
    after = basic_snapshot(claim)
    changes = [{"field": field, "label": label, "before": display(field, before[field]), "after": display(field, after[field])}
               for field, label in FIELDS.items() if before[field] != after[field]] + tax_changes
    ExpenseApprovalAction.objects.create(claim=claim, node=claim.current_node, node_id=node_id,
        submission_round=claim.submission_round, action="edit_basic", operation_key=key, request_digest=digest,
        actor_id=request_user_id(request), actor_name=request_user_name(request), note="修改报销基本信息，费用明细已恢复未阅",
        changes={"revision": claim.revision, "before": before, "after": after, "fields": changes,
                 "actorId": str(getattr(request, "auth_actor_user_id", "") or request_user_id(request)),
                 "actorName": str(getattr(request, "auth_actor_name", "") or request_user_name(request))})
    return claim


@csrf_exempt
@require_POST
def claim_basic_amendment(request, claim_id):
    from .views import _error
    try:
        payload, metadata, files = parse_request_payload(request)
        if metadata or files:
            raise ExpenseValidationError("基本信息修改不接受附件")
        claim = save_basic_amendment(request, claim_id, payload)
    except ExpenseClaim.DoesNotExist:
        return _error("单据不存在", status=404, code="EXPENSE_CLAIM_NOT_FOUND")
    except PermissionError as exc:
        return _error(str(exc), status=403, code="APPROVAL_NODE_PERMISSION_REQUIRED")
    except ExpenseConflictError as exc:
        return _error(str(exc), status=409, code="APPROVAL_BASIC_CONFLICT")
    except ExpenseValidationError as exc:
        return _error(str(exc), status=400, code="INVALID_EXPENSE_BASIC")
    except AuthOrgClientError as exc:
        return _error(str(exc), status=exc.status_code, code="DIRECTORY_UNAVAILABLE")
    return JsonResponse({"ok": True, "item": serialize_claim(claim, request=request)})
