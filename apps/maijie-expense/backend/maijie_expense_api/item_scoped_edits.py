"""Scoped financial, ownership and attachment corrections under the amendment lock."""
from copy import deepcopy
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.db import transaction
from django.db.models import Sum

from .invoice_requirement import invoice_details_required
from .models import ExpenseApprovalAction, ExpenseAttachment, ExpenseInvoiceReservation, ExpenseItem
from .services import ExpenseConflictError, ExpenseValidationError, decimal_value, request_user_id, request_user_name

SCOPED_FIELDS = {"net", "tax", "amount", "originalInvoiceAmount", "amountWithoutTax", "deductibleTax", "accountingBearers", "project", "files", "distance"}
RECEIPT_FIELDS = {"invoiceType", "invoiceAmount", "invoiceNo", "invoiceDate", "buyerName", "buyerNameFromCompany",
                  "taxAmount", "amountWithoutTax", "invoiceTaxMeta", "recognitionStatus", "recognitionConfidence",
                  "recognitionMissingFields", "recognitionMessage"}
FILE_FIELDS = {"receiptFiles": "receipt", "supplementFiles": "supplement", "routeFiles": "route"}


def money_state(item):
    return {field: deepcopy(getattr(item, field)) for field in
            ("amount", "invoice_amount", "amount_without_tax", "tax_amount", "deductible_tax", "requires_invoice", "cash_subject", "invoice_no", "recognition_data")}


def validate_money(values):
    if not values["requires_invoice"]:
        if values["invoice_amount"] or values["deductible_tax"]:
            raise ExpenseValidationError("无需发票的费用，发票金额和抵扣税额应为 0")
        return
    overrides = values["recognition_data"].get("approvalAmounts") or {}
    gross = Decimal(str(overrides.get("invoiceAmount", values["invoice_amount"])))
    tax = Decimal(str(overrides.get("deductibleTax", values["deductible_tax"])))
    if tax > values["amount"]:
        raise ExpenseValidationError("抵扣税额不能超过报销金额")
    if invoice_details_required(values) and values["amount"] > gross:
        raise ExpenseValidationError("报销金额不能超过发票金额")


def save_scoped_field(request, claim, item, payload, uploads, metadata, node_id, key, digest, created_files):
    from .item_amendments import AUDIT_FIELDS, audit_display, audit_snapshot, delete_files
    from .accounting_departments import normalize_accounting_department, resolve_accounting_departments, validate_expense_ownership
    from .crm_projects import resolve_item_projects
    from .services import normalize_claim_payload, serialize_item, text_value

    field, raw = {"net": "amountWithoutTax", "tax": "deductibleTax"}.get(payload["editField"], payload["editField"]), payload["items"][0]
    if field == "amountWithoutTax":
        raise ExpenseValidationError("不含税价由报销金额减抵扣税额自动计算，请修改报销金额或抵扣税额")
    if "newMatterGroup" in payload or (field != "files" and (uploads or metadata)):
        raise ExpenseValidationError("单项修改不能同时修改其他内容")
    data_key = {"originalInvoiceAmount": "invoiceAmount", "accountingBearers": "accountingDepartment", "project": "projectId"}.get(field, field)
    if field != "files" and set(raw) != {data_key}:
        raise ExpenseValidationError("单项修改不能同时修改其他内容")
    before = audit_snapshot(item, claim)
    updates = []
    if field in {"amount", "originalInvoiceAmount", "amountWithoutTax", "deductibleTax", "distance"}:
        if isinstance(raw[data_key], (bool, dict, list)):
            raise ExpenseValidationError("金额或里程格式错误")
        value = decimal_value(raw[data_key], "金额" if field != "distance" else "里程")
        if field == "distance":
            if value > Decimal("99999999.99"):
                raise ExpenseValidationError("计算里程超出有效范围")
            item.distance = value
            updates = ["distance"]
        else:
            values = money_state(item)
            if field == "amount":
                values["amount"] = value
                updates = ["amount"]
                # Keep a sole bearer carrying the full reimbursement after an amount change.
                department = values["recognition_data"].get("accountingDepartment") or {}
                bearers = department.get("bearers") or []
                if item.expense_attribution in {"department", "after_sales"} and value != item.amount and len(bearers) == 1:
                    try:
                        bearer_amount = Decimal(str(bearers[0].get("amount")))
                    except InvalidOperation:
                        bearer_amount = None
                    if bearer_amount == item.amount:
                        bearers[0]["amount"] = str(value)
                        updates.append("recognition_data")
            elif field == "originalInvoiceAmount":
                values["invoice_amount"] = value
                # The visible invoice amount is authoritative; remove only the
                # obsolete hidden gross override, retaining entered net and tax.
                values["recognition_data"].get("approvalAmounts", {}).pop("invoiceAmount", None)
                updates = ["invoice_amount", "recognition_data"]
            else:
                if not item.requires_invoice:
                    raise ExpenseValidationError("无需发票的费用请修改报销金额")
                values["recognition_data"].setdefault("approvalAmounts", {})[field] = str(value)
                values["recognition_data"]["accountingAmountsEnteredBy"] = "reviewer"
                updates = ["recognition_data"]
                if field == "deductibleTax":
                    values["deductible_tax"] = value
                    updates.append("deductible_tax")
            validate_money(values)
            for name in updates:
                setattr(item, name, values[name])
    elif field in {"accountingBearers", "project"}:
        values = {"stable_id": str(item.stable_id), "expense_attribution": item.expense_attribution, "amount": item.amount,
                  "crm_project_id": item.crm_project_id, "recognition_data": deepcopy(item.recognition_data or {})}
        if field == "accountingBearers":
            if item.expense_attribution not in {"department", "after_sales"}:
                raise ExpenseValidationError("请在部门费用中选择费用承担人")
            explicit_departments = isinstance(raw[data_key], dict) and "departments" in raw[data_key]
            selection = normalize_accounting_department(raw[data_key], "department" if explicit_departments else item.expense_attribution)
            if explicit_departments:
                values["expense_attribution"] = "department"
            stored = (item.recognition_data or {}).get("accountingDepartment") or {}
            # The bearer editor can change departments together with their
            # people and amounts. Resolve and validate the whole selection in
            # this transaction; other scoped fields remain independent.
            if "departments" in stored and item.expense_attribution == "department" and not selection:
                selection = {"id": "", "bearers": {}}
            values["recognition_data"]["accountingDepartment"] = selection
            resolve_accounting_departments(request, [values], {str(item.stable_id): item}, fallback_department_id=claim.department_id)
            validate_expense_ownership([values])
            complete = bool((values["recognition_data"].get("accountingDepartment") or {}).get("bearers"))
            updates = ["recognition_data", "expense_attribution"] if explicit_departments else ["recognition_data"]
        else:
            if item.expense_attribution != "project" or not isinstance(raw[data_key], str):
                raise ExpenseValidationError("请在项目费用中选择工程项目")
            values["crm_project_id"] = text_value(raw, data_key, "工程项目", 64)
            values["crm_project_name"] = ""
            resolve_item_projects(request, [values], {str(item.stable_id): item}, submit=False)
            complete = bool(values["crm_project_id"] and values["recognition_data"].get("projectBearers"))
            updates = ["crm_project_id", "crm_project_name", "recognition_data"]
        if complete:
            values["recognition_data"].pop("ownershipSelectionPending", None)
        else:
            values["recognition_data"]["ownershipSelectionPending"] = True
        for name in updates:
            setattr(item, name, values[name])
    else:
        if not raw or set(raw) - (FILE_FIELDS.keys() | {"receiptData"}):
            raise ExpenseValidationError("附件修改格式错误")
        if "receiptData" in raw and (not isinstance(raw["receiptData"], dict) or set(raw["receiptData"]) - RECEIPT_FIELDS):
            raise ExpenseValidationError("票据识别字段格式错误")
        if "receiptData" in raw and "receiptFiles" not in raw:
            raise ExpenseValidationError("票据识别信息必须与原始票据一起保存")
        kinds = {FILE_FIELDS[k] for k in raw if k in FILE_FIELDS}
        if any(upload["kind"] not in kinds for upload in uploads):
            raise ExpenseValidationError("上传附件超出本次修改范围")
        attachments = {entry.pk: entry for entry in item.attachments.select_for_update()}
        retained = set()
        for name, kind in FILE_FIELDS.items():
            if name not in raw:
                continue
            if not isinstance(raw[name], list):
                raise ExpenseValidationError("附件列表格式错误")
            for spec in raw[name]:
                pk = str(spec.get("id", "")) if isinstance(spec, dict) else ""
                if not pk.isdigit() or int(pk) not in attachments or int(pk) in retained or attachments[int(pk)].kind != kind:
                    raise ExpenseValidationError("附件不存在、重复或不属于这条费用")
                retained.add(int(pk))
        if "receiptData" in raw:
            prior = serialize_item(item, company=claim.company)
            receipt = {k: prior.get(k) for k in RECEIPT_FIELDS}
            receipt.update(raw["receiptData"])
            # Only receipt fields enter normalization; no ownership, subjects,
            # descriptions, dates or route fields can be rewritten by OCR.
            normalized = normalize_claim_payload({"id": claim.client_key, "company": claim.company,
                "items": [{**receipt, "stableId": str(item.stable_id), "amount": item.amount}]},
                submit=False, previous_items={str(item.stable_id): item})["items"][0]
            updates = ["invoice_type", "invoice_amount", "amount_without_tax", "tax_amount", "deductible_tax", "invoice_no", "invoice_date"]
            for name in updates:
                if name in normalized:
                    setattr(item, name, normalized[name])
            item.buyer_name = normalized["buyer_name"]
            updates += ["buyer_name", "recognition_data"]
            data = {**(item.recognition_data or {}), **normalized["recognition_data"]}
            data.pop("approvalAmounts", None)
            data.pop("accountingAmountsEnteredBy", None)
            item.recognition_data = data
        if "receiptFiles" in raw:
            # Keep entered receipt facts until explicit re-recognition; file
            # changes alone do not replace manual accounting values.
            old_ids = {pk for pk, entry in attachments.items() if entry.kind == "receipt"}
            new_ids = {pk for pk in retained if attachments[pk].kind == "receipt"}
            if old_ids != new_ids or any(upload["kind"] == "receipt" for upload in uploads):
                if "receiptData" not in raw:
                    # Retain entered receipt facts until re-recognition, but flag
                    # their provenance; final validation requires a readable file.
                    item.recognition_data = deepcopy(item.recognition_data or {})
                    item.recognition_data["recognitionStatus"] = "manual"
                    updates.append("recognition_data")
        if "receiptData" in raw:
            invoice_key = lambda number: "".join(number.upper().split())
            numbers = [item.invoice_no, *claim.items.exclude(pk=item.pk).values_list("invoice_no", flat=True)]
            keys = [invoice_key(number) for number in numbers if number]
            other = {invoice_key(number) for number in ExpenseItem.objects.exclude(claim=claim).exclude(claim__status="draft").exclude(invoice_no="").values_list("invoice_no", flat=True)}
            if len(keys) != len(set(keys)):
                raise ExpenseValidationError("同一报销单中存在重复发票")
            if set(keys) & other or ExpenseInvoiceReservation.objects.filter(invoice_key__in=keys).exclude(claim=claim).exists():
                raise ExpenseConflictError("该发票已用于其他报销单，请勿重复报销")
            ExpenseInvoiceReservation.objects.filter(claim=claim).exclude(invoice_key__in=keys).delete()
            for number in sorted(keys):
                ExpenseInvoiceReservation.objects.get_or_create(invoice_key=number, defaults={"claim": claim})
        stale = [entry for pk, entry in attachments.items() if entry.kind in kinds and pk not in retained]
        item.attachments.filter(pk__in=[entry.pk for entry in stale]).delete()
        for entry in uploads:
            upload = entry["upload"]
            attachment = ExpenseAttachment(item=item, kind=entry["kind"], original_name=Path(upload.name).name[:255],
                content_type=entry["content_type"], size=upload.size, uploaded_by=request_user_id(request))
            attachment.file.save(upload.name, upload, save=False)
            created_files.append((attachment.file.storage, attachment.file.name))
            attachment.save()
        transaction.on_commit(lambda: delete_files([(entry.file.storage, entry.file.name) for entry in stale]))
    item.save(update_fields=[*set(updates), "updated_at"])
    claim_fields = ["revision", "updated_at"]
    if "amount" in updates:
        claim.total_amount = claim.items.aggregate(total=Sum("amount"))["total"]
        claim_fields.append("total_amount")
    if "deductible_tax" in updates:
        claim.deductible_tax = claim.items.aggregate(total=Sum("deductible_tax"))["total"]
        claim_fields.append("deductible_tax")
    if field == "files" and "receiptFiles" in raw:
        claim.invoice_count = ExpenseAttachment.objects.filter(item__claim=claim, kind="receipt").count()
        claim_fields.append("invoice_count")
    claim.revision += 1
    claim.save(update_fields=claim_fields)
    after = audit_snapshot(item, claim)
    ExpenseApprovalAction.objects.create(claim=claim, node=claim.current_node, node_id=node_id,
        submission_round=claim.submission_round, operation_key=key, request_digest=digest, action="edit_item",
        actor_id=request_user_id(request), actor_name=request_user_name(request), note=f"修改第 {item.sort_order + 1} 条费用，已恢复未阅",
        changes={"itemId": str(item.pk), "stableId": str(item.stable_id), "revision": claim.revision,
            "actorId": str(getattr(request, "auth_actor_user_id", "") or request_user_id(request)),
            "actorName": str(getattr(request, "auth_actor_name", "") or request_user_name(request)),
            "before": before, "after": after, "fields": [{"field": name, "label": label,
                "before": audit_display(name, before[name], claim), "after": audit_display(name, after[name], claim)}
                for name, label in AUDIT_FIELDS.items() if before[name] != after[name]]})
    return claim
