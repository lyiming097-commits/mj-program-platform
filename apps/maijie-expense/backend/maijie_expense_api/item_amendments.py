from decimal import Decimal
"""Current-node expense corrections, without changing the applicant or workflow."""
import hashlib
import json
import logging
from pathlib import Path

from django.db import transaction
from django.db.models import Sum
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .invoice_requirement import receipt_required, invoice_details_required
from .access import can_amend_claim
from .crm_projects import CrmProjectError, resolve_item_projects
from .models import ExpenseApprovalAction, ExpenseAttachment, ExpenseClaim, ExpenseConfiguration, ExpenseInvoiceReservation, ExpenseItem
from .org_client import AuthOrgClientError
from .services import (
    ExpenseConflictError, ExpenseValidationError, attachment_file_available,
    current_workflow_node, normalize_claim_payload, parse_request_payload,
    request_user_id, request_user_name, serialize_claim, serialize_item,
    validate_attachment_uploads, text_value,
)

from .information_catalogs import category_definitions, accounting_directory
from .approval_amounts import apply_approval_amounts
from .accounting_departments import (default_department_bearer, department_ids, resolve_accounting_departments,
                                     update_ownership_departments, validate_expense_ownership)
from .item_field_edits import INDEPENDENT_FIELDS, save_independent_field

EDIT_FIELDS = {
    "accountingDepartment",
    "accountingSubject",
    "matterGroupId", "expenseAttribution", "projectId", "category", "description", "remark", "date", "amount",
    "invoiceType", "invoiceAmount", "invoiceNo", "invoiceDate", "buyerName", "buyerNameFromCompany",
    "taxAmount", "amountWithoutTax", "invoiceTaxMeta", "origin", "destination", "distance",
    "receiptFiles", "supplementFiles", "routeFiles", "recognitionStatus", "recognitionConfidence",
    "recognitionMissingFields", "recognitionMessage",
}
AUDIT_FIELDS = {
    "projectBearers": "工程项目费用承担人",
    "accountingDepartment": "归属部门及费用承担人",
    "approvalAmounts": "审核核定金额",
    "accountingSubject": "财务核算科目",
    "matterGroupId": "事项分组", "expenseAttribution": "费用归属", "projectName": "项目",
    "category": "费用类型", "description": "费用说明", "remark": "备注", "date": "费用发生日期", "amount": "报销金额",
    "invoiceType": "票种", "invoiceAmount": "发票金额", "invoiceNo": "发票号码", "invoiceDate": "开票日期",
    "buyerName": "购买方", "taxAmount": "发票税额", "amountWithoutTax": "不含税金额", "deductibleTax": "可抵扣税额",
    "origin": "出发地", "destination": "目的地", "distance": "里程", "invoiceTaxMeta": "税额计算依据",
    "receiptFiles": "原始票据", "supplementFiles": "补充附件", "routeFiles": "路线截图",
}


def audit_snapshot(item, claim):
    data = serialize_item(item, company=claim.company)
    return {key: ([{"id": entry["id"], "name": entry["name"]} for entry in data[key]]
                  if key.endswith("Files") else data.get(key)) for key in AUDIT_FIELDS}


def audit_display(key, value, claim):
    if key == "projectBearers":
        return "、".join(person["name"] for person in value or []) or "未填写"
    if key == "accountingDepartment":
        if not value:
            return "未填写"
        if "bearers" in value:
            names = "、".join(
                (person["name"] if value.get("departments") else
                 " · ".join(filter(None, [person.get("departmentName"), person["name"]])))
                + (f" ¥{person['amount']}" if person.get("amount") is not None else "")
                for person in value["bearers"]
            )
            departments = "、".join(row["name"] for row in value.get("departments", [])) or value.get("name")
            return " · ".join(filter(None, [departments, f"承担人：{names or '未选择'}"]))
        return f"{value.get('name', '')} · 主管：{value.get('managerName') or '未设置负责人'}"
    if key == "matterGroupId":
        return next((group["name"] for group in claim.matter_groups if group["id"] == value), "未分组")
    if key == "expenseAttribution":
        return dict(ExpenseItem.ATTRIBUTION_CHOICES).get(value, "未填写")
    if key.endswith("Files"):
        return "、".join(entry["name"] for entry in value) or "无"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value) if value not in (None, "") else "未填写"


def delete_files(entries):
    for storage, name in entries:
        try:
            storage.delete(name)
        except OSError:
            logging.getLogger(__name__).exception("Expense attachment cleanup failed")


def save_category_only(request, claim, item, payload, uploads, metadata, node_id, key, digest):
    # Only the server-owned row supplies the financial context. A configured
    # relationship follows a changed category; an unmapped category retains
    # the existing subject.
    if set(payload["items"][0]) != {"category"} or uploads or metadata or "newMatterGroup" in payload:
        raise ExpenseValidationError("修改费用类型时不能同时修改其他内容")
    category = text_value(payload["items"][0], "category", "费用类型", 64, required=True)
    allowed = {row["name"] for row in category_definitions(for_new=True) if row.get("enabled") is not False}
    if category != item.category and category not in allowed:
        raise ExpenseValidationError("费用类型未启用或不存在")
    before = audit_snapshot(item, claim)
    item.recognition_data = {**(item.recognition_data or {}),
                             "calculationCategory": (item.recognition_data or {}).get("calculationCategory", item.category)}
    item.category = category
    if category != before['category']:
        mapped_subject = accounting_directory()['expenseAccountingSubjectDefaults'].get(category)
        if mapped_subject:
            item.accounting_subject = mapped_subject
    item.save(update_fields=["category", "accounting_subject", "recognition_data", "updated_at"])
    claim.revision += 1
    claim.save(update_fields=["revision", "updated_at"])
    after = audit_snapshot(item, claim)
    ExpenseApprovalAction.objects.create(
        claim=claim, node=claim.current_node, node_id=node_id, submission_round=claim.submission_round,
        operation_key=key, request_digest=digest, action="edit_item", actor_id=request_user_id(request),
        actor_name=request_user_name(request), note=f"修改第 {item.sort_order + 1} 条费用类型，已恢复未阅",
        changes={"itemId": str(item.pk), "stableId": str(item.stable_id), "revision": claim.revision,
                 "actorId": str(getattr(request, "auth_actor_user_id", "") or request_user_id(request)),
                 "actorName": str(getattr(request, "auth_actor_name", "") or request_user_name(request)),
                 "before": before, "after": after,
                 "fields": [{"field": field, "label": label, "before": before[field], "after": after[field]}
                            for field, label in [('category', '费用类型'), ('accountingSubject', '财务核算科目')]
                            if before[field] != after[field]]},
    )
    return claim


def save_ownership_only(request, claim, item, payload, uploads, metadata, node_id, key, digest):
    raw = payload["items"][0]
    if "expenseAttribution" not in raw or set(raw) - {"expenseAttribution", "departments", "bearerIds"} or uploads or metadata or "newMatterGroup" in payload:
        raise ExpenseValidationError("修改费用归属时不能同时修改其他内容")
    attribution = raw["expenseAttribution"]
    if attribution not in ("department", "project"):
        raise ExpenseValidationError("费用归属只能选择部门费用或项目费用")
    if "departments" in raw and attribution != "department":
        raise ExpenseValidationError("只有部门费用可以选择归属部门")
    if "bearerIds" in raw and (attribution != "department" or "departments" not in raw or raw["bearerIds"] is None):
        raise ExpenseValidationError("选择费用承担人时必须指定归属部门")
    before = audit_snapshot(item, claim)
    data = dict(item.recognition_data or {})
    if item.expense_attribution != attribution:
        # Converting a legacy department label retains its independently chosen
        # bearers. A change of ownership kind clears incompatible associations.
        if not (attribution == "department" and item.expense_attribution == "after_sales"
                and (data.get("accountingDepartment") or {}).get("id")):
            data.pop("accountingDepartment", None)
        data.pop("projectBearers", None)
        data["ownershipSelectionPending"] = True
        item.crm_project_id = item.crm_project_name = ""
    department = data.get("accountingDepartment") or {}
    if "departments" in raw:
        data["accountingDepartment"] = update_ownership_departments(request, claim, item, department_ids(raw["departments"]), department,
                                                                   bearer_ids=raw.get("bearerIds"))
        if data["accountingDepartment"]["bearers"]:
            data.pop("ownershipSelectionPending", None)
        else:
            data["ownershipSelectionPending"] = True
    elif attribution == "department" and "departments" not in department and not department.get("bearers"):
        bearer = default_department_bearer(request, claim, item.amount)
        if bearer:
            data["accountingDepartment"] = {"bearers": [bearer]}
            data.pop("ownershipSelectionPending", None)
    item.recognition_data = data
    item.expense_attribution = attribution
    item.save(update_fields=["expense_attribution", "crm_project_id", "crm_project_name", "recognition_data", "updated_at"])
    claim.revision += 1
    claim.save(update_fields=["revision", "updated_at"])
    after = audit_snapshot(item, claim)
    ExpenseApprovalAction.objects.create(
        claim=claim, node=claim.current_node, node_id=node_id, submission_round=claim.submission_round,
        operation_key=key, request_digest=digest, action="edit_item", actor_id=request_user_id(request),
        actor_name=request_user_name(request), note=f"修改第 {item.sort_order + 1} 条费用归属，已恢复未阅",
        changes={"itemId": str(item.pk), "stableId": str(item.stable_id), "revision": claim.revision,
                 "actorId": str(getattr(request, "auth_actor_user_id", "") or request_user_id(request)),
                 "actorName": str(getattr(request, "auth_actor_name", "") or request_user_name(request)),
                 "before": before, "after": after,
                 "fields": [{"field": field, "label": label, "before": audit_display(field, before[field], claim),
                             "after": audit_display(field, after[field], claim)}
                            for field, label in AUDIT_FIELDS.items() if before[field] != after[field]]},
    )
    return claim


def save_amendment(request, claim_id, item_id, payload, metadata, files, created_files):
    with transaction.atomic():
        guard, _ = ExpenseConfiguration.objects.get_or_create(key="claim-write-lock", defaults={"data": {}})
        ExpenseConfiguration.objects.select_for_update().get(pk=guard.pk)
        claim = ExpenseClaim.objects.select_for_update().get(pk=claim_id)
        if not can_amend_claim(request, claim):
            raise PermissionError("仅管理员或当前待审核人员可修改审核中的费用；其他已提交人员请先撤回")
        item = ExpenseItem.objects.select_for_update().get(pk=item_id, claim=claim)
        node_id = str(current_workflow_node(claim).get("id") or "")
        key = payload.get("operationKey")
        if (not isinstance(key, str) or not key.strip() or len(key) > 80
                or any(type(payload.get(field)) is not int or payload[field] < 0 for field in ("revision", "submissionRound"))
                or not isinstance(payload.get("items"), list) or len(payload["items"]) != 1
                or not isinstance(payload["items"][0], dict)):
            raise ExpenseValidationError("修改数据格式错误，请重新打开费用详情")
        uploads = validate_attachment_uploads(files, metadata, 1)
        file_digests = []
        for upload in uploads:
            checksum = hashlib.sha256()
            for chunk in upload["upload"].chunks():
                checksum.update(chunk)
            upload["upload"].seek(0)
            file_digests.append([upload["field"], upload["upload"].name, checksum.hexdigest()])
        digest = hashlib.sha256(json.dumps([item_id, payload, metadata, file_digests], sort_keys=True).encode()).hexdigest()
        previous = claim.approval_actions.filter(operation_key=key).first()
        if previous:
            if previous.action != "edit_item" or previous.actor_id != request_user_id(request) or previous.request_digest != digest:
                raise ExpenseConflictError("操作编号已被使用，请重新打开费用详情")
            return claim
        if (payload["revision"] != claim.revision or payload.get("nodeId") != node_id
                or payload["submissionRound"] != claim.submission_round
                or payload.get("itemVersion") != item.updated_at.isoformat()):
            raise ExpenseConflictError("费用或审批节点已变化，本次未保存。请保留修改内容并重新打开单据核对")

        if payload.get("editField") == "category":
            return save_category_only(request, claim, item, payload, uploads, metadata, node_id, key, digest)
        if payload.get("editField") == "accountingDepartment":
            return save_ownership_only(request, claim, item, payload, uploads, metadata, node_id, key, digest)
        if isinstance(payload.get("editField"), str) and payload["editField"] in INDEPENDENT_FIELDS:
            return save_independent_field(request, claim, item, payload, uploads, metadata, node_id, key, digest)
        from .item_scoped_edits import SCOPED_FIELDS, save_scoped_field
        if isinstance(payload.get("editField"), str) and payload["editField"] in SCOPED_FIELDS:
            return save_scoped_field(request, claim, item, payload, uploads, metadata, node_id, key, digest, created_files)
        if "editField" in payload:
            raise ExpenseValidationError("不支持的单项修改字段")

        before = audit_snapshot(item, claim)
        raw = {**serialize_item(item, company=claim.company),
               **{k: v for k, v in payload["items"][0].items() if k in EDIT_FIELDS}, "stableId": str(item.stable_id)}
        # A legacy full-row request omitting the field must retain the stored
        # value. New clients send an explicit blank when they intend a fillable
        # category change, while the category-only endpoint handles its own
        # defaulting.
        if "accountingSubject" not in payload["items"][0]:
            raw.pop("accountingSubject", None)
        adding_group = "newMatterGroup" in payload
        groups = claim.matter_groups or []
        if adding_group:
            group = payload["newMatterGroup"]
            if not isinstance(group, dict) or not raw.get("matterGroupId") or raw["matterGroupId"] != group.get("id"):
                raise ExpenseValidationError("新事项分组必须关联本次修改的费用")
            groups = [*groups, group]
        normalized_claim = normalize_claim_payload({
            "id": claim.client_key, "reason": claim.reason, "company": claim.company,
            "bearer": claim.bearer, "bearerDepartment": claim.bearer_department,
            "travelDays": claim.travel_days, "matterGroups": groups, "items": [raw],
        }, submit=True, previous_items={str(item.stable_id): item})
        normalized = normalized_claim["items"][0]
        source_fields = ("invoiceType", "invoiceAmount", "amountWithoutTax", "taxAmount", "buyerName", "invoiceNo", "invoiceTaxMeta", "receiptFiles")
        prior = serialize_item(item, company=claim.company)
        original_changed = any(raw.get(field) != prior.get(field) for field in source_fields)
        requested_amounts = payload["items"][0].get("approvalAmounts", {})
        if original_changed and requested_amounts == prior.get("approvalAmounts", {}):
            requested_amounts = {}
        normalized["recognition_data"].pop("approvalAmounts", None)
        apply_approval_amounts(normalized, {} if original_changed else prior, requested_amounts)
        # An unchanged project association retains its authorized saved snapshot;
        # selecting another project must be checked with the reviewer's own CRM session.
        resolve_item_projects(request, [normalized], {str(item.stable_id): item}, submit=False)
        resolve_accounting_departments(request, [normalized], {str(item.stable_id): item}, submit=False, fallback_department_id=claim.department_id)
        # Legacy full-row edits retain the independent-field contract. Allocation
        # completeness is required when editing bearers and at final approval.
        validate_expense_ownership([normalized], validate_allocation=(
            normalized["recognition_data"].get("accountingDepartment") != (item.recognition_data or {}).get("accountingDepartment")))
        normalized["recognition_data"].pop("ownershipSelectionPending", None)
        retained_specs = normalized.pop("existing_attachments")
        attachments = {entry.pk: entry for entry in item.attachments.select_for_update()}
        for spec in retained_specs:
            if spec["id"] not in attachments or attachments[spec["id"]].kind != spec["kind"]:
                raise ExpenseValidationError("附件不存在或不属于这条费用，请重新打开核对")
        if receipt_required(normalized):
            receipts = [attachments[spec["id"]] for spec in retained_specs if spec["kind"] == "receipt"]
            if not any(entry["kind"] == "receipt" for entry in uploads) and not any(attachment_file_available(entry) for entry in receipts):
                raise ExpenseValidationError("费用缺少可读取的原始票据，请重新上传")
        if invoice_details_required(normalized):
            if normalized["amount"] > Decimal(normalized["recognition_data"].get("approvalAmounts", {}).get("invoiceAmount", normalized["invoice_amount"])):
                raise ExpenseValidationError("报销金额不能超过发票价税合计")

        invoice_key = lambda number: "".join(number.upper().split())
        numbers = [normalized["invoice_no"], *claim.items.exclude(pk=item.pk).values_list("invoice_no", flat=True)]
        keys = [invoice_key(number) for number in numbers if number]
        if len(keys) != len(set(keys)):
            raise ExpenseValidationError("同一报销单中存在重复发票，请核对原始票据")
        other_keys = {invoice_key(number) for number in ExpenseItem.objects.exclude(claim=claim)
                      .exclude(claim__status="draft").exclude(invoice_no="").values_list("invoice_no", flat=True)}
        if set(keys) & other_keys or ExpenseInvoiceReservation.objects.filter(invoice_key__in=keys).exclude(claim=claim).exists():
            raise ExpenseConflictError("该发票已用于其他报销单，请勿重复报销")
        for field, value in normalized.items():
            if field not in {"stable_id", "sort_order"}:
                setattr(item, field, value)
        item.save()  # updated_at invalidates the previous review, retaining its audit.
        retained_ids = {spec["id"] for spec in retained_specs}
        stale = [entry for pk, entry in attachments.items() if pk not in retained_ids]
        item.attachments.filter(pk__in=[entry.pk for entry in stale]).delete()
        for entry in uploads:
            upload = entry["upload"]
            attachment = ExpenseAttachment(item=item, kind=entry["kind"], original_name=Path(upload.name).name[:255],
                                           content_type=entry["content_type"], size=upload.size, uploaded_by=request_user_id(request))
            attachment.file.save(upload.name, upload, save=False)
            created_files.append((attachment.file.storage, attachment.file.name))
            attachment.save()
        ExpenseInvoiceReservation.objects.filter(claim=claim).exclude(invoice_key__in=keys).delete()
        for value in sorted(keys):
            ExpenseInvoiceReservation.objects.get_or_create(invoice_key=value, defaults={"claim": claim})
        totals = claim.items.aggregate(amount=Sum("amount"), tax=Sum("deductible_tax"))
        claim.total_amount, claim.deductible_tax = totals["amount"], totals["tax"]
        claim.invoice_count = ExpenseAttachment.objects.filter(item__claim=claim, kind="receipt").count()
        claim.revision += 1
        update_fields = ["total_amount", "deductible_tax", "invoice_count", "revision", "updated_at"]
        if adding_group:
            claim.matter_groups = normalized_claim["matter_groups"]
            update_fields.append("matter_groups")
        claim.save(update_fields=update_fields)
        after = audit_snapshot(item, claim)
        changes = [{"field": field, "label": label, "before": audit_display(field, before[field], claim),
                    "after": audit_display(field, after[field], claim)}
                   for field, label in AUDIT_FIELDS.items() if before[field] != after[field]]
        ExpenseApprovalAction.objects.create(
            claim=claim, node=claim.current_node, node_id=node_id, submission_round=claim.submission_round,
            operation_key=key, request_digest=digest, action="edit_item", actor_id=request_user_id(request),
            actor_name=request_user_name(request), note=f"修改第 {item.sort_order + 1} 条费用，已重新核算并恢复未阅",
            changes={"itemId": str(item.pk), "stableId": str(item.stable_id), "revision": claim.revision,
                     "actorId": str(getattr(request, "auth_actor_user_id", "") or request_user_id(request)),
                     "actorName": str(getattr(request, "auth_actor_name", "") or request_user_name(request)),
                     "before": before, "after": after, "fields": changes},
        )
        transaction.on_commit(lambda: delete_files([(entry.file.storage, entry.file.name) for entry in stale]))
        return claim


@csrf_exempt
@require_POST
def item_amendment(request, claim_id, item_id):
    from .views import _error
    created_files = []
    try:
        payload, metadata, files = parse_request_payload(request)
        claim = save_amendment(request, claim_id, item_id, payload, metadata, files, created_files)
    except Exception as exc:
        delete_files(created_files)
        if isinstance(exc, (ExpenseClaim.DoesNotExist, ExpenseItem.DoesNotExist)):
            return _error("单据或费用明细不存在", status=404, code="EXPENSE_ITEM_NOT_FOUND")
        if isinstance(exc, PermissionError):
            return _error(str(exc), status=403, code="APPROVAL_NODE_PERMISSION_REQUIRED")
        if isinstance(exc, ExpenseConflictError):
            return _error(str(exc), status=409, code="APPROVAL_ITEM_CONFLICT")
        if isinstance(exc, ExpenseValidationError):
            return _error(str(exc), status=400, code="INVALID_EXPENSE_ITEM")
        if isinstance(exc, (CrmProjectError, AuthOrgClientError)):
            return _error(str(exc), status=exc.status_code, code="DIRECTORY_UNAVAILABLE")
        raise
    return JsonResponse({"ok": True, "item": serialize_claim(claim, request=request)})
