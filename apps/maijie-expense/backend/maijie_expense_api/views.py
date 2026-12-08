from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote
import uuid
import hashlib

from django.db import connection, transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncMonth, Coalesce
from django.core.paginator import Paginator
from django.http import FileResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .rail_invoice_tax import INVOICE_TAX_RULES_VERSION, normalize_tax_meta, reconcile_invoice_tax
from .accounting_subjects import ACCOUNTING_SUBJECT_VERSION, ACCOUNTING_SUBJECTS, ACCOUNTING_SUBJECT_DEFAULTS
from .crm_projects import CrmProjectError
from .item_reviews import revoke_returned_item_reviews
from .workflow_returns import active_node_actions, previous_return_target
from .invoice_ocr import InvoiceOcrError, OCR_EXTENSIONS, recognize_invoice_file
from .invoice_ofd_renderer import OfdRenderError, render_ofd_print_pdf
from .models import ExpenseApprovalAction, ExpenseAttachment, ExpenseClaim, ExpenseClaimCcRecord, ExpenseConfiguration, ExpenseItem, ExpenseRoleAssignment, ExpenseRoleRule, ExpensePaymentRecord, ExpenseInvoiceReservation
from .access import identity_department, can_read_claim, eligible_ids, roles as effective_roles, organization, employee_departments, has_module_access, can_apply
from .defaults import DOCUMENT_TYPES, DEFAULT_CONFIGURATIONS, category_document_type, default_configuration
from .expense_categories import effective_categories, recognized_category, CATALOG_VERSION, CATEGORY_GROUPS
from .org_client import AuthOrgClientError, build_department_tree, get_auth_organization_snapshot
from .services import (
    INVOICE_TYPE_VAT_SPECIAL,
    MAX_FILE_SIZE,
    ExpenseValidationError,
    ExpenseConflictError,
    attachment_file_available,
    can_approve,
    can_approve_claim,
    can_delete_claim,
    can_approve_status,
    can_view_cc,
    can_view_approval_claim,
    advance_workflow,
    apply_workflow_step,
    current_workflow_node,
    decimal_value,
    optional_decimal_value,
    expense_category_map,
    invoice_deduction_result,
    next_approval_index,
    normalize_invoice_type,
    parse_request_payload,
    request_user_id,
    request_user_name,
    normalize_return_items,
    save_claim,
    serialize_claim,
    validate_attachment_uploads,
)


APPROVAL_CHECKLIST_IDS_BY_STATUS = {
    ExpenseClaim.STATUS_APPROVING: ("truth", "necessity", "ownership", "budget"),
    ExpenseClaim.STATUS_FINANCE: ("invoice_truth", "invoice_header", "expense_standard"),
    ExpenseClaim.STATUS_PAYMENT: ("prior_approvals", "payment_amount", "payment_risk"),
}


def _error(message: str, *, status: int, code: str) -> JsonResponse:
    return JsonResponse({"ok": False, "error": message, "code": code}, status=status)


def _json_body(request) -> dict | None:
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _normalize_approval_checklist(value, allowed_ids: tuple[str, ...]) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > len(allowed_ids):
        raise ValueError("审批核对项格式错误")
    if all(isinstance(item, bool) for item in value):
        return [item_id for item_id, checked in zip(allowed_ids, value) if checked]
    normalized = []
    for item in value:
        item_id = str(item or "").strip()
        if item_id not in allowed_ids or item_id in normalized:
            raise ValueError("审批核对项格式错误")
        normalized.append(item_id)
    return normalized


def _config_text(value, label: str, max_length: int, *, required: bool = False) -> str:
    normalized = str(value or "").strip()
    if required and not normalized:
        raise ValueError(f"{label}不能为空")
    if len(normalized) > max_length:
        raise ValueError(f"{label}不能超过 {max_length} 个字符")
    return normalized


def _normalize_configuration(key: str, data):
    if not isinstance(data, list) or len(data) > 200:
        raise ValueError("配置必须是数组且不能超过 200 条")
    normalized = []
    seen_ids = set()
    seen_names = set()
    for index, raw in enumerate(data):
        if not isinstance(raw, dict):
            raise ValueError(f"第 {index + 1} 条配置格式错误")
        item_id = _config_text(raw.get("id"), f"第 {index + 1} 条配置编号", 80, required=True)
        if item_id in seen_ids:
            raise ValueError(f"第 {index + 1} 条配置编号重复")
        seen_ids.add(item_id)
        if key == "invoice-titles":
            name = _config_text(raw.get("name"), f"第 {index + 1} 条抬头名称", 255, required=True)
            if name in seen_names:
                raise ValueError(f"第 {index + 1} 条抬头名称重复")
            seen_names.add(name)
            normalized.append({
                "id": item_id,
                "name": name,
                "taxNumber": _config_text(raw.get("taxNumber"), f"第 {index + 1} 条税号", 64, required=True),
                "phone": _config_text(raw.get("phone"), f"第 {index + 1} 条电话", 64),
                "bank": _config_text(raw.get("bank"), f"第 {index + 1} 条开户行", 255),
                "accountSuffix": _config_text(raw.get("accountSuffix"), f"第 {index + 1} 条账号尾号", 32),
                "enabled": raw.get("enabled") is not False,
            })
        elif key == "expense-categories":
            name = _config_text(raw.get("name"), f"第 {index + 1} 条分类名称", 64, required=True)
            code = _config_text(raw.get("code"), f"第 {index + 1} 条分类编码", 64, required=True)
            document_type = _config_text(raw.get("documentType"), f"第 {index + 1} 条单据类型", 32)
            if document_type and document_type not in DOCUMENT_TYPES:
                raise ValueError(f"第 {index + 1} 条单据类型无效")
            if name in seen_names:
                raise ValueError(f"第 {index + 1} 条分类名称重复")
            seen_names.add(name)
            group = _config_text(raw.get("group"), f"第 {index + 1} 条分类分组", 64)
            if group and group not in [*CATEGORY_GROUPS, "历史类型", "其他类型"]:
                raise ValueError(f"第 {index + 1} 条分类分组无效")
            normalized.append({
                "id": item_id,
                "name": name,
                "code": code,
                "description": _config_text(raw.get("description"), f"第 {index + 1} 条使用说明", 500),
                "requiresInvoice": raw.get("requiresInvoice") is not False,
                "documentType": document_type or category_document_type({"name": name, "code": code}),
                "enabled": raw.get("enabled") is not False,
                **({"group": group, "catalogVersion": CATALOG_VERSION, "legacyOnly": raw.get("legacyOnly") is True}
                   if raw.get("catalogVersion") == CATALOG_VERSION else {}),
            })
        else:
            node_type = _config_text(raw.get("type"), f"第 {index + 1} 条节点类型", 32, required=True)
            if node_type not in {"start", "approval", "cc", "condition", "end"}:
                raise ValueError(f"第 {index + 1} 条节点类型无效")
            node_name = _config_text(raw.get("name"), f"第 {index + 1} 条节点名称", 64, required=True)
            if node_name in seen_names:
                raise ValueError(f"第 {index + 1} 条节点名称重复")
            seen_names.add(node_name)
            assignee_ids = raw.get("assigneeIds") or []
            assignee_names = raw.get("assigneeNames") or []
            if not isinstance(assignee_ids, list) or not isinstance(assignee_names, list) or len(assignee_ids) > 20 or len(assignee_names) > 20:
                raise ValueError(f"第 {index + 1} 条节点人员格式错误")
            normalized_assignee_ids = [_config_text(item, f"第 {index + 1} 条节点人员", 64, required=True) for item in assignee_ids]
            normalized_assignee_names = [_config_text(item, f"第 {index + 1} 条节点人员名称", 128, required=True) for item in assignee_names]
            if len(normalized_assignee_ids) != len(normalized_assignee_names) or len(set(normalized_assignee_ids)) != len(normalized_assignee_ids):
                raise ValueError(f"第 {index + 1} 条节点人员格式错误")
            node = {
                "id": item_id,
                "name": node_name,
                "owner": _config_text(raw.get("owner"), f"第 {index + 1} 条节点负责人", 128),
                "type": node_type,
                "mode": _config_text(raw.get("mode"), f"第 {index + 1} 条审批模式", 32),
                "description": _config_text(raw.get("description"), f"第 {index + 1} 条节点说明", 500),
                "required": bool(raw.get("required")),
                "assigneeIds": normalized_assignee_ids,
                "assigneeNames": normalized_assignee_names,
            }
            rule = raw.get("assignmentRule")
            if rule:
                if node_type != "approval" or rule not in {"departmentManager", "company"} or normalized_assignee_ids:
                    raise ValueError("动态分配规则必须用于审批节点，且不能同时指定人员")
                node["assignmentRule"] = rule
                if rule == "company":
                    mapping = raw.get("companyAssignees")
                    if not isinstance(mapping, dict) or not mapping or len(mapping) > 200:
                        raise ValueError("请配置公司与付款确认人的对应关系")
                    node["companyAssignees"] = {
                        _config_text(company, "公司名称", 255, required=True): _config_text(uid, "付款确认人", 64, required=True)
                        for company, uid in mapping.items()
                    }
            if node_type == "approval" and (item_id == "payment" or "付款" in node_name or node["owner"] == "付款人") and node["mode"] == "会签":
                if len(normalized_assignee_ids) < 2:
                    raise ValueError("付款确认会签至少需要指定两位人员")
                node["required"] = True
            if node_type == "condition":
                condition = raw.get("condition") or {}
                if not isinstance(condition, dict):
                    raise ValueError(f"第 {index + 1} 条条件格式错误")
                field = _config_text(condition.get("field"), f"第 {index + 1} 条条件字段", 32, required=True)
                operator = _config_text(condition.get("operator"), f"第 {index + 1} 条条件运算符", 16, required=True)
                if field not in {"amount", "company", "department", "bearerDepartment", "documentType", "category"}:
                    raise ValueError(f"第 {index + 1} 条条件字段无效")
                if operator not in {"eq", "neq", "contains", "gt", "gte", "lt", "lte"}:
                    raise ValueError(f"第 {index + 1} 条条件运算符无效")
                node["condition"] = {
                    "field": field,
                    "operator": operator,
                    "value": _config_text(condition.get("value"), f"第 {index + 1} 条条件值", 128, required=True),
                }
            normalized.append(node)
    if key == "workflow":
        if len(normalized) < 3 or normalized[0]["type"] != "start" or normalized[-1]["type"] != "end":
            raise ValueError("审批流程必须以开始节点开头、完成节点结尾")
        if not any(node["type"] == "approval" for node in normalized):
            raise ValueError("审批流程至少需要一个审批节点")
        for index, node in enumerate(normalized):
            if node["type"] == "condition" and (index + 1 >= len(normalized) or normalized[index + 1]["type"] not in {"approval", "cc"}):
                raise ValueError("条件节点后必须紧跟审批或抄送节点")
    return normalized


def _claim_queryset():
    return ExpenseClaim.objects.select_related("payment_record").prefetch_related("items__attachments", "approval_actions", "cc_records")


def _list_response(request, queryset, *, pending_count=0, extra=None):
    """Filter and page before serializing. Reports use their own field-light endpoint."""
    source = queryset
    keyword = str(request.GET.get("query") or "").strip()[:100]
    if keyword:
        queryset = queryset.filter(Q(claim_number__icontains=keyword) | Q(reason__icontains=keyword) | Q(applicant_name__icontains=keyword))
    selected_status = request.GET.get("status", "all")
    if selected_status == "pending":
        queryset = queryset.filter(status__in=["approving", "finance", "payment"])
    elif selected_status == "submitted":
        queryset = queryset.exclude(status__in=["draft", "returned"])
    elif selected_status == "completed":
        queryset = queryset.filter(status__in=["completed", "paid"])
    elif selected_status not in {"all", ""}:
        queryset = queryset.filter(status=selected_status)
    for parameter, field in [("node", "current_node"), ("department", "department")]:
        if request.GET.get(parameter) not in {None, "", "all"}:
            queryset = queryset.filter(**{field: request.GET[parameter]})
    for parameter, lookup in [("startDate", "created_at__date__gte"), ("endDate", "created_at__date__lte")]:
        if request.GET.get(parameter):
            from .services import date_value
            try: queryset = queryset.filter(**{lookup: date_value(request.GET[parameter], "筛选日期")})
            except ExpenseValidationError as exc: return _error(str(exc), status=400, code="INVALID_FILTER")
    document_type = request.GET.get("documentType")
    if document_type in DOCUMENT_TYPES:
        special = [name for name, category in expense_category_map().items() if category_document_type(category) == "专用报销单"]
        special_claims = ExpenseItem.objects.filter(category__in=special).values("claim_id")
        queryset = queryset.filter(pk__in=special_claims) if document_type == "专用报销单" else queryset.exclude(pk__in=special_claims)
    if selected_status == "pending" and request.path.endswith("approvals"):
        queryset = queryset.filter(pk__in=[claim.pk for claim in queryset if can_approve_claim(request, claim)])
    paginator = Paginator(queryset, 20)
    page = paginator.get_page(request.GET.get("page", 1))
    categories = expense_category_map()
    return JsonResponse({"items": [serialize_claim(claim, categories, request=request, detail=False, summary=True) for claim in page], "count": paginator.count,
                         "page": page.number, "pages": paginator.num_pages, "pendingCount": pending_count,
                         "filterOptions": {"departments": list(source.order_by().values_list("department", flat=True).distinct()), "nodes": list(source.order_by().values_list("current_node", flat=True).distinct())}, **(extra or {})})


def _monthly_report_benchmarks() -> list[dict]:
    rows = (
        ExpenseClaim.objects.exclude(status=ExpenseClaim.STATUS_DRAFT)
        .annotate(month=TruncMonth(Coalesce("submitted_at", "created_at")))
        .values("month")
        .annotate(
            total=Sum("total_amount"),
            people=Count("applicant_id", distinct=True),
            departments=Count("department", filter=~Q(department=""), distinct=True),
        )
        .order_by("month")
    )
    return [
        {
            "month": row["month"].strftime("%Y-%m"),
            "companyPerPerson": float((row["total"] or 0) / max(row["people"], 1)),
            "companyPerDepartment": float((row["total"] or 0) / max(row["departments"], 1)),
        }
        for row in rows
        if row["month"] is not None
    ]


def health(_request):
    return JsonResponse({"ok": True})


def health_live(_request):
    return JsonResponse({"ok": True})


def health_ready(_request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        return JsonResponse({"ok": False, "code": "DATABASE_UNAVAILABLE", "database": "unavailable"}, status=503)
    return JsonResponse({"ok": True, "database": "ok"})


def session(request):
    from .accounting_departments import ACCOUNTING_DEPARTMENT_VERSION, OWNERSHIP_EDIT_VERSION
    from .information_catalogs import accounting_directory
    user_id = request_user_id(request)
    role_names = sorted(effective_roles(request))
    return JsonResponse({
        "ok": True,
        "userId": user_id,
        "name": request_user_name(request),
        "actorUserId": request.auth_actor_user_id,
        "actorName": request.auth_actor_name,
        "isProxying": request.auth_is_proxy,
        "canUseSystemAdmin": request.auth_can_use_system_admin,
        "canManageApp": bool(request.auth_can_use_system_admin or ExpenseRoleAssignment.ROLE_ADMIN in role_names),
        "expenseRoles": role_names,
        "canApplyExpense": can_apply(request),
        "expenseApplicantPermissionVersion": 1,
        "expenseCategoryEditVersion": 1,
        "expenseOwnershipEditVersion": OWNERSHIP_EDIT_VERSION,
        "expenseItemFieldEditVersion": 2,
        "expenseDraftValidationVersion": 2,
        "expenseCategoryAmountVersion": 1,
        "expenseAccountingAmountsVersion": 2,
        "invoiceTaxRulesVersion": INVOICE_TAX_RULES_VERSION,
        "expenseAttributionVersion": 1,
        "expenseAccountingDepartmentVersion": ACCOUNTING_DEPARTMENT_VERSION,
        "expenseCashSubjectVersion": 1,
        "expenseCashInvoiceVersion": 1,
        "expenseAccountingSubjectVersion": ACCOUNTING_SUBJECT_VERSION,
        **accounting_directory(),
        "expenseRecipientsVersion": 1,
        "expenseDateRangeVersion": 1,
        "expenseMatterGroupsVersion": 1,
    })


@csrf_exempt
@require_GET
def claim_collection(request):
    queryset = _claim_queryset().filter(applicant_id=request_user_id(request))
    return _list_response(request, queryset)


@require_GET
def report_collection(request):
    user_id = request_user_id(request)
    roles = effective_roles(request)
    can_view_company = bool(getattr(request, "auth_can_use_system_admin", False)) or bool(
        roles.intersection({ExpenseRoleAssignment.ROLE_ADMIN, ExpenseRoleAssignment.ROLE_FINANCE})
    )
    can_view_department = can_view_company or ExpenseRoleAssignment.ROLE_APPROVER in roles
    try:
        department_id, current_department = identity_department(request)
    except AuthOrgClientError as exc:
        return _error(str(exc), status=exc.status_code, code="AUTH_ORG_UNAVAILABLE")

    queryset = _claim_queryset().exclude(status=ExpenseClaim.STATUS_DRAFT)
    allowed_scopes = ["personal"]
    if can_view_company:
        allowed_scopes.extend(["department", "company"])
    elif can_view_department:
        allowed_scopes.append("department")
        _, employees, _ = organization(request)
        colleague_ids = [uid for uid, employee in employees.items() if any(str(dept.get("deptId") or dept.get("id")) == department_id for dept in employee_departments(employee))]
        queryset = queryset.filter(Q(department_id=department_id) | Q(department_id="", applicant_id__in=colleague_ids)) if department_id else queryset.filter(applicant_id=user_id)
    else:
        queryset = queryset.filter(applicant_id=user_id)

    categories = expense_category_map()
    items = [serialize_claim(claim, categories, request=request, detail=False) for claim in queryset]
    return JsonResponse({
        "items": items,
        "count": len(items),
        "allowedScopes": allowed_scopes,
        "currentDepartment": current_department or "未设置部门",
        "monthlyBenchmarks": _monthly_report_benchmarks(),
    })


@csrf_exempt
@require_POST
def claim_save(request):
    if not can_apply(request):
        return _error("没有申报权限，请联系报销管理员", status=403, code="EXPENSE_APPLICANT_REQUIRED")
    submit = str(request.GET.get("submit") or "").lower() in {"1", "true", "yes"}
    try:
        payload, attachment_metadata, files = parse_request_payload(request)
        claim = save_claim(request, payload, attachment_metadata, files, submit=submit)
    except ExpenseConflictError as exc:
        return _error(str(exc), status=409, code="CLAIM_CONFLICT")
    except CrmProjectError as exc:
        return _error(str(exc), status=exc.status_code, code="CRM_PROJECT_UNAVAILABLE")
    except AuthOrgClientError as exc:
        return _error(str(exc), status=exc.status_code, code="AUTH_ORG_UNAVAILABLE")
    except ExpenseValidationError as exc:
        return _error(str(exc), status=400, code="INVALID_EXPENSE_CLAIM")
    return JsonResponse({"ok": True, "item": serialize_claim(claim, request=request)}, status=201)


@csrf_exempt
@require_POST
def invoice_ocr_recognize(request):
    upload = request.FILES.get("file")
    if upload is None or set(request.FILES) != {"file"}:
        return _error("请选择一个票据文件", status=400, code="INVALID_OCR_FILE")
    extension = Path(upload.name).suffix.lower()
    if extension not in OCR_EXTENSIONS:
        return _error("OCR 仅支持 PDF、OFD、JPG 和 PNG", status=400, code="INVALID_OCR_FILE")
    try:
        validate_attachment_uploads(
            request.FILES,
            [{"field": "file", "itemIndex": 0, "kind": ExpenseAttachment.KIND_RECEIPT}],
            1,
        )
        result = recognize_invoice_file(upload, extension)
        if result.get("fields", {}).get("category"):
            fields = dict(result["fields"])
            fields["category"] = recognized_category(fields, expense_category_map().values())
            result = {**result, "fields": fields}
            if not fields["category"]:
                result["missingFields"] = list(dict.fromkeys([*result.get("missingFields", []), "费用类型"]))
                result["warnings"] = [*result.get("warnings", []), "请按实际用途选择费用类型"]
                if result.get("status") == "recognized":
                    result["status"] = "partial"
    except ExpenseValidationError as exc:
        return _error(str(exc), status=400, code="INVALID_OCR_FILE")
    except InvoiceOcrError as exc:
        return _error(str(exc), status=422, code="INVOICE_OCR_FAILED")
    return JsonResponse({"ok": True, **result})


@csrf_exempt
@require_POST
def claim_withdraw(request, claim_id: int):
    from .withdrawals import withdraw_claim
    from .services import ExpenseConflictError
    try:
        claim = withdraw_claim(request, claim_id, _json_body(request))
    except ExpenseClaim.DoesNotExist:
        return _error("报销单不存在", status=404, code="CLAIM_NOT_FOUND")
    except PermissionError as exc:
        return _error(str(exc), status=403, code="WITHDRAW_PERMISSION_REQUIRED")
    except ExpenseConflictError as exc:
        return _error(str(exc), status=409, code="WITHDRAW_CONTEXT_CHANGED")
    except ExpenseValidationError as exc:
        return _error(str(exc), status=400, code="INVALID_WITHDRAWAL")
    except AuthOrgClientError as exc:
        return _error(str(exc), status=exc.status_code, code="AUTH_ORG_UNAVAILABLE")
    return JsonResponse({"ok": True, "item": serialize_claim(_claim_queryset().get(pk=claim.pk), request=request)})


@csrf_exempt
@require_POST
def claim_delete(request, claim_id: int):
    body = _json_body(request)
    revision = body.get("revision") if body is not None else None
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 1:
        return _error("请重新加载单据后再删除", status=400, code="CLAIM_REVISION_REQUIRED")
    try:
        with transaction.atomic():
            claim = ExpenseClaim.objects.select_for_update().get(pk=claim_id, applicant_id=request_user_id(request))
            if not can_delete_claim(request, claim):
                return _error("仅待提交且没有退回记录的单据允许删除", status=409, code="CLAIM_NOT_DELETABLE")
            if claim.revision != revision:
                return _error("单据已被修改，请重新加载后再删除", status=409, code="CLAIM_CONFLICT")
            files = [(attachment.file.storage, attachment.file.name) for attachment in ExpenseAttachment.objects.filter(item__claim=claim)]
            claim.delete()
            # Files are removed only after the database deletion commits.
            transaction.on_commit(lambda: [storage.delete(name) for storage, name in files], robust=True)
    except ExpenseClaim.DoesNotExist:
        return _error("单据不存在或无权删除", status=404, code="CLAIM_NOT_FOUND")
    return JsonResponse({"ok": True, "recordId": claim_id})


@require_GET
def approval_collection(request):
    if not can_approve(request):
        return JsonResponse({"items": [], "count": 0, "pendingCount": 0})
    queryset = list(ExpenseClaim.objects.prefetch_related("approval_actions").exclude(status=ExpenseClaim.STATUS_DRAFT))
    queryset = [claim for claim in queryset if can_view_approval_claim(request, claim)]
    pending_count = sum(1 for claim in queryset if claim.status in {ExpenseClaim.STATUS_APPROVING, ExpenseClaim.STATUS_FINANCE, ExpenseClaim.STATUS_PAYMENT} and can_approve_claim(request, claim))
    return _list_response(request, _claim_queryset().filter(pk__in=[claim.pk for claim in queryset]), pending_count=pending_count)


@require_GET
def cc_collection(request):
    if not can_view_cc(request):
        return JsonResponse({"items": [], "count": 0, "unreadCount": 0, "canView": False})
    record_queryset = ExpenseClaimCcRecord.objects.filter(recipient_id=request_user_id(request))
    all_records = record_queryset
    unread_count = all_records.filter(read_at__isnull=True).count()
    keyword = str(request.GET.get("query") or "").strip()[:100]
    if keyword:
        record_queryset = record_queryset.filter(Q(claim__claim_number__icontains=keyword) | Q(claim__reason__icontains=keyword) | Q(claim__applicant_name__icontains=keyword))
    selected_status = request.GET.get("status", "all")
    if selected_status == "completed":
        record_queryset = record_queryset.filter(claim__status__in=["completed", "paid"])
    elif selected_status == "submitted":
        record_queryset = record_queryset.exclude(claim__status__in=["draft", "returned"])
    elif selected_status not in {"all", ""}:
        record_queryset = record_queryset.filter(claim__status=selected_status)
    if request.GET.get("node") not in {None, "", "all"}:
        record_queryset = record_queryset.filter(claim__current_node=request.GET["node"])
    for parameter, lookup in [("startDate", "claim__created_at__date__gte"), ("endDate", "claim__created_at__date__lte")]:
        if request.GET.get(parameter):
            from .services import date_value
            try: record_queryset = record_queryset.filter(**{lookup: date_value(request.GET[parameter], "筛选日期")})
            except ExpenseValidationError as exc: return _error(str(exc), status=400, code="INVALID_FILTER")
    document_type = request.GET.get("documentType")
    if document_type in DOCUMENT_TYPES:
        special = [name for name, category in expense_category_map().items() if category_document_type(category) == "专用报销单"]
        special_claims = ExpenseItem.objects.filter(category__in=special).values("claim_id")
        record_queryset = record_queryset.filter(claim_id__in=special_claims) if document_type == "专用报销单" else record_queryset.exclude(claim_id__in=special_claims)
    paginator = Paginator(record_queryset, 20)
    page = paginator.get_page(request.GET.get("page", 1))
    claims_by_id = {claim.pk: claim for claim in _claim_queryset().filter(pk__in=[record.claim_id for record in page])}
    records = list(page)
    items = []
    for record in records:
        item = serialize_claim(claims_by_id[record.claim_id], detail=False, summary=True)
        item.update({
            "ccRecordId": record.pk,
            "ccNode": record.node_name,
            "ccReadAt": record.read_at.isoformat() if record.read_at else "",
            "ccSubmissionRound": record.submission_round,
        })
        items.append(item)
    return JsonResponse({
        "items": items,
        "count": paginator.count,
        "page": page.number, "pages": paginator.num_pages,
        "filterOptions": {"nodes": list(all_records.order_by().values_list("claim__current_node", flat=True).distinct())},
        "unreadCount": unread_count,
        "canView": True,
    })


@csrf_exempt
@require_POST
def cc_mark_read(request, record_id: int):
    record = ExpenseClaimCcRecord.objects.filter(pk=record_id, recipient_id=request_user_id(request)).first()
    if record is None:
        return _error("抄送记录不存在", status=404, code="CC_RECORD_NOT_FOUND")
    if record.read_at is None:
        record.read_at = timezone.now()
        record.save(update_fields=["read_at"])
    return JsonResponse({"ok": True, "recordId": record.pk, "readAt": record.read_at.isoformat()})


def _workflow_eligible_approver_ids(node: dict) -> set[str]:
    direct_ids = {str(item).strip() for item in node.get("assigneeIds", []) if str(item).strip()}
    if direct_ids:
        return direct_ids
    owner = str(node.get("owner") or "").strip()
    role = ExpenseRoleAssignment.ROLE_FINANCE if owner in {"财务", "付款人"} else ExpenseRoleAssignment.ROLE_APPROVER
    return set(ExpenseRoleAssignment.objects.filter(role=role).values_list("user_id", flat=True))


def _approval_admin(request) -> bool:
    return bool(getattr(request, "auth_can_use_system_admin", False)) or "admin" in effective_roles(request)


@csrf_exempt
@require_POST
def approval_decision(request, claim_id: int):
    from .services import remaining_payment_signers
    if not can_approve(request):
        return _error("当前账号没有审批权限", status=403, code="APPROVAL_PERMISSION_REQUIRED")
    try:
        payload = json.loads(request.POST.get("payload", "{}")) if request.content_type and request.content_type.startswith("multipart/form-data") else _json_body(request)
    except json.JSONDecodeError:
        payload = None
    if not isinstance(payload, dict):
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    decision = str(payload.get("decision") or "").strip()
    note = str(payload.get("note") or "").strip()[:1000]
    if decision not in {"approve", "return"}:
        return _error("审批动作无效", status=400, code="INVALID_APPROVAL_DECISION")
    if decision == "return" and not note:
        return _error("退回时必须填写审批意见", status=400, code="APPROVAL_NOTE_REQUIRED")
    try:
        with transaction.atomic():
            claim = ExpenseClaim.objects.select_for_update().get(pk=claim_id)
            node = current_workflow_node(claim)
            operation_key = str(payload.get("operationKey") or "").strip()
            proof_digest = ""
            if request.FILES.get("proof"):
                proof_upload = request.FILES["proof"]
                file_hash = hashlib.sha256()
                for chunk in proof_upload.chunks(): file_hash.update(chunk)
                proof_upload.seek(0)
                proof_digest = file_hash.hexdigest()
            digest = hashlib.sha256((json.dumps(payload, sort_keys=True, ensure_ascii=False) + proof_digest).encode()).hexdigest()
            if not operation_key or len(operation_key) > 80:
                return _error("请刷新单据后再提交审批", status=400, code="APPROVAL_CONTEXT_REQUIRED")
            previous = claim.approval_actions.filter(operation_key=operation_key).first()
            if previous:
                if previous.actor_id != request_user_id(request) or previous.request_digest != digest:
                    return _error("审批操作编号已被使用", status=409, code="APPROVAL_OPERATION_CONFLICT")
                return JsonResponse({"ok": True, "item": serialize_claim(_claim_queryset().get(pk=claim_id), request=request)})
            if payload.get("submissionRound") != claim.submission_round or payload.get("nodeId") != str(node.get("id") or "") or payload.get("revision") != claim.revision:
                return _error("审批节点或单据已变化，请刷新后重新核对", status=409, code="APPROVAL_CONTEXT_CHANGED")
            if claim.status not in {ExpenseClaim.STATUS_APPROVING, ExpenseClaim.STATUS_FINANCE, ExpenseClaim.STATUS_PAYMENT}:
                return _error("当前状态不允许审批", status=409, code="CLAIM_NOT_APPROVABLE")
            if not can_approve_claim(request, claim):
                return _error("当前账号没有该节点的审批权限", status=403, code="APPROVAL_NODE_PERMISSION_REQUIRED")
            expected_checklist = APPROVAL_CHECKLIST_IDS_BY_STATUS[claim.status]
            try:
                checklist = _normalize_approval_checklist(payload.get("checklist"), expected_checklist)
            except ValueError as exc:
                return _error(str(exc), status=400, code="APPROVAL_CHECKLIST_REQUIRED")
            try:
                return_items = normalize_return_items(payload.get("returnItems"), claim) if decision == "return" else []
            except ValueError as exc:
                return _error(str(exc), status=400, code="APPROVAL_RETURN_ITEMS_REQUIRED")
            if decision == "approve" and set(checklist) != set(expected_checklist):
                return _error("通过前必须完成当前节点的全部核对项", status=400, code="APPROVAL_CHECKLIST_REQUIRED")
            if decision == "approve":
                from .claim_requirements import validate_claim_requirements
                try:
                    validate_claim_requirements(claim)
                except ExpenseValidationError as exc:
                    return _error(str(exc), status=400, code="EXPENSE_REQUIRED_FIELDS_INCOMPLETE")
            current_node = claim.current_node
            actor_id = request_user_id(request)
            payment_signers = remaining_payment_signers(claim, node)
            if decision == "approve" and any(entry.action == "approve" and entry.actor_id == actor_id for entry in active_node_actions(claim, node)):
                return _error("当前节点已经提交过审批结果", status=409, code="APPROVAL_ALREADY_DECIDED")
            return_target = {}
            if decision == "return":
                revoke_returned_item_reviews(request, claim, return_items)
                return_target = {**previous_return_target(claim), "revision": claim.revision + 1}
                if return_target["type"] == "approval":
                    apply_workflow_step(claim, return_target["workflowIndex"])
                    claim.node_hint = f"{current_node}退回 · {claim.node_hint}"[:128]
                else:
                    claim.status = ExpenseClaim.STATUS_RETURNED
                    claim.workflow_index = return_target["workflowIndex"]
                    claim.current_node = "申请人补充材料"
                    claim.node_hint = note[:128]
                action = ExpenseApprovalAction.ACTION_RETURN
            else:
                action = ExpenseApprovalAction.ACTION_APPROVE
            payment_values = None
            if decision == "approve" and claim.status == "payment" and (payment_signers is None or payment_signers == {actor_id}):
                payment = payload.get("payment") or {}
                try:
                    if not isinstance(payment, dict):
                        raise ExpenseValidationError("付款信息格式错误")
                    amount = decimal_value(payment.get("amount"), "实际付款金额")
                    from .services import date_value, text_value
                    paid_date = date_value(payment.get("date"), "付款日期")
                    reference = text_value(payment, "reference", "付款流水号", 128, required=True)
                    if amount != claim.total_amount or paid_date > timezone.localdate() or paid_date < timezone.localdate(claim.submitted_at or claim.created_at):
                        raise ExpenseValidationError("付款金额须与本单一致，付款日期须在提交日至今天之间")
                    method = payment.get("settlementMethod")
                    if method not in {"personal", "corporate"}:
                        raise ExpenseValidationError("请选择结算方式")
                    uploads = validate_attachment_uploads(request.FILES, [{"field": "proof", "itemIndex": 0, "kind": "supplement"}] if request.FILES else [], 1)
                    if len(uploads) != 1:
                        raise ExpenseValidationError("请上传付款凭证")
                    if ExpensePaymentRecord.objects.filter(claim=claim).exists():
                        raise ExpenseValidationError("该报销单已有付款记录，请勿重复确认")
                    proof = uploads[0]
                except ExpenseValidationError as exc:
                    return _error(str(exc), status=400, code="PAYMENT_DETAILS_REQUIRED")
                payment_values = dict(claim=claim, amount=amount, payment_date=paid_date, reference=reference, settlement_method=method, proof=proof["upload"], proof_name=Path(proof["upload"].name).name[:255], proof_type=proof["content_type"], actor_id=actor_id, actor_name=request_user_name(request))
            elif decision == "approve" and payment_signers is not None and (payload.get("payment") or request.FILES):
                return _error("请先完成会签，最后一位确认人填写付款信息和上传凭证", status=400, code="PAYMENT_PROOF_NOT_YET_REQUIRED")
            ExpenseApprovalAction.objects.create(
                claim=claim,
                node=current_node,
                node_id=str(node.get("id") or ""), submission_round=claim.submission_round,
                operation_key=operation_key, request_digest=digest,
                action=action,
                actor_id=actor_id,
                actor_name=request_user_name(request),
                note=note,
                checklist=checklist,
                return_items=return_items,
                return_target=return_target,
            )
            if decision == "approve":
                node = current_workflow_node(claim)
                eligible = set(node.get("assigneeIds", [])) if payment_signers is not None else eligible_ids(request, claim, node)
                approved_ids = {entry.actor_id for entry in active_node_actions(claim, node) if entry.action == "approve"}
                waiting_for_cosign = node.get("mode") == "会签" and eligible and (payment_signers is not None or not _approval_admin(request)) and not eligible.issubset(approved_ids)
                if waiting_for_cosign:
                    claim.node_hint = f"会签进度 {len(approved_ids & eligible)}/{len(eligible)}"[:128]
                else:
                    advance_workflow(claim, int(claim.workflow_index or 0) + 1, request)
            if payment_values:
                ExpensePaymentRecord.objects.create(**payment_values)
            claim.revision += 1
            claim.save(update_fields=["status", "current_node", "node_hint", "workflow_index", "workflow_snapshot", "revision", "updated_at"])
    except ExpenseClaim.DoesNotExist:
        return _error("报销单不存在", status=404, code="CLAIM_NOT_FOUND")
    except AuthOrgClientError as exc:
        return _error(str(exc), status=exc.status_code, code="AUTH_ORG_UNAVAILABLE")
    except ExpenseValidationError as exc:
        return _error(str(exc), status=400, code="WORKFLOW_CONFIGURATION_INVALID")
    claim = _claim_queryset().get(pk=claim_id)
    return JsonResponse({"ok": True, "item": serialize_claim(claim, request=request)})


@csrf_exempt
@require_POST
def approval_add_approver(request, claim_id: int):
    payload = _json_body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    try:
        user_id = _config_text(payload.get("userId"), "审批人", 64, required=True)
    except ValueError as exc:
        return _error(str(exc), status=400, code="INVALID_ADDITIONAL_APPROVER")
    reassign = payload.get("reassign") is True
    if reassign and not _approval_admin(request):
        return _error("只有管理员可以改派当前处理人", status=403, code="WORKFLOW_ADMIN_REQUIRED")
    if user_id == request_user_id(request) and not reassign:
        return _error("不能将自己添加为下一位审批人", status=400, code="INVALID_ADDITIONAL_APPROVER")
    try:
        _departments, employees, _revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        return _error(str(exc), status=exc.status_code, code="AUTH_ORG_UNAVAILABLE")
    employee = next((item for item in employees if str(item.get("userId") or item.get("id") or "").strip() == user_id), None)
    if employee is None:
        return _error("审批人不在当前组织目录中", status=400, code="INVALID_ADDITIONAL_APPROVER")
    if str(employee.get("employmentStatus") or "active").lower() not in {"active", "employed", "在职"} or str(employee.get("accountStatus") or "enabled").lower() not in {"enabled", "active", "启用"}:
        return _error("只能添加在职且账号启用的审批人", status=400, code="INVALID_ADDITIONAL_APPROVER")
    try:
        if not has_module_access(request, user_id):
            return _error("该人员没有报销访问权限，请先在报销权限设置中授权，再加签或改派", status=400, code="APPROVER_ACCESS_REQUIRED")
    except AuthOrgClientError as exc:
        return _error(str(exc), status=exc.status_code, code="AUTH_ORG_UNAVAILABLE")
    user_name = str(employee.get("name") or employee.get("rawName") or user_id).strip()[:128]
    try:
        with transaction.atomic():
            claim = ExpenseClaim.objects.select_for_update().get(pk=claim_id)
            if payload.get("revision") != claim.revision or payload.get("nodeId") != str(current_workflow_node(claim).get("id") or "") or payload.get("submissionRound") != claim.submission_round:
                return _error("审批节点已变化，请重新打开单据", status=409, code="APPROVAL_CONTEXT_CHANGED")
            if claim.status == "payment" and not reassign:
                return _error("付款确认节点不支持加签，请先完成前序审核", status=400, code="PAYMENT_ADD_APPROVER_FORBIDDEN")
            if claim.status not in {ExpenseClaim.STATUS_APPROVING, ExpenseClaim.STATUS_FINANCE, ExpenseClaim.STATUS_PAYMENT}:
                return _error("当前状态不允许加签", status=409, code="CLAIM_NOT_APPROVABLE")
            if not can_approve_claim(request, claim):
                return _error("当前账号没有该节点的审批权限", status=403, code="APPROVAL_NODE_PERMISSION_REQUIRED")
            workflow = json.loads(json.dumps(claim.workflow_snapshot if isinstance(claim.workflow_snapshot, list) else [], ensure_ascii=False))
            if reassign:
                node = workflow[claim.workflow_index]
                node.update(assigneeIds=[user_id], assigneeNames=[user_name], assignmentSource="explicit", roleBoundIds=[])
                claim.workflow_snapshot = workflow
                claim.node_hint = f"等待{user_name}处理"
                claim.revision += 1
                claim.save(update_fields=["workflow_snapshot", "node_hint", "revision", "updated_at"])
                ExpenseApprovalAction.objects.create(claim=claim, node=claim.current_node, node_id=str(node.get("id") or ""), submission_round=claim.submission_round,
                    action="add_approver", actor_id=request_user_id(request), actor_name=request_user_name(request), note=f"改派当前处理人：{user_name}")
                return JsonResponse({"ok": True, "item": serialize_claim(_claim_queryset().get(pk=claim_id), request=request), "approver": {"userId": user_id, "name": user_name}})
            remaining = workflow[int(claim.workflow_index or 0) + 1:]
            if any(user_id in [str(item) for item in node.get("assigneeIds", [])] for node in remaining if isinstance(node, dict)):
                return _error("该人员已在后续审批流程中", status=409, code="ADDITIONAL_APPROVER_EXISTS")
            workflow.insert(int(claim.workflow_index or 0) + 1, {
                "id": f"added-{uuid.uuid4().hex[:12]}",
                "name": f"{user_name}加签"[:64],
                "owner": user_name,
                "type": "approval",
                "mode": "或签",
                "description": f"由{request_user_name(request)}在{claim.current_node}加签",
                "required": False,
                "assigneeIds": [user_id],
                "assigneeNames": [user_name],
                "stage": claim.status,
                "assignmentSource": "explicit",
            })
            claim.workflow_snapshot = workflow
            claim.revision += 1
            claim.save(update_fields=["workflow_snapshot", "revision", "updated_at"])
            ExpenseApprovalAction.objects.create(
                claim=claim,
                node=claim.current_node,
                node_id=str(current_workflow_node(claim).get("id") or ""), submission_round=claim.submission_round,
                action=ExpenseApprovalAction.ACTION_ADD_APPROVER,
                actor_id=request_user_id(request),
                actor_name=request_user_name(request),
                note=f"新增审批人：{user_name}",
            )
    except ExpenseClaim.DoesNotExist:
        return _error("报销单不存在", status=404, code="CLAIM_NOT_FOUND")
    claim = _claim_queryset().get(pk=claim_id)
    return JsonResponse({"ok": True, "item": serialize_claim(claim, request=request), "approver": {"userId": user_id, "name": user_name}})


@require_GET
def attachment_download(request, attachment_id: int):
    try:
        attachment = ExpenseAttachment.objects.select_related("item__claim").get(pk=attachment_id)
    except ExpenseAttachment.DoesNotExist:
        return _error("附件不存在", status=404, code="ATTACHMENT_NOT_FOUND")
    claim = attachment.item.claim
    if not can_read_claim(request, claim):
        return _error("无权访问该附件", status=403, code="ATTACHMENT_FORBIDDEN")
    if not attachment_file_available(attachment):
        return _error("附件文件已丢失，请重新上传", status=404, code="ATTACHMENT_FILE_MISSING")
    extension = Path(attachment.original_name).suffix.lower()
    if request.GET.get("format") == "print-pdf" and extension == ".ofd":
        try:
            with attachment.file.open("rb") as original:
                data = original.read(MAX_FILE_SIZE + 1)
            if len(data) > MAX_FILE_SIZE:
                return _error("OFD 附件超过打印转换大小限制", status=422, code="OFD_PRINT_FAILED")
            pdf = render_ofd_print_pdf(data)
        except (OfdRenderError, OSError, RuntimeError) as exc:
            message = str(exc) if isinstance(exc, OfdRenderError) else "OFD 附件暂时无法转换为打印版本"
            return _error(message, status=422, code="OFD_PRINT_FAILED")
        response = FileResponse(pdf, content_type="application/pdf")
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response
    is_image = extension in {".jpg", ".jpeg", ".png"}
    disposition = "inline" if request.GET.get("inline") == "1" and is_image else "attachment"
    fallback_name = f"attachment-{attachment.pk}{extension}"
    encoded_name = quote(attachment.original_name, safe="")
    try:
        file_handle = attachment.file.open("rb")
    except (FileNotFoundError, OSError):
        return _error("附件文件已丢失，请重新上传", status=404, code="ATTACHMENT_FILE_MISSING")
    response = FileResponse(file_handle, content_type=attachment.content_type or "application/octet-stream")
    response["Content-Disposition"] = f"{disposition}; filename=\"{fallback_name}\"; filename*=UTF-8''{encoded_name}"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@require_GET
def claim_detail(request, claim_id):
    claim = _claim_queryset().filter(pk=claim_id).first()
    if claim is None or not can_read_claim(request, claim):
        return _error("单据不存在或无权查看", status=404, code="CLAIM_NOT_FOUND")
    return JsonResponse({"item": serialize_claim(claim, request=request)})


@require_GET
def payment_proof(request, claim_id):
    record = ExpensePaymentRecord.objects.select_related("claim").filter(claim_id=claim_id).first()
    if record is None or not can_read_claim(request, record.claim):
        return _error("付款凭证不存在或无权查看", status=404, code="PAYMENT_NOT_FOUND")
    try:
        response = FileResponse(record.proof.open("rb"), content_type=record.proof_type)
    except OSError:
        return _error("付款凭证文件丢失", status=404, code="PAYMENT_FILE_MISSING")
    response["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(record.proof_name, safe='')}"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def _can_supplement_invoice(request, claim: ExpenseClaim) -> bool:
    return claim.status in {"draft", "returned"} and (claim.applicant_id == request_user_id(request) or bool(getattr(request, "auth_can_use_system_admin", False)))


@csrf_exempt
@require_POST
def expense_item_invoice_supplement(request, item_id: int):
    invoice_no = str(request.POST.get("invoiceNo") or "").strip()
    if not invoice_no:
        return _error("发票号码不能为空", status=400, code="INVOICE_NUMBER_REQUIRED")
    if len(invoice_no) > 128:
        return _error("发票号码不能超过 128 个字符", status=400, code="INVOICE_NUMBER_TOO_LONG")
    try:
        uploads = validate_attachment_uploads(
            request.FILES,
            [{"field": "file", "itemIndex": 0, "kind": ExpenseAttachment.KIND_RECEIPT}] if request.FILES else [],
            1,
        )
    except ExpenseValidationError as exc:
        return _error(str(exc), status=400, code="INVALID_INVOICE_ATTACHMENT")
    try:
        with transaction.atomic():
            item_ref = ExpenseItem.objects.only("claim_id").get(pk=item_id)
            guard, _ = ExpenseConfiguration.objects.get_or_create(key="claim-write-lock", defaults={"data": {}})
            ExpenseConfiguration.objects.select_for_update().get(pk=guard.pk)
            claim = ExpenseClaim.objects.select_for_update().get(pk=item_ref.claim_id)
            item = ExpenseItem.objects.select_for_update().get(pk=item_id)
            if request.POST.get("revision") != str(claim.revision):
                return _error("单据已变化，请重新打开后补充", status=409, code="CLAIM_CONFLICT")
            if not _can_supplement_invoice(request, claim):
                return _error("无权补充该发票信息", status=403, code="INVOICE_SUPPLEMENT_FORBIDDEN")
            if ExpenseItem.objects.exclude(pk=item.pk).filter(invoice_no__iexact=invoice_no).exists():
                return _error("该发票号码已被使用", status=409, code="INVOICE_NUMBER_EXISTS")

            receipts = list(item.attachments.select_for_update().filter(kind=ExpenseAttachment.KIND_RECEIPT))
            missing_receipts = [attachment for attachment in receipts if not attachment_file_available(attachment)]
            available_receipts = [attachment for attachment in receipts if attachment_file_available(attachment)]
            if not available_receipts and not uploads:
                return _error("原始票据文件已丢失，请重新上传", status=400, code="INVOICE_ATTACHMENT_REQUIRED")

            try:
                calculation_category = (item.recognition_data or {}).get("calculationCategory", item.category)
                invoice_type = normalize_invoice_type(request.POST.get("invoiceType") or item.invoice_type, calculation_category)
                invoice_amount = decimal_value(request.POST.get("invoiceAmount") or item.invoice_amount or item.amount, "发票价税合计")
                tax_amount = optional_decimal_value(request.POST.get("taxAmount", item.tax_amount), "发票税额")
                raw_untaxed = request.POST.get("amountWithoutTax", item.amount_without_tax)
                amount_without_tax = optional_decimal_value(raw_untaxed, "未税金额")
                tax_meta = (item.recognition_data or {}).get("invoiceTaxMeta")
                if tax_meta is not None:
                    tax_meta = normalize_tax_meta(tax_meta)
                    for field, source in (("taxAmount", "taxSource"), ("amountWithoutTax", "netSource")):
                        if field in request.POST:
                            tax_meta[source] = "manual"
                    tax_amount, amount_without_tax, tax_meta = reconcile_invoice_tax(
                        invoice_type=invoice_type, category=calculation_category, gross=invoice_amount,
                        tax=tax_amount, net=amount_without_tax, meta=tax_meta,
                        requires_invoice=item.requires_invoice, description=item.description)
                elif amount_without_tax is None and tax_amount is not None:
                    amount_without_tax = max(0, invoice_amount - tax_amount)
            except ExpenseValidationError as exc:
                return _error(str(exc), status=400, code="INVALID_INVOICE_TAX")
            if not invoice_type:
                return _error("请选择票种", status=400, code="INVOICE_TYPE_REQUIRED")
            if tax_amount is not None and tax_amount > invoice_amount:
                return _error("发票税额不能大于价税合计", status=400, code="INVALID_INVOICE_TAX")
            if amount_without_tax is not None and amount_without_tax > invoice_amount:
                return _error("未税金额不能大于价税合计", status=400, code="INVALID_INVOICE_TAX")
            if invoice_amount > 0 and tax_amount is not None and amount_without_tax is not None and abs((amount_without_tax + tax_amount) - invoice_amount) > decimal_value("0.05", "金额误差"):
                return _error("未税金额与税额之和应等于发票价税合计", status=400, code="INVALID_INVOICE_TAX")
            buyer_name = str(request.POST.get("buyerName") or item.buyer_name or "").strip()[:255]
            deduction = invoice_deduction_result(
                category=calculation_category,
                company=claim.company,
                invoice_type=invoice_type,
                invoice_no=invoice_no,
                buyer_name=buyer_name,
                invoice_amount=invoice_amount,
                amount_without_tax=amount_without_tax,
                tax_amount=tax_amount,
                requires_invoice=item.requires_invoice,
                tax_meta=tax_meta,
                description=item.description,
            )
            if deduction["submission_error"]:
                return _error("增值税专票信息不完整或购买方与公司抬头不一致", status=400, code="INVALID_SPECIAL_INVOICE")

            item.invoice_no = invoice_no
            item.invoice_type = deduction["invoice_type"]
            item.invoice_amount = deduction["invoice_amount"]
            item.amount_without_tax = deduction["amount_without_tax"]
            item.tax_amount = deduction["tax_amount"]
            item.deductible_tax = deduction["deductible_tax"]
            item.buyer_name = buyer_name
            item.recognition_data = dict(item.recognition_data or {})
            item.recognition_data.pop("approvalAmounts", None)
            if tax_meta is not None:
                item.recognition_data = {**(item.recognition_data or {}), "invoiceTaxMeta": tax_meta}
            item.save(update_fields=["invoice_no", "invoice_type", "invoice_amount", "amount_without_tax", "tax_amount", "deductible_tax", "buyer_name", "recognition_data", "updated_at"])
            if missing_receipts:
                ExpenseAttachment.objects.filter(pk__in=[attachment.pk for attachment in missing_receipts]).delete()
            if uploads:
                upload_values = uploads[0]
                upload = upload_values["upload"]
                ExpenseAttachment.objects.create(
                    item=item,
                    kind=ExpenseAttachment.KIND_RECEIPT,
                    file=upload,
                    original_name=Path(upload.name).name[:255],
                    content_type=upload_values["content_type"],
                    size=upload.size,
                    uploaded_by=request_user_id(request),
                )
            claim.invoice_count = ExpenseAttachment.objects.filter(
                item__claim=claim,
                kind=ExpenseAttachment.KIND_RECEIPT,
            ).count()
            claim.deductible_tax = ExpenseItem.objects.filter(claim=claim).aggregate(total=Sum("deductible_tax"))["total"] or 0
            claim.revision += 1
            claim.save(update_fields=["invoice_count", "deductible_tax", "revision", "updated_at"])
    except ExpenseItem.DoesNotExist:
        return _error("费用明细不存在", status=404, code="EXPENSE_ITEM_NOT_FOUND")
    refreshed = _claim_queryset().get(pk=claim.pk)
    return JsonResponse({"ok": True, "item": serialize_claim(refreshed)})


ROLE_DEFINITIONS = [
    {"code": "admin", "name": "管理员", "note": "维护报销配置并查看全部单据"},
    {"code": "applicant", "name": "申报人", "note": "新建、编辑和提交本人的报销单，默认向全体员工开启"},
    {"code": "approver", "name": "审批人", "note": "处理业务真实性与费用归属审核"},
    {"code": "finance", "name": "财务", "note": "处理票据、税额审核和付款确认"},
    {"code": "cc", "name": "抄送人", "note": "只读查看抄送到本人的报销单"},
]


def _role_rule_item(item: ExpenseRoleRule) -> dict:
    return {
        "id": item.pk,
        "roleCode": item.role,
        "scopeType": item.scope_type,
        "targetId": item.target_id,
        "targetName": item.target_name,
        "sortOrder": item.sort_order,
    }


def _employee_department(employee: dict) -> str:
    departments = employee.get("departments") if isinstance(employee.get("departments"), list) else []
    first = next((item for item in departments if isinstance(item, dict)), {})
    return str(first.get("name") or employee.get("departmentName") or "").strip()[:128]


def _normalize_role_rules(items: list, departments: list[dict], employees: list[dict]) -> list[dict]:
    valid_roles = dict(ExpenseRoleAssignment.ROLE_CHOICES)
    valid_scopes = dict(ExpenseRoleRule.SCOPE_CHOICES)
    department_by_id = {str(item.get("deptId") or item.get("id") or "").strip(): item for item in departments}
    employee_by_id = {str(item.get("userId") or item.get("id") or "").strip(): item for item in employees}
    normalized = []
    seen = set()
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError(f"第 {index + 1} 条授权规则格式错误")
        role = str(item.get("roleCode") or "").strip()
        scope_type = str(item.get("scopeType") or "").strip()
        target_id = str(item.get("targetId") or "").strip()
        if role not in valid_roles or scope_type not in valid_scopes or not target_id:
            raise ValueError(f"第 {index + 1} 条授权规则缺少有效角色、范围或目标")
        key = (role, scope_type, target_id)
        if key in seen:
            raise ValueError(f"第 {index + 1} 条授权规则重复")
        seen.add(key)
        if scope_type == ExpenseRoleRule.SCOPE_ALL_EMPLOYEES:
            if role != ExpenseRoleAssignment.ROLE_APPLICANT or target_id != "*":
                raise ValueError("全体员工授权仅适用于申报人")
            target = {"name": "全体员工"}
        else:
            target = department_by_id.get(target_id) if scope_type in {ExpenseRoleRule.SCOPE_DEPARTMENT, ExpenseRoleRule.SCOPE_DEPARTMENT_WITH_SUB} else employee_by_id.get(target_id)
        if target is None:
            label = "部门" if scope_type in {ExpenseRoleRule.SCOPE_DEPARTMENT, ExpenseRoleRule.SCOPE_DEPARTMENT_WITH_SUB} else "人员"
            raise ValueError(f"授权{label}不存在或不可用：{target_id}")
        normalized.append({
            "role": role,
            "scope_type": scope_type,
            "target_id": target_id,
            "target_name": str(target.get("name") or target.get("rawName") or target_id).strip()[:255],
            "sort_order": max(0, int(item.get("sortOrder") or index)),
        })
    return normalized


def _employee_department_membership(employee: dict, department_parent: dict[str, str]) -> tuple[set[str], set[str]]:
    direct = set()
    ancestors = set()
    for department in employee.get("departments") or []:
        if not isinstance(department, dict):
            continue
        department_id = str(department.get("deptId") or department.get("id") or "").strip()
        if department_id:
            direct.add(department_id)
        for path_item in department.get("departmentPath") or []:
            if isinstance(path_item, dict):
                path_id = str(path_item.get("deptId") or path_item.get("id") or "").strip()
                if path_id:
                    ancestors.add(path_id)
        current = department_id
        while current and current not in ancestors:
            ancestors.add(current)
            current = department_parent.get(current, "")
    return direct, ancestors | direct


def _materialize_role_assignments(rules: list[dict], departments: list[dict], employees: list[dict], actor_id: str) -> list[ExpenseRoleAssignment]:
    department_parent = {
        str(item.get("deptId") or item.get("id") or "").strip(): str(item.get("parentDeptId") or item.get("parentId") or "").strip()
        for item in departments
    }
    result = []
    for employee in employees:
        user_id = str(employee.get("userId") or employee.get("id") or "").strip()
        if not user_id:
            continue
        direct_departments, ancestor_departments = _employee_department_membership(employee, department_parent)
        for role, _label in ExpenseRoleAssignment.ROLE_CHOICES:
            role_rules = [rule for rule in rules if rule["role"] == role]
            excluded = any(rule["scope_type"] == ExpenseRoleRule.SCOPE_EXCLUDED_EMPLOYEE and rule["target_id"] == user_id for rule in role_rules)
            matched = any(
                (role == ExpenseRoleAssignment.ROLE_APPLICANT and rule["scope_type"] == ExpenseRoleRule.SCOPE_ALL_EMPLOYEES and rule["target_id"] == "*")
                or (rule["scope_type"] == ExpenseRoleRule.SCOPE_EMPLOYEE and rule["target_id"] == user_id)
                or (rule["scope_type"] == ExpenseRoleRule.SCOPE_DEPARTMENT and rule["target_id"] in direct_departments)
                or (rule["scope_type"] == ExpenseRoleRule.SCOPE_DEPARTMENT_WITH_SUB and rule["target_id"] in ancestor_departments)
                for rule in role_rules
            )
            if matched and not excluded:
                result.append(ExpenseRoleAssignment(
                    user_id=user_id,
                    user_name=str(employee.get("name") or employee.get("rawName") or user_id).strip()[:128],
                    department=_employee_department(employee),
                    role=role,
                    created_by=actor_id,
                ))
    return result


@require_GET
def organization_directory(request):
    from .department_settings import directory_with_department_status
    try:
        departments, employees, revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        return _error(str(exc), status=exc.status_code, code="AUTH_ORG_UNAVAILABLE")
    return JsonResponse({
        "departments": build_department_tree(directory_with_department_status(departments)),
        "employees": employees,
        "directorySource": "auth",
        "departmentStatusVersion": 1,
        "orgRevision": revision,
    })


@csrf_exempt
@require_http_methods(["GET", "PUT"])
def role_collection(request):
    if not _approval_admin(request):
        return _error("只有报销管理员可以维护报销角色", status=403, code="SYSTEM_ADMIN_REQUIRED")
    if request.method == "GET":
        state = ExpenseConfiguration.objects.filter(key="role-assignments").first()
        return JsonResponse({
            "roles": ROLE_DEFINITIONS,
            "applicantPermissionVersion": 1,
            "items": [_role_rule_item(item) for item in ExpenseRoleRule.objects.all()],
            "revision": state.revision if state else 0,
            "configured": bool(state and isinstance(state.data, dict) and state.data.get("configured")),
        })
    payload = _json_body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    if payload.get("applicantPermissionVersion") != 1:
        return _error("申报人权限已升级，请刷新页面后重新配置", status=409, code="ROLE_CLIENT_UPDATE_REQUIRED")
    items = payload.get("items")
    if not isinstance(items, list) or len(items) > 500:
        return _error("授权规则必须是数组且不能超过 500 条", status=400, code="INVALID_ROLE_ASSIGNMENT")
    try:
        expected_revision = int(payload.get("revision"))
        expected_org_revision = int(payload.get("orgRevision"))
    except (TypeError, ValueError):
        return _error("配置版本格式错误", status=400, code="INVALID_ROLE_ASSIGNMENT")
    try:
        departments, employees, org_revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        return _error(str(exc), status=exc.status_code, code="AUTH_ORG_UNAVAILABLE")
    if expected_org_revision != org_revision:
        return _error("组织架构已更新，请刷新后重试", status=409, code="ORG_REVISION_CONFLICT")
    try:
        normalized = _normalize_role_rules(items, departments, employees)
    except (TypeError, ValueError) as exc:
        return _error(str(exc), status=400, code="INVALID_ROLE_ASSIGNMENT")
    materialized = _materialize_role_assignments(normalized, departments, employees, request_user_id(request))
    with transaction.atomic():
        revision_state = ExpenseConfiguration.objects.select_for_update().filter(key="role-assignments").first()
        current_revision = revision_state.revision if revision_state else 0
        if current_revision != expected_revision:
            return _error("角色配置已被其他管理员修改，请刷新后重试", status=409, code="ROLE_REVISION_CONFLICT")
        ExpenseRoleRule.objects.all().delete()
        ExpenseRoleRule.objects.bulk_create([
            ExpenseRoleRule(**item, created_by=request_user_id(request)) for item in normalized
        ])
        ExpenseRoleAssignment.objects.all().delete()
        ExpenseRoleAssignment.objects.bulk_create(materialized)
        if revision_state is None:
            revision_state = ExpenseConfiguration(key="role-assignments", revision=1, data={"configured": True})
        else:
            revision_state.revision += 1
            revision_state.data = {"configured": True}
        revision_state.updated_by = request_user_id(request)
        revision_state.save()
    return JsonResponse({
        "ok": True,
        "roles": ROLE_DEFINITIONS,
        "applicantPermissionVersion": 1,
        "items": [_role_rule_item(item) for item in ExpenseRoleRule.objects.all()],
        "revision": revision_state.revision,
        "configured": True,
        "orgRevision": org_revision,
    })


@csrf_exempt
@require_http_methods(["GET", "PUT"])
def configuration_item(request, key: str):
    from .information_catalogs import accounting_directory, catalog_state, config_key, flatten_catalog, subject_leaf_categories
    if key not in DEFAULT_CONFIGURATIONS:
        return _error("配置类型不存在", status=404, code="CONFIGURATION_NOT_FOUND")
    if request.method == "GET":
        if key == 'expense-categories':
            state, data, revision = catalog_state(key)
            if state:
                return JsonResponse({'key': key, 'data': [*flatten_catalog(data), *subject_leaf_categories()], 'revision': revision,
                    'expenseCategoryCatalogVersion': CATALOG_VERSION, **accounting_directory()})
        item = ExpenseConfiguration.objects.filter(key=key).first()
        data = item.data if item else default_configuration(key)
        return JsonResponse({"key": key, "data": [*effective_categories(data), *subject_leaf_categories()] if key == "expense-categories" else data,
            "revision": item.revision if item else 0, **({"expenseCategoryCatalogVersion": CATALOG_VERSION, **accounting_directory()} if key == "expense-categories" else {})})
    if not _approval_admin(request):
        return _error("只有报销管理员可以维护报销配置", status=403, code="SYSTEM_ADMIN_REQUIRED")
    payload = _json_body(request)
    if payload is None:
        return _error("配置数据格式错误", status=400, code="INVALID_CONFIGURATION")
    try:
        normalized_data = _normalize_configuration(key, payload.get("data"))
        if key == "expense-categories":
            normalized_data = effective_categories(normalized_data)
    except ValueError as exc:
        return _error(str(exc), status=400, code="INVALID_CONFIGURATION")
    if key == "workflow":
        try:
            _, employees, _ = organization(request)
            for node in normalized_data:
                for target in [*node.get("assigneeIds", []), *node.get("companyAssignees", {}).values()]:
                    if target not in employees or not has_module_access(request, target):
                        return _error("流程指定人员不在有效目录中或没有报销访问权限，请先在报销权限设置中授权", status=400, code="APPROVER_ACCESS_REQUIRED")
        except AuthOrgClientError as exc:
            return _error(str(exc), status=exc.status_code, code="AUTH_ORG_UNAVAILABLE")
    encoded = json.dumps(normalized_data, ensure_ascii=False)
    if len(encoded.encode("utf-8")) > 1024 * 1024:
        return _error("配置数据不能超过 1MB", status=400, code="CONFIGURATION_TOO_LARGE")
    try:
        expected_revision = int(payload.get("revision", 0))
    except (TypeError, ValueError):
        return _error("配置版本格式错误", status=400, code="INVALID_CONFIGURATION_REVISION")
    with transaction.atomic():
        if key == 'expense-categories':
            guard, _ = ExpenseConfiguration.objects.get_or_create(key='claim-write-lock', defaults={'data': {}})
            ExpenseConfiguration.objects.select_for_update().get(pk=guard.pk)
            if ExpenseConfiguration.objects.filter(key=config_key(key)).exists():
                return _error('费用分类已启用两级管理，请在桌面版信息管理中维护', status=409, code='CATALOG_MANAGED')
        item = ExpenseConfiguration.objects.select_for_update().filter(key=key).first()
        current_revision = item.revision if item else 0
        if expected_revision != current_revision:
            return _error("配置已被其他人修改，请刷新后重试", status=409, code="CONFIGURATION_REVISION_CONFLICT")
        if item is None:
            item = ExpenseConfiguration(key=key, revision=1)
        else:
            item.revision += 1
        item.data = normalized_data
        item.updated_by = request_user_id(request)
        item.save()
    return JsonResponse({"ok": True, "key": key, "data": item.data, "revision": item.revision,
        **({"expenseCategoryCatalogVersion": CATALOG_VERSION} if key == "expense-categories" else {})})
