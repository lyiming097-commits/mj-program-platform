from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
import json
import math
import uuid

from django.db import transaction
from django.utils import timezone

from .invoice_requirement import receipt_required, invoice_details_required
from .other_invoice_tax import NEW_TYPES, ROAD_WATER, normalize_other_tax, other_formula
from .rail_invoice_tax import INVOICE_TAX_RULES_VERSION, RAIL_PAPER, normalize_tax_meta, reconcile_invoice_tax, paper_formula_eligible
from .defaults import category_document_type, default_configuration
from .expense_categories import effective_categories, historical_category_definitions, NON_DEDUCTIBLE_CATEGORIES
from .models import ExpenseApprovalAction, ExpenseAttachment, ExpenseClaim, ExpenseClaimCcRecord, ExpenseConfiguration, ExpenseItem, ExpenseRoleAssignment, ExpenseInvoiceReservation, ExpensePaymentRecord
from .access import organization, identity_department, employee_departments, is_admin, role_members, module_access_ids
from .assignment_rules import department_managers
from .invoice_buyer import invoice_buyer_error
from .crm_projects import resolve_item_projects
from .item_reviews import reviews_for_claim, review_state
from .accounting_subjects import ACCOUNTING_SUBJECT_DEFAULTS, ACCOUNTING_SUBJECT_NAMES


MAX_FILE_SIZE = 20 * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".ofd", ".jpg", ".jpeg", ".png", ".xls", ".xlsx"}
ATTACHMENT_CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".ofd": "application/ofd",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
ALLOWED_ATTACHMENT_KINDS = {
    ExpenseAttachment.KIND_RECEIPT,
    ExpenseAttachment.KIND_SUPPLEMENT,
    ExpenseAttachment.KIND_ROUTE,
}
ATTACHMENT_LIST_KEYS = {
    "receiptFiles": ExpenseAttachment.KIND_RECEIPT,
    "supplementFiles": ExpenseAttachment.KIND_SUPPLEMENT,
    "routeFiles": ExpenseAttachment.KIND_ROUTE,
}

INVOICE_TYPE_VAT_ORDINARY = "增值税电子普通发票"
INVOICE_TYPE_VAT_SPECIAL = "增值税专用发票"
INVOICE_TYPE_RAIL = "铁路电子客票"
INVOICE_TYPE_RAIL_REFUND = "铁路电子客票（退票费）"
INVOICE_TYPE_AIR = "航空运输电子客票"
INVOICE_TYPE_TOLL = "通行费电子普通发票"
INVOICE_TYPE_OTHER = "其他票据"
INVOICE_TYPES = {
    *NEW_TYPES,
    INVOICE_TYPE_VAT_ORDINARY,
    INVOICE_TYPE_VAT_SPECIAL,
    INVOICE_TYPE_RAIL,
    RAIL_PAPER,
    INVOICE_TYPE_RAIL_REFUND,
    INVOICE_TYPE_AIR,
    INVOICE_TYPE_TOLL,
    INVOICE_TYPE_OTHER,
}
DEDUCTIBLE_INVOICE_TYPES = {
    *NEW_TYPES,
    INVOICE_TYPE_VAT_SPECIAL,
    INVOICE_TYPE_RAIL,
    RAIL_PAPER,
    INVOICE_TYPE_AIR,
    INVOICE_TYPE_TOLL,
}
NON_DEDUCTIBLE_EXPENSE_CATEGORIES = NON_DEDUCTIBLE_CATEGORIES


class ExpenseValidationError(ValueError):
    pass


class ExpenseConflictError(ExpenseValidationError):
    pass


def _money(value) -> Decimal:
    try:
        return Decimal(str(value or "0")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError):
        return Decimal("0.00")


def normalize_invoice_type(value, category: str = "") -> str:
    invoice_type = str(value or "").strip()
    if invoice_type in INVOICE_TYPES:
        return invoice_type
    if category == "飞机":
        return INVOICE_TYPE_AIR
    if category in {"火车", "高铁票"}:
        return INVOICE_TYPE_RAIL
    return ""


def _company_key(value: str) -> str:
    return (
        str(value or "")
        .replace("有限责任公司", "有限公司")
        .replace("（", "")
        .replace("）", "")
        .replace("(", "")
        .replace(")", "")
        .replace(" ", "")
        .strip()
        .upper()
    )


def invoice_deduction_result(
    *,
    category: str,
    company: str,
    invoice_type: str,
    invoice_no: str,
    buyer_name: str,
    invoice_amount,
    amount_without_tax,
    tax_amount,
    requires_invoice: bool = True,
    tax_meta=None,
    description: str = "",
) -> dict:
    normalized_type = normalize_invoice_type(invoice_type, category)
    gross = max(Decimal("0.00"), _money(invoice_amount))
    tax = None if tax_amount in {None, ""} else max(Decimal("0.00"), _money(tax_amount))
    untaxed = None if amount_without_tax in {None, ""} else max(Decimal("0.00"), _money(amount_without_tax))
    if untaxed is None and tax is not None and gross >= tax and normalize_tax_meta(tax_meta)["netSource"] != "manual":
        untaxed = gross - tax

    result = {
        "invoice_type": normalized_type,
        "invoice_amount": gross,
        "amount_without_tax": untaxed,
        "tax_amount": tax,
        "deductible_tax": Decimal("0.00"),
        "status_code": "non_deductible",
        "status": "不可抵扣",
        "reason": "该票据不属于当前自动抵扣范围",
        "submission_error": "",
    }
    if not requires_invoice:
        return {**result, "status_code": "not_applicable", "status": "不涉及抵扣", "reason": "该费用无需发票"}
    missing_invoice = []
    if not str(invoice_no or "").strip():
        missing_invoice.append("请填写发票号码")
    if not normalized_type:
        missing_invoice.append("请选择票种")
    if gross <= 0:
        missing_invoice.append("发票价税合计需大于0")
    if missing_invoice:
        reason = "；".join(missing_invoice)
        return {**result, "status_code": "pending", "status": "待补充", "reason": reason,
                "submission_error": reason if normalized_type == INVOICE_TYPE_VAT_SPECIAL else ""}
    # Validate the buyer independently of deductible usage; a category change cannot bypass it.
    if normalized_type == INVOICE_TYPE_VAT_SPECIAL:
        if not str(buyer_name or "").strip():
            reason = "增值税专票需要补充购买方名称"
            return {**result, "status_code": "pending", "status": "待补充", "reason": reason, "submission_error": reason}
        if _company_key(buyer_name) != _company_key(company):
            reason = "购买方名称与报销公司抬头不一致"
            return {**result, "reason": reason, "submission_error": reason}
    if normalized_type == INVOICE_TYPE_RAIL_REFUND:
        return {**result, "reason": "铁路退票费不按客票票价自动抵扣，可抵扣税额为0；如有其他抵扣凭证，请由财务核对"}
    if normalized_type not in DEDUCTIBLE_INVOICE_TYPES:
        return result
    if category in NON_DEDUCTIBLE_EXPENSE_CATEGORIES:
        return {**result, "reason": "餐饮、招待、福利或娱乐等直接消费项目不抵扣"}
    meta = normalize_tax_meta(tax_meta)
    other = normalize_other_tax(meta.get("otherTax"))
    if meta.get("otherTax") and other["rate"] in {"exempt", "non_taxable"}:
        return {**result, "reason": "免税或不征税票据不抵扣"}
    if normalized_type == INVOICE_TYPE_TOLL and meta["taxSource"] == "vat_rate_formula":
        return {**result, "status_code": "pending", "status": "待补充", "reason": "通行费按票面列明税额抵扣，请核对并填写票面税额"}
    if normalized_type == INVOICE_TYPE_AIR and meta.get("otherTax"):
        air_reason = ""
        if meta["formulaBlocked"]:
            air_reason = "票面识别校验未通过，已暂停自动抵扣；请核对原始航空票据后重新识别"
        elif not other["airElectronicConfirmed"]:
            air_reason = "请在税额计算依据中确认是否为数电航空电子行程单"
        elif not other["domesticBusinessConfirmed"]:
            air_reason = "请在税额计算依据中确认本单位员工或劳务派遣员工的国内公务出行条件"
        if air_reason:
            return {**result, "status_code": "pending", "status": "待补充", "reason": air_reason}
    calculated = other_formula(normalized_type, category, gross, meta, description=description)
    if normalized_type in NEW_TYPES and not calculated:
        return {**result, "status_code": "pending", "status": "待补充", "reason": "请核对实名信息、实际出行日期和国内公务出行条件" if normalized_type == ROAD_WATER else "请核对为桥、闸通行费发票，财政票据不适用"}
    if tax is None:
        reason = ("税额未确认，请补充实名纸质客票及乘车日期信息，或按票面／查验结果填写" if normalized_type == RAIL_PAPER else
                  "税额未确认，请在费用明细中核对票种及票价，或按票面／查验结果填写" if normalized_type == INVOICE_TYPE_RAIL else
                  "税额未确认，请按票面或查验结果填写")
        return {**result, "status_code": "pending", "status": "待补充", "reason": reason,
                "submission_error": reason if normalized_type == INVOICE_TYPE_VAT_SPECIAL else ""}
    if tax == 0:
        return {**result, "reason": "已填写税额为0，可抵扣税额为0"}
    if normalized_type == RAIL_PAPER and not paper_formula_eligible(normalized_type, category, gross, normalize_tax_meta(tax_meta), description=description):
        return {**result, "status_code": "pending", "status": "待补充", "reason": "纸质客票的实名信息或乘车日期不满足自动抵扣条件，请由财务核对"}
    missing_tax = []
    if untaxed is None or untaxed <= 0:
        missing_tax.append("发票不含税金额需大于0")
    if missing_tax:
        reason = "；".join(missing_tax)
        return {**result, "status_code": "pending", "status": "待补充", "reason": reason,
                "submission_error": reason if normalized_type == INVOICE_TYPE_VAT_SPECIAL else ""}
    return {
        **result,
        "deductible_tax": min(tax, gross, calculated[0] if normalized_type in NEW_TYPES else gross),
        "status_code": "deductible",
        "status": "可抵扣",
        "reason": "票种和税务字段满足自动抵扣规则，最终以财务审核为准",
    }


def request_user_id(request) -> str:
    return str(getattr(request, "auth_user_id", "") or "").strip()


def request_user_name(request) -> str:
    return str(getattr(request, "auth_user_name", "") or "").strip() or request_user_id(request)


def can_approve(request) -> bool:
    from .access import can_approve as check
    return check(request)


def can_approve_status(request, status: str) -> bool:
    if bool(getattr(request, "auth_can_use_system_admin", False)):
        return True
    roles = set(ExpenseRoleAssignment.objects.filter(user_id=request_user_id(request)).values_list("role", flat=True))
    if ExpenseRoleAssignment.ROLE_ADMIN in roles:
        return True
    if status == ExpenseClaim.STATUS_APPROVING:
        return ExpenseRoleAssignment.ROLE_APPROVER in roles
    if status in {ExpenseClaim.STATUS_FINANCE, ExpenseClaim.STATUS_PAYMENT}:
        return ExpenseRoleAssignment.ROLE_FINANCE in roles
    return False


def current_workflow_node(claim: ExpenseClaim) -> dict:
    workflow = claim.workflow_snapshot if isinstance(claim.workflow_snapshot, list) else []
    index = int(claim.workflow_index or 0)
    if 0 <= index < len(workflow) and isinstance(workflow[index], dict):
        return workflow[index]
    return {}


def can_approve_claim(request, claim: ExpenseClaim) -> bool:
    from .access import can_approve_claim as check
    return check(request, claim)


def can_view_approval_claim(request, claim: ExpenseClaim) -> bool:
    from .access import can_view_approval_claim as check
    return check(request, claim)


def can_view_cc(request) -> bool:
    if bool(getattr(request, "auth_can_use_system_admin", False)):
        return True
    return request_user_id(request) in role_members(request, "cc") or ExpenseClaimCcRecord.objects.filter(recipient_id=request_user_id(request)).exists()


def cc_recipients(node: dict) -> list[tuple[str, str]]:
    assignee_ids = [str(item).strip() for item in node.get("assigneeIds", []) if str(item).strip()]
    assignee_names = [str(item).strip() for item in node.get("assigneeNames", []) if str(item).strip()]
    if assignee_ids:
        return [(user_id, assignee_names[index] if index < len(assignee_names) else user_id) for index, user_id in enumerate(assignee_ids)]
    if "assignmentSource" in node:
        return []
    if node.get("type") != "cc" and str(node.get("owner") or "").strip() not in {"抄送人", "抄送"}:
        return []
    return list(ExpenseRoleAssignment.objects.filter(role=ExpenseRoleAssignment.ROLE_CC).values_list("user_id", "user_name"))


def record_cc_node(claim: ExpenseClaim, node: dict) -> None:
    node_id = str(node.get("id") or node.get("name") or "cc")[:64]
    node_name = str(node.get("name") or "抄送")[:128]
    recipients = cc_recipients(node)
    ExpenseClaimCcRecord.objects.bulk_create([
        ExpenseClaimCcRecord(
            claim=claim,
            node_id=node_id,
            submission_round=claim.submission_round,
            node_name=node_name,
            recipient_id=recipient_id,
            recipient_name=str(recipient_name or recipient_id)[:128],
        )
        for recipient_id, recipient_name in recipients
        if recipient_id
    ], ignore_conflicts=True)


def decimal_value(value, label: str, *, minimum: Decimal = Decimal("0")) -> Decimal:
    try:
        parsed = Decimal(str(value or "0")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise ExpenseValidationError(f"{label}格式错误") from None
    if not parsed.is_finite() or parsed > Decimal("9999999999.99"):
        raise ExpenseValidationError(f"{label}超出有效范围")
    if parsed < minimum:
        raise ExpenseValidationError(f"{label}不能小于 {minimum}")
    return parsed


def optional_decimal_value(value, label: str) -> Decimal | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return decimal_value(value, label)


def text_value(payload: dict, key: str, label: str, max_length: int, *, required: bool = False) -> str:
    value = str(payload.get(key) or "").strip()
    if required and not value:
        raise ExpenseValidationError(f"{label}不能为空")
    if len(value) > max_length:
        raise ExpenseValidationError(f"{label}不能超过 {max_length} 个字符")
    return value


def date_value(value, label: str) -> date:
    try:
        return date.fromisoformat(str(value or ""))
    except ValueError:
        raise ExpenseValidationError(f"{label}格式应为 YYYY-MM-DD") from None


def parse_request_payload(request) -> tuple[dict, list[dict], dict]:
    if request.content_type and request.content_type.startswith("multipart/form-data"):
        try:
            payload = json.loads(request.POST.get("payload") or "{}")
            attachments = json.loads(request.POST.get("attachments") or "[]")
        except json.JSONDecodeError:
            raise ExpenseValidationError("上传数据 JSON 格式错误") from None
        if not isinstance(payload, dict) or not isinstance(attachments, list):
            raise ExpenseValidationError("上传数据格式错误")
        return payload, attachments, request.FILES
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ExpenseValidationError("请求 JSON 格式错误") from None
    if not isinstance(payload, dict):
        raise ExpenseValidationError("请求数据必须是对象")
    return payload, [], {}


def validate_attachment_uploads(files, metadata: list[dict], item_count: int) -> list[dict]:
    referenced_fields = set()
    normalized = []
    for raw in metadata:
        if not isinstance(raw, dict):
            raise ExpenseValidationError("附件元数据格式错误")
        field = str(raw.get("field") or "").strip()
        kind = str(raw.get("kind") or "").strip()
        try:
            item_index = int(raw.get("itemIndex"))
        except (TypeError, ValueError):
            raise ExpenseValidationError("附件费用序号格式错误") from None
        if field not in files or field in referenced_fields:
            raise ExpenseValidationError("附件字段缺失或重复")
        if item_index < 0 or item_index >= item_count:
            raise ExpenseValidationError("附件费用序号越界")
        if kind not in ALLOWED_ATTACHMENT_KINDS:
            raise ExpenseValidationError("附件类型不支持")
        upload = files[field]
        extension = Path(upload.name).suffix.lower()
        if extension not in ALLOWED_EXTENSIONS:
            raise ExpenseValidationError(f"不支持的附件格式：{extension or '无扩展名'}")
        if upload.size <= 0 or upload.size > MAX_FILE_SIZE:
            raise ExpenseValidationError("单个附件大小必须在 1B 到 20MB 之间")
        header = upload.read(16)
        upload.seek(0)
        signatures = {
            ".pdf": lambda value: value.startswith(b"%PDF-"),
            ".png": lambda value: value.startswith(b"\x89PNG\r\n\x1a\n"),
            ".jpg": lambda value: value.startswith(b"\xff\xd8\xff"),
            ".jpeg": lambda value: value.startswith(b"\xff\xd8\xff"),
            ".xls": lambda value: value.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"),
            ".xlsx": lambda value: value.startswith(b"PK\x03\x04"),
            ".ofd": lambda value: value.startswith(b"PK\x03\x04"),
        }
        if not signatures[extension](header):
            raise ExpenseValidationError(f"附件文件内容与扩展名不匹配：{extension}")
        referenced_fields.add(field)
        normalized.append({
            "field": field,
            "kind": kind,
            "item_index": item_index,
            "upload": upload,
            "content_type": ATTACHMENT_CONTENT_TYPES[extension],
        })
    if set(files) != referenced_fields:
        raise ExpenseValidationError("存在未声明的上传文件")
    return normalized


def normalize_recognition_data(raw: dict) -> dict:
    from .accounting_departments import normalize_accounting_department
    keys = ("recognitionStatus", "recognitionConfidence", "recognitionMissingFields", "recognitionMessage", "buyerNameFromCompany", "invoiceTaxMeta", "accountingDepartment")
    if not any(key in raw for key in keys):
        return {}
    status = text_value(raw, "recognitionStatus", "识别状态", 16) or "idle"
    if status == "recognizing":
        raise ExpenseValidationError("票据仍在识别中，请等待识别结束后保存")
    if status not in {"idle", "manual", "recognized", "partial", "failed"}:
        raise ExpenseValidationError("识别状态无效")
    try:
        confidence = float(raw.get("recognitionConfidence") or 0)
    except (TypeError, ValueError):
        raise ExpenseValidationError("识别完整度必须是有效数字") from None
    if not math.isfinite(confidence) or not 0 <= confidence <= 100:
        raise ExpenseValidationError("识别完整度必须在0到100之间")
    missing = raw.get("recognitionMissingFields")
    missing = [] if missing is None else missing
    if not isinstance(missing, list) or len(missing) > 16 or any(not isinstance(field, str) or len(field) > 64 for field in missing):
        raise ExpenseValidationError("识别缺项说明格式无效")
    buyer_default = raw.get("buyerNameFromCompany", False)
    if not isinstance(buyer_default, bool):
        raise ExpenseValidationError("购买方默认来源标记必须是布尔值")
    return {
        "recognitionStatus": status,
        "recognitionConfidence": confidence,
        "recognitionMissingFields": missing,
        "recognitionMessage": text_value(raw, "recognitionMessage", "识别提示", 1000),
        "buyerNameFromCompany": buyer_default,
        **({"invoiceTaxMeta": normalize_tax_meta(raw["invoiceTaxMeta"])} if "invoiceTaxMeta" in raw else {}),
        **({"accountingDepartment": normalize_accounting_department(raw["accountingDepartment"], raw.get("expenseAttribution"))} if "accountingDepartment" in raw else {}),
    }


def resolve_claim_identities(request, payload, claim, *, submit):
    directory = None

    def rows_for(kind):
        nonlocal directory
        directory = directory or organization(request)
        return directory[kind]

    configured = ExpenseConfiguration.objects.filter(key="invoice-titles").values_list("data", flat=True).first()
    titles = configured if isinstance(configured, list) else default_configuration("invoice-titles")
    companies = {str(row.get("id") or ""): row for row in titles if isinstance(row, dict) and row.get("enabled") is not False}

    def resolve(name_key, id_key, label, rows, stored_name, stored_id, limit, fallback="", source=None, required=None):
        incoming = payload if source is None else source
        name = text_value(incoming, name_key, label, limit) or fallback
        target = text_value(incoming, id_key, f"{label}标识", 128)
        if not submit and claim.pk and name == stored_name and target == stored_id:
            return stored_id, stored_name
        if not name and not target:
            if submit if required is None else required:
                raise ExpenseValidationError(f"请选择{label}")
            return "", ""
        rows = rows() if callable(rows) else rows
        if target:
            matches = [(target, rows[target])] if target in rows else []
        else:
            matches = [(key, row) for key, row in rows.items() if str(row.get("name") or row.get("rawName") or key).strip() == name]
        if len(matches) > 1:
            raise ExpenseValidationError(f"{label}存在同名记录，请重新选择以确认身份")
        if len(matches) == 1:
            key, row = matches[0]
            canonical = str(row.get("name") or row.get("rawName") or key).strip()
            if len(canonical) > limit or len(key) > (64 if id_key in {"bearerId", "recipientId"} else 128):
                raise ExpenseValidationError(f"{label}目录信息超出有效长度，请联系管理员维护")
            return key, canonical
        # Drafts can retain unchanged historical snapshots. Submissions always
        # require a current enabled identity. Never guess IDs for legacy names.
        if not submit and claim.pk and name == stored_name and (not target or target == stored_id):
            return stored_id, stored_name
        raise ExpenseValidationError(f"{label}不存在、已停用或已离职，请重新选择")

    company_id, company = resolve("company", "companyId", "公司抬头", companies, claim.company, claim.company_id, 255)
    bearer_id, bearer = (claim.bearer_id, claim.bearer) if claim.pk and payload.get("bearerId", claim.bearer_id) == claim.bearer_id and payload.get("bearer", claim.bearer) == claim.bearer else resolve("bearer", "bearerId", "费用承担人", lambda: rows_for(1), claim.bearer, claim.bearer_id, 128, required=False)
    department_id, department = (claim.bearer_department_id, claim.bearer_department) if claim.pk and payload.get("bearerDepartmentId", claim.bearer_department_id) == claim.bearer_department_id and payload.get("bearerDepartment", claim.bearer_department) == claim.bearer_department else resolve("bearerDepartment", "bearerDepartmentId", "承担部门", lambda: rows_for(0), claim.bearer_department, claim.bearer_department_id, 128, required=False)
    stored_recipients = claim.recipients or ([{"id": claim.recipient_id, "name": claim.recipient}] if claim.recipient else [])
    if "recipients" in payload:
        incoming_recipients = payload["recipients"]
    elif len(claim.recipients) > 1:
        # Old editors must not reduce a saved list to their single legacy field.
        if payload.get("recipientId") and payload["recipientId"] != claim.recipient_id:
            raise ExpenseValidationError("此单据包含多收款人信息，请刷新页面后修改")
        incoming_recipients = stored_recipients
    else:
        incoming_recipients = [{"id": payload.get("recipientId") or "", "name": payload.get("recipient") or ""}]
        if not incoming_recipients[0]["id"] and not incoming_recipients[0]["name"]:
            incoming_recipients = stored_recipients or [{"id": request_user_id(request), "name": request_user_name(request)}]
    if not isinstance(incoming_recipients, list):
        raise ExpenseValidationError("收款人信息无效，请重新选择")
    if submit and not incoming_recipients:
        raise ExpenseValidationError("请选择一位收款人")
    recipients = []
    if len(incoming_recipients) > 1:
        # Preserve historical recipient snapshots in unrelated draft or approval edits.
        if submit or incoming_recipients != stored_recipients:
            raise ExpenseValidationError("收款人只能选择一位，请重新选择")
        recipients = stored_recipients
    elif incoming_recipients:
        row = incoming_recipients[0]
        if not isinstance(row, dict) or not (row.get("id") or row.get("name")):
            raise ExpenseValidationError("收款人信息无效，请重新选择")
        stored = next((item for item in stored_recipients if (row.get("id") and item["id"] == row["id"])
                       or (not row.get("id") and item["name"] == row.get("name"))), {})
        key, name = resolve("recipient", "recipientId", "收款人", lambda: rows_for(1), stored.get("name", ""), stored.get("id", ""), 128,
                            source={"recipient": row.get("name", ""), "recipientId": row.get("id", "")})
        recipients = [{"id": key, "name": name}]
    primary_recipient = recipients[0] if recipients else {"id": "", "name": ""}
    recipient_id, recipient = primary_recipient["id"], primary_recipient["name"]
    return {"company": company, "company_id": company_id, "bearer": bearer, "bearer_id": bearer_id,
            "bearer_department": department, "bearer_department_id": department_id, "recipient": recipient, "recipient_id": recipient_id, "recipients": recipients}


def normalize_claim_payload(payload: dict, *, submit: bool, previous_items=None) -> dict:
    from .information_catalogs import category_definitions, accounting_directory
    from .matter_groups import normalize_matter_groups
    from .draft_fields import financial_unchanged, MONEY_MODEL_FIELDS
    try:
        matter_groups = normalize_matter_groups(payload.get("matterGroups", []))
    except ValueError as exc:
        raise ExpenseValidationError(str(exc)) from exc
    matter_group_ids = {group["id"] for group in matter_groups}
    items_payload = payload.get("items")
    if not isinstance(items_payload, list):
        raise ExpenseValidationError("费用明细必须是数组")
    if submit and not items_payload:
        raise ExpenseValidationError("提交审批前至少需要一条费用明细")

    reason = text_value(payload, "reason", "报销事由", 80, required=submit)
    company = text_value(payload, "company", "公司抬头", 255, required=submit)
    bearer = text_value(payload, "bearer", "费用承担人", 128)
    bearer_department = text_value(payload, "bearerDepartment", "承担部门", 128)
    note = text_value(payload, "note", "备注说明", 200)
    # New desktop forms choose one cash subject for the whole claim. Legacy and
    # mobile clients omit the header and retain their existing item-level data.
    claim_cash_subject = None
    if "cashSubject" in payload:
        claim_cash_subject = text_value(payload, "cashSubject", "现金科目", 12, required=submit)
        if claim_cash_subject and claim_cash_subject not in dict(ExpenseItem.CASH_SUBJECT_CHOICES):
            raise ExpenseValidationError("现金科目请选择现金或CMB")
    has_range = "expenseStartDate" in payload or "expenseEndDate" in payload
    start_date = date_value(payload["expenseStartDate"], "费用开始日期") if payload.get("expenseStartDate") else None
    end_date = date_value(payload["expenseEndDate"], "费用结束日期") if payload.get("expenseEndDate") else None
    if start_date and end_date and end_date < start_date:
        raise ExpenseValidationError("费用结束日期不能早于开始日期")
    if has_range:
        if submit and (not start_date or not end_date):
            raise ExpenseValidationError("请填写费用开始日期和费用结束日期")
        travel_days = (end_date - start_date).days + 1 if start_date and end_date else 0
    else:
        try:
            travel_days = int(payload.get("travelDays") or 0)
        except (TypeError, ValueError):
            raise ExpenseValidationError("出差天数必须是整数") from None
    if submit and travel_days < 1:
        raise ExpenseValidationError("出差天数必须大于 0")

    configured_categories = category_definitions(for_new=True)
    subjects = accounting_directory()
    subject_names = set(subjects['expenseAccountingSubjects'])
    subject_defaults = subjects['expenseAccountingSubjectDefaults']
    previous_items = previous_items or {}
    retained_ids = set()
    category_by_name = {
        str(item.get("name") or "").strip(): item
        for item in configured_categories
        if isinstance(item, dict) and item.get("enabled") is not False and str(item.get("name") or "").strip()
    }

    items = []
    total_amount = Decimal("0")
    total_tax = Decimal("0")
    seen_attachment_ids = set()
    for index, raw in enumerate(items_payload):
        if not isinstance(raw, dict):
            raise ExpenseValidationError(f"第 {index + 1} 条费用格式错误")
        category = text_value(raw, "category", f"第 {index + 1} 条费用类型", 64, required=submit)
        previous = previous_items.get(str(raw.get('stableId') or raw.get('id') or ''))
        # Only unchanged selections of this server-owned row may retain retired
        # names. Reusing its identity for a second line cannot bypass availability.
        if previous is not None:
            identity = str(previous.stable_id)
            if identity in retained_ids:
                raise ExpenseValidationError('费用明细标识不能重复')
            retained_ids.add(identity)
        calculation_category = (previous.recognition_data or {}).get("calculationCategory", previous.category) if previous else None
        if calculation_category is None or (not calculation_category and not previous.category):
            calculation_category = text_value(raw, "calculationCategory", "原核算分类", 64) if "calculationCategory" in raw else category
        description = text_value(raw, "description", f"第 {index + 1} 条费用说明", 255, required=submit)
        # Old editors omit per-item remarks; retain the server-owned value.
        # Explicit empty text clears it. Never coerce objects/numbers to text.
        if "remark" in raw and not isinstance(raw["remark"], str):
            raise ExpenseValidationError(f"第 {index + 1} 条备注格式错误")
        remark = text_value(raw, "remark", f"第 {index + 1} 条备注", 500) if "remark" in raw else (previous.remark if previous else "")
        attribution = text_value(raw, "expenseAttribution", f"第 {index + 1} 条费用归属", 24)
        if attribution and attribution not in dict(ExpenseItem.ATTRIBUTION_CHOICES):
            raise ExpenseValidationError(f"第 {index + 1} 条费用归属无效")
        project_id = text_value(raw, "projectId", f"第 {index + 1} 条项目名称", 64, required=submit and attribution == "project") if attribution == "project" else ""
        cash_subject = claim_cash_subject if claim_cash_subject is not None else text_value(raw, "cashSubject", f"第 {index + 1} 条现金科目", 12)
        if claim_cash_subject is None and "cashSubject" not in raw and previous:
            cash_subject = previous.cash_subject
        if cash_subject and cash_subject not in dict(ExpenseItem.CASH_SUBJECT_CHOICES):
            raise ExpenseValidationError(f"第 {index + 1} 条现金科目无效")
        if raw.get("accountingSubject") is not None and not isinstance(raw["accountingSubject"], str):
            raise ExpenseValidationError(f"第 {index + 1} 条财务核算科目格式错误")
        accounting_subject = text_value(raw, "accountingSubject", f"第 {index + 1} 条财务核算科目", 255)
        if accounting_subject and accounting_subject not in subject_names and not (previous and accounting_subject == previous.accounting_subject):
            raise ExpenseValidationError(f"第 {index + 1} 条财务核算科目未启用或不存在")
        category_changed = previous is not None and category != previous.category
        mapped_subject = subject_defaults.get(category) if category_changed else None
        if mapped_subject:
            # A category's configured relationship is authoritative when the
            # category changes. Editing the subject by itself never changes the
            # category, and unmapped categories retain the existing subject.
            accounting_subject = mapped_subject
        elif previous and "accountingSubject" not in raw:
            accounting_subject = previous.accounting_subject
        if not accounting_subject and ((previous and category != previous.category and "accountingSubject" in raw)
                                       or (not previous and raw.get('accountingSubject') is None)):
            accounting_subject = (previous.accounting_subject if previous else '') or subject_defaults.get(category, "")
        category_definition = category_by_name.get(category)
        if category_definition is None and previous and category == previous.category:
            category_definition = {'name': category, 'requiresInvoice': previous.requires_invoice}
        if category and category_definition is None:
            raise ExpenseValidationError(f"第 {index + 1} 条费用类型未启用或不存在")
        amount = decimal_value(raw.get("amount"), f"第 {index + 1} 条报销金额")
        distance = decimal_value(raw.get("distance"), "计算里程")
        if distance > Decimal("99999999.99"):
            raise ExpenseValidationError("计算里程超出有效范围")
        # Expense categories classify the entered amount; optional route data never replaces it.
        invoice_type = normalize_invoice_type(raw.get("invoiceType"), calculation_category)
        invoice_amount_default = raw.get("amount") if cash_subject != "mj-cmb" or raw.get("invoiceNo") or raw.get("receiptFiles") else 0
        invoice_amount = decimal_value(raw.get("invoiceAmount", invoice_amount_default), f"第 {index + 1} 条发票价税合计")
        tax_amount = optional_decimal_value(raw.get("taxAmount"), f"第 {index + 1} 条税额")
        raw_untaxed = raw.get("amountWithoutTax")
        amount_without_tax = optional_decimal_value(raw_untaxed, f"第 {index + 1} 条未税金额")
        # Keep category accounting stable; the cash subject determines whether
        # an invoice must be supplied, and supplied invoices retain validation.
        requires_invoice = previous.requires_invoice if previous else (bool(category_by_name.get(calculation_category, {}).get("requiresInvoice", True)) or ("calculationCategory" in raw and raw.get("requiresInvoice") is True))
        invoice_checks = invoice_details_required({
            "cash_subject": cash_subject, "requires_invoice": requires_invoice,
            "invoice_no": raw.get("invoiceNo"), "invoice_amount": invoice_amount,
            "tax_amount": tax_amount, "deductible_tax": optional_decimal_value(raw.get("deductibleTax"), f"第 {index + 1} 条抵扣税额"),
        }, has_receipt=bool(raw.get("receiptFiles")))
        unchanged_money = financial_unchanged(raw, previous)
        tax_meta = (previous.recognition_data or {}).get("invoiceTaxMeta") if unchanged_money else None
        if "invoiceTaxMeta" in raw and not unchanged_money:
            tax_amount, amount_without_tax, tax_meta = reconcile_invoice_tax(
                invoice_type=invoice_type, category=calculation_category, gross=invoice_amount, tax=tax_amount,
                net=amount_without_tax, meta=raw["invoiceTaxMeta"], requires_invoice=invoice_checks,
                description=str(raw.get("description") or ""))
            raw = {**raw, "invoiceTaxMeta": tax_meta}
        elif not unchanged_money and amount_without_tax is None and tax_amount is not None:
            amount_without_tax = max(Decimal("0"), invoice_amount - tax_amount)
        if submit and amount <= 0:
            raise ExpenseValidationError(f"第 {index + 1} 条报销金额必须大于 0")
        if submit and not raw.get("approvalAmounts") and tax_amount is not None and tax_amount > invoice_amount:
            raise ExpenseValidationError(f"第 {index + 1} 条发票税额不能大于价税合计")
        if submit and not raw.get("approvalAmounts") and amount_without_tax is not None and amount_without_tax > invoice_amount:
            raise ExpenseValidationError(f"第 {index + 1} 条未税金额不能大于价税合计")
        if submit and not raw.get("approvalAmounts") and invoice_amount > 0 and tax_amount is not None and amount_without_tax is not None and abs((amount_without_tax + tax_amount) - invoice_amount) > Decimal("0.05"):
            raise ExpenseValidationError(f"第 {index + 1} 条未税金额与税额之和应等于发票价税合计")
        if submit and not raw.get("date"):
            raise ExpenseValidationError(f"第 {index + 1} 条费用请填写费用发生日期")
        expense_date = date_value(raw.get("date"), f"第 {index + 1} 条费用发生日期") if raw.get("date") else None
        invoice_date = date_value(raw.get("invoiceDate"), f"第 {index + 1} 条开票日期") if raw.get("invoiceDate") else None
        existing_attachments = []
        for list_key, kind in ATTACHMENT_LIST_KEYS.items():
            entries = raw.get(list_key) or []
            if not isinstance(entries, list):
                raise ExpenseValidationError(f"第 {index + 1} 条附件格式错误")
            for entry in entries:
                if not isinstance(entry, dict) or not entry.get("id"):
                    continue
                try:
                    attachment_id = int(entry["id"])
                except (TypeError, ValueError):
                    raise ExpenseValidationError(f"第 {index + 1} 条已有附件编号无效") from None
                if attachment_id <= 0 or attachment_id in seen_attachment_ids:
                    raise ExpenseValidationError(f"第 {index + 1} 条已有附件编号无效或重复")
                seen_attachment_ids.add(attachment_id)
                existing_attachments.append({"id": attachment_id, "kind": kind})

        if submit and invoice_checks and invoice_amount <= 0:
            raise ExpenseValidationError(f"第 {index + 1} 条费用请填写大于 0 的发票价税合计")
        invoice_no = text_value(raw, "invoiceNo", "发票号码", 128, required=submit and invoice_checks)
        buyer_name = text_value(raw, "buyerName", "购买方名称", 255)
        buyer_error = invoice_buyer_error(invoice_type, buyer_name, company, requires_invoice=invoice_checks,
                                          from_company=raw.get("buyerNameFromCompany") is True)
        if submit and buyer_error:
            raise ExpenseValidationError(f"第 {index + 1} 条费用：{buyer_error}")
        if submit and invoice_checks and not invoice_type:
            raise ExpenseValidationError(f"第 {index + 1} 条费用请选择票种")
        deduction = invoice_deduction_result(
            category=calculation_category,
            company=company,
            invoice_type=invoice_type,
            invoice_no=invoice_no,
            buyer_name=buyer_name,
            invoice_amount=invoice_amount,
            amount_without_tax=amount_without_tax,
            tax_amount=tax_amount,
            requires_invoice=invoice_checks,
            tax_meta=tax_meta,
            description=str(raw.get("description") or ""),
        )
        if submit and deduction["submission_error"]:
            raise ExpenseValidationError(f"第 {index + 1} 条费用：{deduction['submission_error']}")
        matter_group_id = raw.get("matterGroupId", "")
        if not isinstance(matter_group_id, str) or (matter_group_id and matter_group_id not in matter_group_ids):
            raise ExpenseValidationError(f"第 {index + 1} 条费用的事项分组不存在于当前报销单")
        recognition = normalize_recognition_data(raw)
        if previous:
            recognition = {name: value for name, value in recognition.items() if name in raw}
        item = {
            "matter_group_id": matter_group_id,
            "stable_id": text_value(raw, "stableId", "费用标识", 80) or text_value(raw, "id", "费用标识", 80) or uuid.uuid4().hex,
            "sort_order": index,
            "category": category,
            "expense_date": expense_date,
            "buyer_name": buyer_name,
            "expense_attribution": attribution,
            "crm_project_id": project_id,
            "crm_project_name": "",
            "cash_subject": cash_subject,
            "accounting_subject": accounting_subject,
            "description": description,
            "remark": remark,
            "amount": amount,
            "invoice_type": deduction["invoice_type"],
            "invoice_amount": deduction["invoice_amount"],
            "amount_without_tax": deduction["amount_without_tax"],
            "tax_amount": tax_amount,
            "deductible_tax": deduction["deductible_tax"],
            "invoice_no": invoice_no,
            "recognition_data": {**((previous.recognition_data or {}) if previous else {}), **recognition, "calculationCategory": calculation_category},
            "requires_invoice": requires_invoice,
            "origin": text_value(raw, "origin", "出发地", 255),
            "destination": text_value(raw, "destination", "目的地", 255),
            "distance": distance,
            "mileage_rate": Decimal("0.45"),
            "existing_attachments": existing_attachments,
        }
        from .accounting_amounts import apply_accounting_net_override
        apply_accounting_net_override(item, raw)
        if unchanged_money and not submit:
            for field in MONEY_MODEL_FIELDS:
                item[field] = getattr(previous, field)
        if previous and attribution != previous.expense_attribution:
            item["recognition_data"].pop("accountingDepartment", None) if attribution == "project" else None
            item["recognition_data"].pop("projectBearers", None)
        # A matching ownership snapshot can remain pending in a draft. The
        # final validator always checks actual fields, independently of markers.
        # Old open editors do not send invoiceDate. Preserve an existing value
        # on their saves; explicit blank values from new editors clear it.
        if "invoiceDate" in raw:
            item["invoice_date"] = invoice_date
        total_amount += amount
        total_tax += deduction["deductible_tax"]
        items.append(item)

    return {
        "matter_groups": matter_groups,
        "client_key": text_value(payload, "id", "客户端草稿编号", 80, required=True),
        "reason": reason,
        "company": company,
        "department": text_value(payload, "department", "所在部门", 128),
        "bearer": bearer,
        "bearer_department": bearer_department,
        "recipient": text_value(payload, "recipient", "收款人", 128) or bearer,
        "travel_days": max(0, travel_days),
        "expense_start_date": start_date,
        "expense_end_date": end_date,
        "note": note,
        "total_amount": total_amount,
        "deductible_tax": total_tax,
        "items": items,
    }


def attachment_file_available(item: ExpenseAttachment) -> bool:
    try:
        return bool(item.file.name) and item.file.storage.exists(item.file.name)
    except OSError:
        return False


def serialize_attachment(item: ExpenseAttachment) -> dict:
    available = attachment_file_available(item)
    result = {
        "id": item.pk,
        "kind": item.kind,
        "name": item.original_name,
        "size": item.size,
        "type": item.content_type,
        "available": available,
    }
    if available:
        result["url"] = f"/api/maijie-expense/attachments/{item.pk}/download"
        extension = Path(item.original_name).suffix.lower()
        if extension in {".jpg", ".jpeg", ".png"}:
            result["previewUrl"] = f"{result['url']}?inline=1"
        if extension == ".ofd":
            result["printPdfUrl"] = f"{result['url']}?format=print-pdf"
    return result


def serialize_item(item: ExpenseItem, *, company: str = "", attachments_detail=True, review_event=None, project_catalog=None) -> dict:
    from .accounting_amounts import accounting_net_amount
    attachments = list(item.attachments.all()) if attachments_detail else []
    grouped = {kind: [] for kind in ALLOWED_ATTACHMENT_KINDS}
    for attachment in attachments:
        grouped[attachment.kind].append(serialize_attachment(attachment))
    deduction = invoice_deduction_result(
        category=(item.recognition_data or {}).get("calculationCategory", item.category),
        company=company,
        invoice_type=item.invoice_type,
        invoice_no=item.invoice_no,
        buyer_name=item.buyer_name,
        invoice_amount=item.invoice_amount,
        amount_without_tax=item.amount_without_tax,
        tax_amount=item.tax_amount,
        requires_invoice=invoice_details_required(item),
        tax_meta=(item.recognition_data or {}).get("invoiceTaxMeta"),
        description=item.description,
    )
    audited = (item.recognition_data or {}).get("approvalAmounts") or {}
    if "deductibleTax" in audited:
        deduction.update(deductible_tax=item.deductible_tax,
                         status_code="deductible" if item.deductible_tax > 0 else "non_deductible",
                         status="可抵扣" if item.deductible_tax > 0 else "不可抵扣",
                         reason="申报人已填写核算抵扣税额" if (item.recognition_data or {}).get("accountingAmountsEnteredBy") == "applicant" else "审核人已核定抵扣税额")
    result = {
        "id": str(item.pk),
        "stableId": str(item.stable_id),
        "matterGroupId": item.matter_group_id,
        "reviewItemVersion": item.updated_at.isoformat() if item.updated_at else "",
        "review": review_state(item, review_event),
        "category": item.category,
        "calculationCategory": (item.recognition_data or {}).get("calculationCategory", item.category),
        "date": item.expense_date.isoformat() if item.expense_date else "",
        "invoiceDate": item.invoice_date.isoformat() if item.invoice_date else "",
        "buyerName": item.buyer_name,
        "expenseAttribution": item.expense_attribution,
        "projectId": item.crm_project_id,
        "projectName": item.crm_project_name,
        "cashSubject": item.cash_subject,
        "accountingSubject": item.accounting_subject,
        "description": item.description,
        "remark": item.remark,
        "amount": float(item.amount),
        "invoiceType": deduction["invoice_type"],
        "invoiceAmount": float(deduction["invoice_amount"]),
        "amountWithoutTax": float(deduction["amount_without_tax"]) if deduction["amount_without_tax"] is not None else None,
        "accountingNetAmount": float(accounting_net_amount(item.amount, deduction["deductible_tax"],
                                                          (item.recognition_data or {}).get("accountingNetAmountOverride"))),
        "accountingNetAmountOverride": (float(item.recognition_data["accountingNetAmountOverride"])
                                        if (item.recognition_data or {}).get("accountingNetAmountOverride") is not None else None),
        "taxAmount": float(item.tax_amount) if item.tax_amount is not None else None,
        "deductibleTax": float(deduction["deductible_tax"]),
        "approvalAmounts": {field: float(value) for field, value in audited.items()},
        "deductionStatusCode": deduction["status_code"],
        "deductionStatus": deduction["status"],
        "deductionReason": deduction["reason"],
        "invoiceNo": item.invoice_no,
        "requiresInvoice": item.requires_invoice,
        "origin": item.origin,
        "destination": item.destination,
        "distance": float(item.distance),
        "mileageRate": float(item.mileage_rate),
        "receiptFiles": grouped[ExpenseAttachment.KIND_RECEIPT],
        "supplementFiles": grouped[ExpenseAttachment.KIND_SUPPLEMENT],
        "routeFiles": grouped[ExpenseAttachment.KIND_ROUTE],
    }
    if not attachments_detail:
        result["receiptCount"] = sum(attachment.kind == "receipt" for attachment in item.attachments.all())
    if item.recognition_data:
        keys = ("recognitionStatus", "recognitionConfidence", "recognitionMissingFields", "recognitionMessage", "buyerNameFromCompany", "invoiceTaxMeta", "accountingDepartment")
        result.update({key: item.recognition_data[key] for key in keys if key in item.recognition_data})
        result["recognized"] = item.recognition_data.get("recognitionStatus") == "recognized"
    if item.expense_attribution == "project":
        from .project_settings import item_project_bearers
        result["projectBearers"] = item_project_bearers(item, project_catalog)
    return result


def return_issue_catalog(claim: ExpenseClaim) -> list[dict]:
    """Return server-owned selectable expense-line references for a claim."""
    options = []
    for index, item in enumerate(claim.items.all(), start=1):
        amount = f"{item.amount:.2f}"
        options.append({
            "id": f"item:{item.stable_id}",
            "kind": "item",
            "itemId": str(item.pk),
            "itemIndex": index,
            "label": f"第{index}条费用明细 · {item.category or '未填写费用类型'}",
            "description": f"{item.expense_date.isoformat() if item.expense_date else '费用发生日期未填写'} · {amount} 元，核对该条费用及票据",
        })
    return options


def normalize_return_items(value, claim: ExpenseClaim) -> list[dict]:
    if value is None or value == []:
        return []
    if not isinstance(value, list) or len(value) > 64:
        raise ValueError("退回问题项格式错误，最多支持 64 项")
    catalog = {item["id"]: item for item in return_issue_catalog(claim)}
    normalized = []
    seen = set()
    for raw in value:
        issue_id = raw.get("id") if isinstance(raw, dict) else raw
        issue_id = str(issue_id or "").strip()
        # Accept old clients' numeric references, but persist the stable identity.
        if issue_id not in catalog:
            option = next((item for item in catalog.values() if f"item:{item['itemIndex']}" == issue_id), None)
            issue_id = option["id"] if option else issue_id
        if issue_id in seen or issue_id not in catalog:
            raise ValueError("退回问题项格式错误")
        issue_note = str(raw.get("note") or "").strip()[:500] if isinstance(raw, dict) else ""
        if not issue_note:
            raise ValueError("请填写每条费用需要修改的具体问题")
        seen.add(issue_id)
        normalized.append({**catalog[issue_id], "note": issue_note})
    return normalized


def expense_category_map() -> dict[str, dict]:
    from .information_catalogs import category_definitions
    configured = category_definitions()
    return {
        str(item.get("name") or "").strip(): item
        for item in configured
        if isinstance(item, dict) and str(item.get("name") or "").strip()
    }


def claim_document_type(claim: ExpenseClaim, categories: dict[str, dict]) -> str:
    for item in claim.items.all():
        category = categories.get(item.category, {"name": item.category})
        if category_document_type(category) == "专用报销单":
            return "专用报销单"
    return "普通报销单"


def _workflow_condition_value(claim: ExpenseClaim, field: str):
    if field == "amount":
        return claim.total_amount
    if field == "company":
        return claim.company
    if field == "department":
        return claim.department
    if field == "bearerDepartment":
        return claim.bearer_department
    if field == "documentType":
        return claim_document_type(claim, expense_category_map())
    if field == "category":
        return ",".join(item.category for item in claim.items.all())
    return ""


def _workflow_condition_matches(claim: ExpenseClaim, condition: dict) -> bool:
    field = str(condition.get("field") or "").strip()
    operator = str(condition.get("operator") or "eq").strip()
    expected = str(condition.get("value") or "").strip()
    actual = _workflow_condition_value(claim, field)
    if operator in {"gt", "gte", "lt", "lte"}:
        try:
            left = Decimal(str(actual))
            right = Decimal(expected)
        except (InvalidOperation, ValueError):
            return False
        return {
            "gt": left > right,
            "gte": left >= right,
            "lt": left < right,
            "lte": left <= right,
        }[operator]
    left = str(actual).strip()
    if operator == "neq":
        return left != expected
    if operator == "contains":
        return expected in left
    return left == expected


def workflow_snapshot_for_claim(claim: ExpenseClaim, request=None, *, configured_workflow=None) -> list[dict]:
    configured = configured_workflow if configured_workflow is not None else ExpenseConfiguration.objects.filter(key="workflow").values_list("data", flat=True).first()
    workflow = configured if isinstance(configured, list) else default_configuration("workflow")
    resolved = []
    skip_next = False
    for raw in workflow:
        if not isinstance(raw, dict):
            continue
        node = json.loads(json.dumps(raw, ensure_ascii=False))
        if node.get("type") == "condition":
            skip_next = not _workflow_condition_matches(claim, node.get("condition") or {})
            continue
        if skip_next and node.get("type") in {"approval", "cc"}:
            skip_next = False
            if node.get("required") or workflow_status_for_node(node) in {"finance", "payment"}:
                raise ExpenseValidationError("条件不能跳过必经的财务或付款节点")
            continue
        resolved.append(node)
    if not any(node.get("type") == "approval" for node in resolved):
        raise ExpenseValidationError("当前报销条件下没有有效审批节点，请管理员检查流程")
    if request is not None:
        departments, employees, _ = organization(request)
        for node in resolved:
            if node.get("type") not in {"approval", "cc"}:
                continue
            node["stage"] = workflow_status_for_node(node)
            explicit = [str(value) for value in node.get("assigneeIds", [])]
            rule = node.get("assignmentRule")
            if rule == "departmentManager":
                managers = department_managers(departments, employees, claim.department_id)
                if not managers or not managers.issubset(module_access_ids(request)):
                    raise ExpenseValidationError("对应部门未配置有效主管或主管没有报销访问权限，请完善组织与权限配置")
                explicit = sorted(managers)
            elif rule == "company":
                target = (node.get("companyAssignees") or {}).get(claim.company)
                if not target:
                    raise ExpenseValidationError(f"公司“{claim.company}”未配置付款确认人，请管理员配置")
                explicit = [str(target)]
            if rule in {"departmentManager", "company"}:
                node["assigneeIds"] = explicit
            if explicit:
                if not set(explicit).issubset(employees):
                    raise ExpenseValidationError(f"{node.get('name')}包含已离职或停用人员，请重新配置")
                if not set(explicit).issubset(module_access_ids(request)):
                    raise ExpenseValidationError(f"{node.get('name')}包含没有报销访问权限的人员，请先在报销权限设置中授权，再配置流程")
                node["assignmentSource"] = "explicit"
                node["roleBoundIds"] = sorted(set(explicit) & (role_members(request, "approver") | role_members(request, "finance")))
            else:
                role = "cc" if node.get("type") == "cc" else "finance" if node["stage"] in {"finance", "payment"} else "approver"
                candidates = role_members(request, role) & employees.keys()
                node["assignmentSource"] = "role"
                node["assignmentRole"] = role
                if role == "approver":
                    candidates = {uid for uid in candidates if any(str(dept.get("deptId") or dept.get("id")) == claim.department_id for dept in employee_departments(employees[uid]))}
                    manager_ids = set(str(uid) for uid in departments.get(claim.department_id, {}).get("managerUserIds", [])) & employees.keys() & module_access_ids(request)
                    if manager_ids:
                        candidates = manager_ids
                        node["assignmentSource"] = "department"
                if not candidates and node.get("type") == "approval":
                    admin_ids = role_members(request, "admin") & employees.keys()
                    if admin_ids:
                        candidates = admin_ids
                        node["assignmentRole"] = "admin"
                    elif bool(getattr(request, "auth_can_use_system_admin", False)):
                        candidates = {request_user_id(request)}
                        node["assignmentSource"] = "systemAdmin"
                    else:
                        raise ExpenseValidationError(f"{node.get('name')}没有有效处理人，请管理员配置本部门审批人或财务")
                if node.get("type") == "cc" and node.get("required") and not candidates:
                    raise ExpenseValidationError("必需抄送节点没有接收人，请管理员配置")
                node["assigneeIds"] = sorted(candidates)
            node["assigneeNames"] = [str(employees.get(uid, {}).get("name") or uid) for uid in node.get("assigneeIds", [])]
    return resolved


def next_approval_index(workflow: list[dict], start: int = 0) -> int | None:
    for index in range(max(0, start), len(workflow)):
        if workflow[index].get("type") == "approval":
            return index
    return None


def remaining_payment_signers(claim, node, actions=None):
    if claim.status != ExpenseClaim.STATUS_PAYMENT or node.get("mode") != "会签":
        return None
    from .workflow_returns import active_node_actions
    signed = {entry.actor_id for entry in active_node_actions(claim, node, actions) if entry.action == "approve"}
    return set(node.get("assigneeIds", [])) - signed


def advance_workflow(claim: ExpenseClaim, start: int = 0, request=None) -> None:
    workflow = claim.workflow_snapshot if isinstance(claim.workflow_snapshot, list) else []
    for index in range(max(0, start), len(workflow)):
        node = workflow[index]
        if node.get("type") == "cc":
            if request is not None:
                _, employees, _ = organization(request)
                recipients = role_members(request, "cc") if node.get("assignmentSource") == "role" else set(node.get("assigneeIds", []))
                recipients &= employees.keys() & module_access_ids(request)
                node["assigneeIds"] = sorted(recipients)
                node["assigneeNames"] = [str(employees[uid].get("name") or uid) for uid in node["assigneeIds"]]
                if node.get("required") and not recipients:
                    raise ExpenseValidationError("必需抄送节点已无有效接收人，请管理员重新配置")
            record_cc_node(claim, node)
            continue
        if node.get("type") == "approval":
            apply_workflow_step(claim, index)
            return
    apply_workflow_step(claim, None)


def workflow_status_for_node(node: dict) -> str:
    if node.get("stage") in {"approving", "finance", "payment"}:
        return node["stage"]
    name = str(node.get("name") or "")
    owner = str(node.get("owner") or "")
    if node.get("id") == "payment" or "付款" in name or owner == "付款人":
        return ExpenseClaim.STATUS_PAYMENT
    if owner == "财务" or "财务" in name:
        return ExpenseClaim.STATUS_FINANCE
    return ExpenseClaim.STATUS_APPROVING


def apply_workflow_step(claim: ExpenseClaim, index: int | None) -> None:
    workflow = claim.workflow_snapshot if isinstance(claim.workflow_snapshot, list) else []
    if index is None:
        claim.workflow_index = max(len(workflow) - 1, 0)
        claim.status = ExpenseClaim.STATUS_COMPLETED
        claim.current_node = "流程已完成"
        claim.node_hint = "审批完成"
        return
    node = workflow[index]
    claim.workflow_index = index
    claim.status = workflow_status_for_node(node)
    claim.current_node = str(node.get("name") or "审批节点")[:64]
    assignee_names = [str(item).strip() for item in node.get("assigneeNames", []) if str(item).strip()]
    owner = "、".join(assignee_names) or str(node.get("owner") or "审批人")
    claim.node_hint = f"等待{owner}处理"[:128]


def approval_audit_summary(claim: ExpenseClaim, actions: list[ExpenseApprovalAction]) -> str:
    from .workflow_returns import pending_return
    returned = pending_return(claim, actions)
    if returned:
        return returned.note or "退回待核对"
    if claim.status == ExpenseClaim.STATUS_APPROVING:
        return "业务资料待核对"
    if claim.status == ExpenseClaim.STATUS_FINANCE:
        return f"业务审批通过 · {claim.invoice_count} 张票据待核验"
    if claim.status == ExpenseClaim.STATUS_PAYMENT:
        return "审批及票据已核验 · 待付款确认"
    if claim.status == ExpenseClaim.STATUS_RETURNED:
        returned = next((action for action in reversed(actions) if action.action == ExpenseApprovalAction.ACTION_RETURN), None)
        return returned.note if returned and returned.note else "已退回待补充"
    if claim.status in {ExpenseClaim.STATUS_COMPLETED, ExpenseClaim.STATUS_PAID}:
        return "全部审批核对通过"
    return "待提交"


def approval_processing_time(claim: ExpenseClaim, actions: list[ExpenseApprovalAction]) -> str:
    if claim.status in {ExpenseClaim.STATUS_APPROVING, ExpenseClaim.STATUS_FINANCE, ExpenseClaim.STATUS_PAYMENT}:
        started_at = actions[-1].created_at if actions else claim.submitted_at or claim.updated_at or claim.created_at
        seconds = max(0, int((timezone.now() - started_at).total_seconds()))
        if seconds < 60:
            return "停留不足 1 分钟"
        if seconds < 3600:
            return f"停留 {seconds // 60} 分钟"
        if seconds < 86400:
            return f"停留 {seconds // 3600} 小时"
        return f"停留 {seconds // 86400} 天"
    processed_at = actions[-1].created_at if actions else claim.updated_at or claim.created_at
    return timezone.localtime(processed_at).strftime("%m-%d %H:%M")


def can_delete_claim(request, claim: ExpenseClaim, *, actions=None) -> bool:
    if request is None or claim.status != ExpenseClaim.STATUS_DRAFT or claim.applicant_id != request_user_id(request):
        return False
    history = actions if actions is not None else claim.approval_actions.all()
    return not any(action.action == ExpenseApprovalAction.ACTION_RETURN for action in history)


def serialize_claim(claim: ExpenseClaim, categories: dict[str, dict] | None = None, *, request=None, detail=True, summary=False) -> dict:
    from .access import can_amend_claim, can_apply
    from .accounting_departments import ACCOUNTING_DEPARTMENT_VERSION, OWNERSHIP_EDIT_VERSION
    from .workflow_returns import active_node_actions, pending_return, previous_return_target
    from .withdrawals import withdrawal_targets
    actions = list(claim.approval_actions.all())
    categories = categories if categories is not None else expense_category_map()
    latest_return = pending_return(claim, actions)
    return_items = list(latest_return.return_items or []) if latest_return else []
    active_item_ids = {f"item:{item.stable_id}" for item in claim.items.all()}
    return_items = [issue for issue in return_items if issue.get("id") in active_item_ids]
    payment = getattr(claim, "payment_record", None)
    current_node = current_workflow_node(claim)
    payment_signers = remaining_payment_signers(claim, current_node, actions)
    current_approver_names = (
        [str(name).strip() for name in current_node.get("assigneeNames", []) if str(name).strip()]
        if claim.status in {"approving", "finance", "payment"} else []
    )
    item_reviews = reviews_for_claim(claim) if detail and not summary else {}
    withdraw_targets = withdrawal_targets(request, claim, actions)
    project_catalog = {}
    if not summary and any(item.expense_attribution == "project" and not (item.recognition_data or {}).get("projectBearers") for item in claim.items.all()):
        from .project_settings import engineering_projects
        project_catalog = engineering_projects(include_deleted=True)
    return {
        "id": claim.client_key,
        "recordId": claim.pk,
        "matterGroups": claim.matter_groups,
        "itemReviewSupported": True,
        "itemReviewBatchSupported": True,
        "approvalItemEditSupported": True,
        "approvalItemDeleteSupported": True,
        "invoiceTaxRulesVersion": INVOICE_TAX_RULES_VERSION,
        "expenseCategoryEditVersion": 1,
        "expenseOwnershipEditVersion": OWNERSHIP_EDIT_VERSION,
        "expenseItemFieldEditVersion": 2,
        "expenseItemRemarkVersion": 1,
        "expenseDraftValidationVersion": 2,
        "expenseCategoryAmountVersion": 1,
        "approvalBasicEditVersion": 2,
        "approvalFinanceEditVersion": 1,
        "paymentProofRequired": claim.status == ExpenseClaim.STATUS_PAYMENT and (payment_signers is None or len(payment_signers) == 1),
        "expenseAccountingDepartmentVersion": ACCOUNTING_DEPARTMENT_VERSION,
        "approvalItemMatterGroupCreateSupported": True,
        "claimNumber": claim.claim_number,
        "reason": claim.reason,
        "documentType": claim_document_type(claim, categories),
        "company": claim.company,
        "companyId": claim.company_id,
        "applicant": claim.applicant_name,
        "applicantId": claim.applicant_id,
        "department": claim.department,
        "departmentId": claim.department_id,
        "revision": claim.revision,
        "submissionRound": claim.submission_round,
        "currentNodeId": str(current_node.get("id") or ""),
        "currentApproverNames": current_approver_names,
        "canApprove": can_approve_claim(request, claim) if request is not None else False,
        "canAmend": can_amend_claim(request, claim),
        "canManageWorkflow": is_admin(request) if request is not None else False,
        "canEdit": claim.status in {"draft", "returned"} and request is not None and claim.applicant_id == request_user_id(request) and can_apply(request),
        "canDelete": can_delete_claim(request, claim, actions=actions),
        "deleteBlockedReason": "单据有退回记录，不能删除" if claim.status == ExpenseClaim.STATUS_DRAFT and any(action.action == ExpenseApprovalAction.ACTION_RETURN for action in actions) else "",
        "withdrawalVersion": 1,
        "withdrawTargets": withdraw_targets,
        "canWithdraw": bool(withdraw_targets),
        "alreadyHandledByMe": any(action.actor_id == request_user_id(request) and action.action == "approve" for action in active_node_actions(claim, current_node, actions)) if request is not None else False,
        "bearer": claim.bearer,
        "bearerId": claim.bearer_id,
        "bearerDepartment": claim.bearer_department,
        "bearerDepartmentId": claim.bearer_department_id,
        "recipient": claim.recipient,
        "recipientId": claim.recipient_id,
        "recipients": claim.recipients or ([{"id": claim.recipient_id, "name": claim.recipient}] if claim.recipient else []),
        "travelDays": claim.travel_days,
        # Omit range keys for legacy claims: older clients can echo this payload
        # without accidentally opting into the new required-date contract.
        **({"expenseStartDate": claim.expense_start_date.isoformat() if claim.expense_start_date else "",
            "expenseEndDate": claim.expense_end_date.isoformat() if claim.expense_end_date else ""}
           if claim.expense_start_date or claim.expense_end_date else {}),
        "note": claim.note,
        "amount": float(claim.total_amount),
        "deductibleTax": float(claim.deductible_tax),
        "invoiceCount": claim.invoice_count,
        "status": claim.status,
        "currentNode": claim.current_node,
        "nodeHint": claim.node_hint,
        "auditSummary": approval_audit_summary(claim, actions),
        "waitDuration": approval_processing_time(claim, actions),
        "date": claim.created_at.date().isoformat() if claim.created_at else "",
        "expenseDate": min((item.expense_date.isoformat() for item in claim.items.all() if item.expense_date), default=""),
        "payment": {
            "amount": float(payment.amount), "date": payment.payment_date.isoformat(),
            "reference": payment.reference, "settlementMethod": payment.settlement_method,
            "actor": payment.actor_name, "proofName": payment.proof_name,
            "proofUrl": f"/api/maijie-expense/claims/{claim.pk}/payment-proof",
        } if payment else None,
        "submittedAt": claim.submitted_at.isoformat() if claim.submitted_at else "",
        "updatedAt": claim.updated_at.isoformat() if claim.updated_at else "",
        "returnIssueOptions": return_issue_catalog(claim) if not summary else [],
        "returnItems": return_items,
        "returnNote": latest_return.note if latest_return else "",
        "returnFromNode": latest_return.node if latest_return else "",
        "returnTarget": previous_return_target(claim) if claim.status in {"approving", "finance", "payment"} else None,
        "workflowSnapshot": claim.workflow_snapshot if not summary and isinstance(claim.workflow_snapshot, list) else [],
        "workflowIndex": claim.workflow_index,
        "items": [serialize_item(item, company=claim.company, attachments_detail=detail, review_event=item_reviews.get(item.pk), project_catalog=project_catalog) for item in claim.items.all()] if not summary else [],
        "comments": [
            {
                "role": action.node,
                "nodeId": action.node_id,
                "submissionRound": action.submission_round,
                "author": action.actor_name,
                "time": action.created_at.isoformat(),
                "text": action.note or action.get_action_display(),
                "type": action.get_action_display(),
                "action": action.action,
                "checklist": action.checklist,
                "returnItems": action.return_items,
                "returnTarget": action.return_target,
                "changes": action.changes,
            }
            for action in actions
        ] if detail else [],
        "timeline": timeline_for_claim(claim) if detail else [],
    }


def timeline_for_claim(claim: ExpenseClaim) -> list[dict]:
    from .workflow_returns import active_node_actions
    actions = list(claim.approval_actions.all())
    workflow = claim.workflow_snapshot if isinstance(claim.workflow_snapshot, list) and claim.workflow_snapshot else default_configuration("workflow")
    current_index = min(int(claim.workflow_index or 0), max(len(workflow) - 1, 0))
    cc_records = {}
    for record in claim.cc_records.all():
        if record.submission_round != claim.submission_round:
            continue
        cc_records.setdefault(record.node_id, []).append(record)
    result = []
    for index, node in enumerate(workflow):
        assignee_names = [str(item).strip() for item in node.get("assigneeNames", []) if str(item).strip()]
        node_records = cc_records.get(str(node.get("id") or node.get("name") or "cc"), []) if node.get("type") == "cc" else []
        record_names = [record.recipient_name for record in node_records if record.recipient_name]
        configured_cc_names = [name for _, name in cc_recipients(node)] if node.get("type") == "cc" else []
        owner = claim.applicant_name if node.get("type") == "start" else "、".join(record_names or assignee_names or configured_cc_names) or ("未设置抄送人" if node.get("type") == "cc" else str(node.get("owner") or "系统"))
        state = "done" if index < current_index else "current" if index == current_index else "waiting"
        if claim.status == ExpenseClaim.STATUS_RETURNED and index == current_index:
            state = "returned"
        if claim.status in {ExpenseClaim.STATUS_COMPLETED, ExpenseClaim.STATUS_PAID}:
            state = "done"
        if node.get("type") == "cc":
            if not node_records:
                state = "skipped" if claim.status in {"completed", "paid"} and not cc_recipients(node) else "waiting"
            elif all(record.read_at for record in node_records):
                state = "done"
            else:
                state = "sent"
        latest = next((action for action in reversed(active_node_actions(claim, node, actions)) if action.action in {"approve", "return", "submit", "withdraw"}), None)
        result.append({"id": node.get("id"), "label": node.get("name") or "审批节点", "owner": owner, "type": node.get("type"), "mode": node.get("mode"), "state": state, "actor": latest.actor_name if latest else "", "processedAt": latest.created_at.isoformat() if latest else ""})
    return result


@transaction.atomic
def save_claim(request, payload: dict, attachment_metadata: list[dict], files, *, submit: bool) -> ExpenseClaim:
    # One app-local mutex also serializes invoice reservations and initial draft creation.
    guard, _ = ExpenseConfiguration.objects.get_or_create(key="claim-write-lock", defaults={"data": {}})
    ExpenseConfiguration.objects.select_for_update().get(pk=guard.pk)
    user_id = request_user_id(request)
    user_name = request_user_name(request)
    client_key = text_value(payload, "id", "客户端草稿编号", 80, required=True)
    claim = ExpenseClaim.objects.select_for_update().filter(applicant_id=user_id, client_key=client_key).first()
    if claim is None:
        if payload.get("revision") is not None:
            raise ExpenseConflictError("单据已被删除或不存在，请返回我的单据重新核对")
        claim = ExpenseClaim(applicant_id=user_id, client_key=client_key, claim_number=f"BX{timezone.localdate():%Y%m%d}{uuid.uuid4().hex[:6].upper()}")
    elif claim.status not in {ExpenseClaim.STATUS_DRAFT, ExpenseClaim.STATUS_RETURNED}:
        raise ExpenseValidationError("报销单已提交，不能直接修改；请先撤回后再修改")
    if claim.pk is not None and payload.get("revision") != claim.revision:
        raise ExpenseConflictError("单据已被修改，请重新打开后再保存")
    # Existing browser tabs may omit new metadata. Retain provenance, treating
    # changed amounts as manual edits instead of silently restoring the formula.
    previous = {}
    if claim.pk and isinstance(payload.get("items"), list):
        previous = {str(item.stable_id): item for item in claim.items.all()}
        previous.update({str(item.pk): item for item in claim.items.all()})
        merged_items = []
        for raw in payload["items"]:
            if isinstance(raw, dict):
                existing = previous.get(str(raw.get("stableId") or raw.get("id") or ""))
                if existing and "expenseAttribution" not in raw:
                    raw = {**raw, "expenseAttribution": existing.expense_attribution,
                           "projectId": existing.crm_project_id}
            if isinstance(raw, dict):
                existing = previous.get(str(raw.get("stableId") or raw.get("id") or ""))
                if existing and "matterGroupId" not in raw:
                    raw = {**raw, "matterGroupId": existing.matter_group_id}
                if existing and "cashSubject" not in raw:
                    raw = {**raw, "cashSubject": existing.cash_subject}
                if existing and "accountingSubject" not in raw:
                    raw = {**raw, "accountingSubject": existing.accounting_subject}
                if existing and "accountingDepartment" not in raw and "accountingDepartment" in (existing.recognition_data or {}):
                    raw = {**raw, "accountingDepartment": existing.recognition_data["accountingDepartment"]}
                stored = (existing.recognition_data or {}).get("invoiceTaxMeta") if existing else None
                incoming_meta = raw.get("invoiceTaxMeta")
                legacy_other = isinstance(stored, dict) and "otherTax" in stored and (not isinstance(incoming_meta, dict) or "otherTax" not in incoming_meta)
                if stored is not None and ("invoiceTaxMeta" not in raw or legacy_other):
                    meta = normalize_tax_meta(stored)
                    for key, attribute, source in (("taxAmount", "tax_amount", "taxSource"), ("amountWithoutTax", "amount_without_tax", "netSource")):
                        if optional_decimal_value(raw.get(key), "税务金额") != getattr(existing, attribute):
                            meta[source] = "manual"
                    raw = {**raw, "invoiceTaxMeta": meta}
            merged_items.append(raw)
        payload = {**payload, "items": merged_items}
    # Cached/mobile clients may omit range fields. Preserve saved dates and
    # derive the day count from them instead of trusting an old manual count.
    payload = dict(payload)
    if "matterGroups" not in payload:
        payload["matterGroups"] = claim.matter_groups or []
    for key, stored in (("expenseStartDate", claim.expense_start_date), ("expenseEndDate", claim.expense_end_date)):
        if key not in payload and stored:
            payload[key] = stored.isoformat()
    identities = resolve_claim_identities(request, payload, claim, submit=submit)
    normalized = normalize_claim_payload({**payload, "company": identities["company"], "bearer": identities["bearer"],
                                         "bearerDepartment": identities["bearer_department"], "recipient": identities["recipient"]}, submit=submit, previous_items=previous)
    normalized.update(identities)
    resolve_item_projects(request, normalized["items"], previous, submit=submit)
    from .accounting_departments import resolve_accounting_departments, validate_expense_ownership
    department_id, department_name = (claim.department_id, claim.department) if claim.pk and not submit else identity_department(request)
    resolve_accounting_departments(request, normalized["items"], previous, submit=submit, fallback_department_id=department_id)
    if submit:
        validate_expense_ownership(normalized["items"])
        for item in normalized["items"]:
            item["recognition_data"].pop("ownershipSelectionPending", None)
    uploads = validate_attachment_uploads(files, attachment_metadata, len(normalized["items"]))
    from .application_amounts import apply_application_amounts
    for index, (values, raw) in enumerate(zip(normalized["items"], payload["items"])):
        apply_application_amounts(values, raw, previous.get(str(values["stable_id"])),
                                  receipt_uploaded=any(upload["item_index"] == index and upload["kind"] == "receipt" for upload in uploads), strict=submit,
                                  company_changed=claim.company != identities["company"])
    normalized["deductible_tax"] = sum((item["deductible_tax"] for item in normalized["items"]), Decimal("0"))
    normalized["department"] = department_name
    claim.department_id = department_id
    if submit and not department_id and not bool(getattr(request, "auth_can_use_system_admin", False)):
        raise ExpenseValidationError("当前账号没有有效组织部门，请先在组织架构中维护")

    retained_by_id = {}
    retained_specs = [
        (item_index, attachment)
        for item_index, item in enumerate(normalized["items"])
        for attachment in item.pop("existing_attachments")
    ]
    if retained_specs:
        if claim.pk is None:
            raise ExpenseValidationError("新建报销单不能引用已有附件")
        retained_ids = [attachment["id"] for _, attachment in retained_specs]
        retained_by_id = {
            attachment.pk: attachment
            for attachment in ExpenseAttachment.objects.select_for_update().filter(pk__in=retained_ids, item__claim=claim)
        }
        if len(retained_by_id) != len(retained_ids):
            raise ExpenseValidationError("已有附件不存在或不属于当前报销单")
    if submit:
        for index, values in enumerate(normalized["items"]):
            if receipt_required(values):
                retained_receipts = [retained_by_id[spec["id"]] for item_index, spec in retained_specs if item_index == index and spec["kind"] == "receipt"]
                has_upload = any(upload["item_index"] == index and upload["kind"] == "receipt" for upload in uploads)
                if not has_upload and not any(attachment_file_available(receipt) for receipt in retained_receipts):
                    raise ExpenseValidationError(f"第 {index + 1} 条费用缺少可读取的原始票据，请重新上传")
            if invoice_details_required(values):
                gross = Decimal(values["recognition_data"].get("approvalAmounts", {}).get("invoiceAmount", values["invoice_amount"]))
                if values["amount"] > gross:
                    raise ExpenseValidationError(f"第 {index + 1} 条报销金额不能超过发票价税合计")
    if submit:
        from .claim_requirements import validate_claim_requirements
        def has_receipt(index):
            return any(upload["item_index"] == index and upload["kind"] == "receipt" for upload in uploads) or any(
                item_index == index and spec["kind"] == "receipt" and attachment_file_available(retained_by_id[spec["id"]])
                for item_index, spec in retained_specs)
        validate_claim_requirements(normalized, normalized["items"], receipt_available=has_receipt)
    for field in ("reason", "company", "company_id", "department", "bearer", "bearer_id", "bearer_department", "bearer_department_id", "recipient", "recipient_id", "recipients", "matter_groups", "travel_days", "expense_start_date", "expense_end_date", "note", "total_amount", "deductible_tax"):
        setattr(claim, field, normalized[field])
    claim.applicant_name = user_name
    claim.revision += 1 if claim.pk else 0
    if submit:
        claim.submitted_at = timezone.now()
        claim.submission_round += 1
    elif claim.status == ExpenseClaim.STATUS_DRAFT:
        claim.current_node = "等待申请人提交"
        claim.node_hint = "待提交"
    claim.save()

    old_attachments = list(ExpenseAttachment.objects.select_for_update().filter(item__claim=claim))
    previous_items = {str(item.stable_id): item for item in claim.items.all()}
    previous_items.update({str(item.pk): item for item in claim.items.all()})
    created_items = []
    seen_stable_ids = set()
    for values in normalized["items"]:
        existing_item = previous_items.get(str(values["stable_id"]))
        if existing_item:
            values["stable_id"] = str(existing_item.stable_id)
        if values["stable_id"] in seen_stable_ids:
            raise ExpenseValidationError("费用标识重复，请重新打开单据")
        seen_stable_ids.add(values["stable_id"])
        item = existing_item or ExpenseItem(claim=claim)
        for key, value in values.items():
            setattr(item, key, value)
        item.save()
        created_items.append(item)
    if submit:
        keys = set()
        existing_invoice_keys = {"".join(no.upper().split()) for no in ExpenseItem.objects.exclude(claim=claim).exclude(claim__status="draft").exclude(invoice_no="").values_list("invoice_no", flat=True)}
        for item in created_items:
            if not item.invoice_no:
                continue
            key = "".join(item.invoice_no.upper().split())
            if key in keys:
                raise ExpenseValidationError("同一报销单中存在重复发票，请合并费用明细")
            keys.add(key)
            legacy = key in existing_invoice_keys
            reservation = ExpenseInvoiceReservation.objects.filter(invoice_key=key).exclude(claim=claim).first()
            if legacy or reservation:
                raise ExpenseConflictError("该发票已用于其他报销单，请勿重复报销")
        ExpenseInvoiceReservation.objects.filter(claim=claim).exclude(invoice_key__in=keys).delete()
        for key in sorted(keys):
            ExpenseInvoiceReservation.objects.get_or_create(invoice_key=key, defaults={"claim": claim})
    retained_ids = set()
    for item_index, spec in retained_specs:
        attachment = retained_by_id[spec["id"]]
        attachment.item = created_items[item_index]
        attachment.kind = spec["kind"]
        attachment.save(update_fields=["item", "kind"])
        retained_ids.add(attachment.pk)

    stale_attachments = [attachment for attachment in old_attachments if attachment.pk not in retained_ids]
    stale_files = [(attachment.file.storage, attachment.file.name) for attachment in stale_attachments]
    ExpenseAttachment.objects.filter(pk__in=[attachment.pk for attachment in stale_attachments]).delete()
    claim.items.exclude(pk__in=[item.pk for item in created_items]).delete()
    if submit:
        claim.workflow_snapshot = workflow_snapshot_for_claim(claim, request)
    for upload_values in uploads:
        upload = upload_values["upload"]
        ExpenseAttachment.objects.create(
            item=created_items[upload_values["item_index"]],
            kind=upload_values["kind"],
            file=upload,
            original_name=Path(upload.name).name[:255],
            content_type=upload_values["content_type"],
            size=upload.size,
            uploaded_by=user_id,
        )
    claim.invoice_count = ExpenseAttachment.objects.filter(item__claim=claim, kind=ExpenseAttachment.KIND_RECEIPT).count()
    update_fields = ["invoice_count", "updated_at"]
    if submit:
        advance_workflow(claim, 1, request)
        update_fields.extend(["workflow_snapshot", "workflow_index", "status", "current_node", "node_hint", "submitted_at"])
    claim.save(update_fields=update_fields)
    transaction.on_commit(lambda: [storage.delete(name) for storage, name in stale_files])
    if submit:
        ExpenseApprovalAction.objects.create(claim=claim, node="报销申请", node_id="apply", submission_round=claim.submission_round, action=ExpenseApprovalAction.ACTION_SUBMIT, actor_id=user_id, actor_name=user_name, note="提交审批")
    return ExpenseClaim.objects.prefetch_related("items__attachments", "approval_actions").get(pk=claim.pk)
