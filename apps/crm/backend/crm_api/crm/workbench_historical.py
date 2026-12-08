"""Record a contract that was already signed outside the current CRM workflow."""

from copy import deepcopy
from datetime import date
from decimal import Decimal
from hashlib import blake2b
import unicodedata
from uuid import NAMESPACE_URL, UUID, uuid5

from django.core import signing
from django.db import connection, transaction
from django.db.models import Prefetch
from django.db.models.functions import Trim
from django.http import FileResponse, JsonResponse
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods

from ..models import CrmContract, CrmCustomer, CrmHistoryLog, CrmOpportunity, CrmOpportunityBoardDraft, CrmOpportunityDuplicateReview
from . import historical_contract_output, opportunity_board as board, views
from .permissions import CRM_PERMISSION_ADMIN, CRM_PERMISSION_USER
from .sales_territories import territory_paths, territory_query


STAGE = board.HISTORICAL_STAGE
RECEIPT = "historicalUploadReceipt"
RECEIPT_SALT = "crm.historical-contract.upload"
FILE_KEYS = ("id", "name", "path", "size", "uploadedAt", "uploadedBy")
TEXT_FIELDS = {
    "name": ("商机名称", 255),
    "customerId": ("终端用户", 64),
    "dealerCustomerId": ("经销商", 64),
    "contractType": ("合同种类", 32),
    "contractSigningDate": ("原签订日期", 10),
    "orderType": ("业务属性", 64),
    "signingCompany": ("我方签订单位", 128),
}


def can_record(request, context=None):
    context = context if context is not None else views._crm_request_context(request)
    actor_id = board._actor_id(request)
    return bool(
        actor_id
        and context["can_access_crm"]
        and context["permission"] in {CRM_PERMISSION_USER, CRM_PERMISSION_ADMIN}
        and views._crm_employee_has_enabled_department_user_id(actor_id, context["enabled_department_ids"])
        and views._record_owner_is_accessible(request, "", actor_id)
    )


def _access(request):
    denied = board._access(request)
    if denied is not None:
        return denied
    return None if can_record(request) else views._crm_record_forbidden()


def _request_id(value):
    try:
        return UUID(value)
    except (TypeError, ValueError, AttributeError):
        raise board.BoardError("合同补录编号不正确") from None


def _draft_id(actor_id, request_id):
    return f"historical-contract-{uuid5(NAMESPACE_URL, f'crm:{actor_id}:{request_id.hex}').hex}"


def _identity(request, request_id):
    return board._actor_id(request), _request_id(request_id)


def upload_scope(request, request_id):
    board._require(_access(request))
    actor_id, request_id = _identity(request, request_id)
    draft_id = _draft_id(actor_id, request_id)
    draft = _drafts(request).filter(pk=draft_id).first()
    if draft and draft.promoted_at:
        raise board.BoardError("该合同已经补录", 409)
    if draft and board._draft_expired(draft):
        raise board.BoardError("合同草稿已过期", 404)
    return draft_id


def _receipt_data(scope, row):
    return [scope, [row.get(key) for key in FILE_KEYS]]


def issue_upload_receipt(scope, row):
    return signing.dumps(_receipt_data(scope, row), salt=RECEIPT_SALT)


def _existing_file(row):
    disk_path = views._contract_attachment_disk_path(row["path"])
    try:
        if disk_path is not None and disk_path.is_file() and disk_path.stat().st_size == row["size"]:
            return disk_path
    except OSError:
        pass
    raise board.BoardError(f"合同文件「{row['name']}」已失效，请重新上传")


def _verify_files(value, scope):
    if not isinstance(value, list) or len(value) > views.CRM_CONTRACT_ATTACHMENT_MAX_FILES_PER_OPPORTUNITY:
        raise board.BoardError("合同附件数量或格式不正确")
    result = []
    for row in value:
        if not isinstance(row, dict) or not isinstance(row.get(RECEIPT), str) or len(row[RECEIPT]) > 4096:
            raise board.BoardError("请选择本次补录上传的合同文件")
        try:
            signed = signing.loads(row[RECEIPT], salt=RECEIPT_SALT)
        except signing.BadSignature:
            raise board.BoardError("请选择本次补录上传的合同文件") from None
        if signed != _receipt_data(scope, row):
            raise board.BoardError("请选择本次补录上传的合同文件")
        metadata = {key: row[key] for key in FILE_KEYS}
        _existing_file(metadata)
        result.append({**metadata, RECEIPT: row[RECEIPT]})
    return result


def _attachment_lists(fields):
    details = fields.get("contractDetails") or {}
    yield fields.get("contractAttachment") or []
    yield details.get("attachments") or []
    for line in details.get("productLines", []):
        yield (line.get("custom") or {}).get("files") or []


def referenced_attachment_paths():
    drafts = CrmOpportunityBoardDraft.objects.filter(
        stage=STAGE, deleted_at__isnull=True, promoted_at__isnull=True,
    ).order_by().prefetch_related(Prefetch(
        "duplicate_reviews", queryset=CrmOpportunityDuplicateReview.objects.filter(superseded_at__isnull=True),
        to_attr="active_reviews",
    ))
    for draft in drafts.iterator(chunk_size=100):
        if not board._draft_expired(draft):
            for rows in _attachment_lists(draft.fields):
                yield from (row["path"] for row in rows)


def _file_metadata(rows):
    return [{key: row[key] for key in FILE_KEYS} for row in rows]


def _contract_details(raw, scope):
    raw = deepcopy(views._normalize_contract_detail_object(raw, "合同明细", strict=True))
    originals = _verify_files(raw.get("attachments") or [], scope)
    if "attachments" in raw:
        raw["attachments"] = _file_metadata(originals)
    finance = views._normalize_contract_detail_object(raw.pop("finance", None), "合同财务记录", strict=True)
    if any(finance.values()):
        raise board.BoardError("收款、开票记录请在合同补录后单独维护")
    custom_files = {}
    product_lines = raw.get("productLines")
    for index, line in enumerate(product_lines if isinstance(product_lines, list) else []):
        custom = line.get("custom") if isinstance(line, dict) else None
        if isinstance(custom, dict) and custom.get("files"):
            files = _verify_files(custom["files"], scope)
            custom_files[index] = files
            custom["files"] = _file_metadata(files)
    details = views._normalize_opportunity_contract_details(raw, strict=True)
    if "attachments" in details:
        details["attachments"] = originals
    for index, files in custom_files.items():
        details["productLines"][index]["custom"]["files"] = files
    return details


def _normalize_date(value, label):
    if not value:
        return ""
    try:
        day = date.fromisoformat(value)
        if day.isoformat() == value:
            return value
    except ValueError:
        pass
    raise board.BoardError(f"{label}格式不正确")


def _contract_amount(details, *, required):
    amount = Decimal("0")
    for index, line in enumerate(details["productLines"], start=1):
        unit_price = Decimal(str(line["salePrice"] or 0))
        line_amount = unit_price * Decimal(str(line["quantity"] or 0))
        if required and (not line["productName"] or line_amount <= 0):
            raise board.BoardError(f"第{index}个产品须填写名称、正数单价及数量")
        amount += line_amount
    if amount > views.OPPORTUNITY_CONTRACT_DETAIL_MAX_AMOUNT:
        raise board.BoardError("合同合计超出金额上限")
    if required and amount <= 0:
        raise board.BoardError("合同产品合计须大于零")
    return amount


def _project_fields(request, draft, request_id, data, *, required=False):
    if not isinstance(data, dict):
        raise board.BoardError("合同字段格式不正确")
    previous = draft.fields
    fields = {
        key: views._normalize_contract_detail_text(data.get(key, previous.get(key)), label, limit, strict=True)
        for key, (label, limit) in TEXT_FIELDS.items()
    }
    if "sellerName" in data and not fields["signingCompany"]:
        fields["signingCompany"] = views._normalize_contract_detail_text(data["sellerName"], "我方签订单位", 128, strict=True)
    details = _contract_details(data.get("contractDetails", previous.get("contractDetails")), draft.pk)
    contract_no = views._normalize_contract_number_text(data.get("contractNo", details["contractNo"]), strict=True).strip()
    if any(unicodedata.category(char) == "Cc" for char in contract_no):
        raise board.BoardError("原合同编号包含无效字符")
    details["contractNo"] = contract_no
    signed_on = _normalize_date(fields["contractSigningDate"], "原签订日期")
    if signed_on > timezone.localdate().isoformat():
        raise board.BoardError("原签订日期不能晚于今天")
    delivery_date = _normalize_date(details["delivery"]["date"], "交付日期")
    order_type = fields["orderType"]
    if order_type and order_type not in views.OPPORTUNITY_ORDER_TYPE_CHOICES:
        raise board.BoardError("请选择有效的业务属性")
    raw_contract_type = fields["contractType"]
    contract_type = views.OPPORTUNITY_CONTRACT_TYPE_ALIASES.get(raw_contract_type, raw_contract_type)
    if contract_type and contract_type not in views.OPPORTUNITY_CONTRACT_TYPE_CHOICES:
        raise board.BoardError("请选择有效的合同种类")
    buyer_id = details["buyerSourceId"]
    originals = _verify_files(data.get("contractAttachment", previous.get("contractAttachment", [])) or [], draft.pk)
    fields.update({
        "requestId": str(request_id), "contractNo": contract_no, "contractDetails": details,
        "contractType": contract_type, "contractSigningDate": signed_on, "contractAttachment": originals,
        "signingCustomerId": buyer_id, "ownerUserId": draft.created_by,
        "projectTime": signed_on[:7], "deliveryDate": delivery_date,
        "auxiliaryExpenses": views._normalize_opportunity_auxiliary_expenses(
            data.get("auxiliaryExpenses", previous.get("auxiliaryExpenses")), strict=True,
        ),
    })
    files = {row["path"]: row["size"] for group in _attachment_lists(fields) for row in group}
    if len(files) > views.CRM_CONTRACT_ATTACHMENT_MAX_FILES_PER_OPPORTUNITY or sum(files.values()) > views.CRM_CONTRACT_ATTACHMENT_MAX_TOTAL_SIZE:
        raise board.BoardError("合同文件超过数量或容量上限")
    if required:
        missing = [
            label for value, label in (
                (fields["name"], "商机名称"), (fields["customerId"], "终端用户"),
                (buyer_id, "合同对象"), (fields["dealerCustomerId"], "经销商"),
                (order_type, "业务属性"), (contract_type, "合同种类"),
                (fields["signingCompany"], "我方签订单位"), (contract_no, "原合同编号"),
                (signed_on, "原签订日期"), (delivery_date, "交付日期"),
                (originals or details.get("attachments"), "已签合同原件附件"),
            ) if not value
        ]
        if missing:
            raise board.BoardError(f"{'、'.join(missing)}不能为空")

    # Reuse CRM's permission-scoped customer selectors and owner resolution.
    item = views._apply_opportunity(CrmOpportunity(), {
        key: fields[key] for key in ("customerId", "signingCustomerId", "dealerCustomerId", "ownerUserId")
    }, request)
    if fields["customerId"] and not item.customer_id:
        raise board.BoardError("请选择有权限的终端用户")
    if item.customer_id:
        paths = territory_paths({draft.created_by})
        if paths and not CrmCustomer.objects.filter(
            territory_query(paths=paths), pk=item.customer_id,
        ).exists():
            raise board.BoardError("终端用户不在合同负责人负责的区域内", 403)
    if item.signing_customer_id:
        details["buyerName"] = item.signing_customer_name
        details["buyerBusinessInfo"]["name"] = item.signing_customer_name
    fields.update({
        "customerName": item.customer_name, "signingCustomerName": item.signing_customer_name,
        "dealerCustomerName": item.dealer_customer_name, "owner": item.owner,
    })
    fields["ourAmount"] = fields["totalAmount"] = float(_contract_amount(details, required=required))
    return fields


def _contract_payload(fields):
    payload = deepcopy(fields)
    details = payload["contractDetails"]
    originals = payload["contractAttachment"] + details.get("attachments", [])
    details["attachments"] = _file_metadata(list({row["path"]: row for row in originals}.values()))
    for line in details["productLines"]:
        if "custom" in line:
            line["custom"]["files"] = _file_metadata(line["custom"]["files"])
    payload["contractAttachment"] = details["attachments"]
    amount = _contract_amount(details, required=True)
    return {
        **payload, "ourAmount": amount, "totalAmount": amount, "probability": 100,
        "stage": STAGE, "status": views.OPPORTUNITY_STATUS_ACTIVE, "source": "历史合同补录",
    }


def _lock_key(value, namespace):
    if connection.vendor == "postgresql":
        key = int.from_bytes(blake2b(value.encode(), digest_size=8, person=namespace).digest(), "big", signed=True)
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [key])


def _result(request, item, contract, *, status=200):
    return JsonResponse({
        "item": views.serialize_crm_contract(contract, request),
        "opportunity": views.serialize_opportunity(item, request),
    }, status=status)


def _complete(request, draft, fields):
    contract_no = fields["contractNo"]
    _lock_key(contract_no.casefold(), b"crm-record-no")
    if any(model.objects.filter(deleted_at__isnull=True).alias(
        trimmed_number=Trim("contract_no"),
    ).filter(trimmed_number__iexact=contract_no).exists() for model in (CrmContract, CrmOpportunity)):
        raise board.BoardError("该原合同编号已在 CRM 登记", 409)
    payload = _contract_payload(fields)
    item = views._apply_opportunity(CrmOpportunity(opportunity_id=views._id("opp")), payload, request)
    item.save(force_insert=True)
    views._replace_opportunity_children(item, {"integrators": [{"name": item.dealer_customer_name}]})
    contract = CrmContract(contract_id=views._id("contract"))
    views._apply_crm_contract(contract, {**payload, "status": "已签订"}, item, request, is_new=True)
    contract.save(force_insert=True)
    draft.promoted_to = item
    draft.promoted_at = timezone.now()
    draft.fields = {
        **fields, "promotedContractId": contract.pk,
        "contractAttachment": [], "contractDetails": payload["contractDetails"],
    }
    draft.save()

    views._sync_customer_derived_metrics({item.customer_id})
    summary = f"补录已签合同「{contract.contract_no}」，原签订日期 {contract.signing_date}"
    views._record_crm_history(request, CrmHistoryLog.MODULE_OPPORTUNITY, item.pk, item.name, "historical_contract", summary)
    views._record_crm_history(request, "contract", contract.pk, contract.project_name, "historical_contract", summary)
    transaction.on_commit(views._bump_customer_list_cache_version)
    transaction.on_commit(views._bump_opportunity_list_cache_version)
    return _result(request, item, contract, status=201)


def _drafts(request):
    return CrmOpportunityBoardDraft.objects.filter(
        stage=STAGE, created_by=board._actor_id(request), deleted_at__isnull=True,
    )


def _active_drafts(request):
    return _drafts(request).filter(promoted_at__isnull=True)


def _save(request, data):
    actor_id, request_id = _identity(request, data.get("requestId"))
    draft_id = _draft_id(actor_id, request_id)
    _lock_key(draft_id, b"crm-record-req")
    draft = _drafts(request).select_for_update().filter(pk=draft_id).first()
    completing = request.method == "POST"
    if draft is not None and draft.promoted_at:
        if not completing:
            raise board.BoardError("该合同已经补录", 409)
        item = views._filter_opportunity_queryset_for_crm(request, CrmOpportunity.objects.filter(
            pk=draft.promoted_to_id, deleted_at__isnull=True,
        )).first()
        contract = CrmContract.objects.filter(
            pk=draft.fields["promotedContractId"], opportunity_id=draft.promoted_to_id, deleted_at__isnull=True,
        ).first()
        if item is None or contract is None:
            raise board.BoardError("该补录已经处理，原合同记录已不存在", 409)
        return _result(request, item, contract)
    if draft is None:
        if data.get("revision"):
            raise board.BoardError("合同草稿不存在或已过期", 404)
        draft = CrmOpportunityBoardDraft(id=draft_id, stage=STAGE, created_by=actor_id)
    else:
        if board._draft_expired(draft):
            raise board.BoardError("合同草稿已过期", 404)
        board._revision(draft, data.get("revision"))
    fields = _project_fields(request, draft, request_id, data, required=completing)
    board._lock_customer(fields)
    checked = board._match_duplicates(request, STAGE, fields, draft=draft)
    changed = draft._state.adding or fields != draft.fields
    if changed:
        if not draft._state.adding:
            draft.revision += 1
        draft.fields = fields
        draft.customer_id = fields["customerId"] or None
        draft.project_year = checked["period"]
        draft.save()
    previous_deadline = draft.duplicate_deadline_at
    board._track_review(draft, checked)
    if draft.duplicate_deadline_at != previous_deadline:
        draft.save(update_fields=["duplicate_deadline_at"])
    if not completing:
        return JsonResponse({"draft": board._draft_view(request, draft, checked)})
    review = board._review_state(draft, checked)
    if (checked["level"] == "self" and not constant_time_compare(str(data.get("duplicateConfirmation") or ""), checked["signature"])) or (
        checked["level"] == "cross" and not (review and review["canSave"])
    ):
        message = "同一年度已有相同终端用户，请确认后补录" if checked["level"] == "self" else "同一年度已有其他业务员的商机，请提交领导确认"
        return JsonResponse({
            **checked, "draft": board._draft_view(request, draft, checked), "duplicateReview": review,
            "error": message,
        }, status=409)
    return _complete(request, draft, fields)


@csrf_exempt
@require_http_methods(["GET", "PUT", "POST"])
def historical_contracts(request):
    denied = _access(request)
    if denied is not None:
        return denied
    try:
        if request.method == "GET":
            rows = _active_drafts(request)
            value = request.GET.get("requestId")
            if value:
                actor_id, request_id = _identity(request, value)
                draft = rows.filter(pk=_draft_id(actor_id, request_id)).first()
                return JsonResponse({"draft": board._draft_view(request, draft) if draft and not board._draft_expired(draft) else None})
            return JsonResponse({"drafts": [
                board._draft_view(request, draft) for draft in rows.order_by("-updated_at", "pk")
                if not board._draft_expired(draft)
            ]})
        with transaction.atomic():
            return _save(request, views._body(request))
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=getattr(error, "status", 400))


@require_GET
def historical_contract_attachment(request, request_id, attachment_id):
    denied = _access(request)
    if denied is not None:
        return denied
    try:
        actor_id, request_id = _identity(request, request_id)
        draft = _active_drafts(request).filter(pk=_draft_id(actor_id, request_id)).first()
        if draft and not board._draft_expired(draft):
            for rows in _attachment_lists(draft.fields):
                for row in rows:
                    if row["id"] == attachment_id:
                        disk_path = _existing_file(row)
                        return FileResponse(disk_path.open("rb"), as_attachment=True, filename=row["name"])
    except (ValueError, OSError):
        pass
    return JsonResponse({"error": "合同文件不存在"}, status=404)


@csrf_exempt
@require_http_methods(["POST"])
def historical_contract_output_file(request):
    denied = _access(request)
    if denied is not None:
        return denied
    data = views._body(request)
    try:
        actor_id, request_id = _identity(request, data.get("requestId"))
        file_format, sections = historical_contract_output.output_options(data)
        draft_id = _draft_id(actor_id, request_id)
        draft = _active_drafts(request).filter(pk=draft_id).first()
        if draft is not None and board._draft_expired(draft):
            raise board.BoardError("合同草稿已过期", 404)
        if draft is None:
            if data.get("revision"):
                raise board.BoardError("合同草稿不存在或已过期", 404)
            draft = CrmOpportunityBoardDraft(id=draft_id, stage=STAGE, created_by=actor_id)
        details = deepcopy(views._normalize_contract_detail_object(
            data.get("contractDetails", draft.fields.get("contractDetails")), "合同明细", strict=True,
        ))
        details.pop("attachments", None)
        details.pop("finance", None)
        products = details.get("productLines")
        for line in products if isinstance(products, list) else []:
            custom = line.get("custom") if isinstance(line, dict) else None
            if isinstance(custom, dict):
                custom.pop("files", None)
        fields = _project_fields(request, draft, request_id, {
            **data, "contractDetails": details, "contractAttachment": [],
        })
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=getattr(error, "status", 400))
    return historical_contract_output.output_response(fields, file_format, sections)
