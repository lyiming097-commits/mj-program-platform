"""The CRM workbench queue and ordinary contract workflow."""

from uuid import uuid4

from django.db import connection, transaction
from django.db.models import CharField, Exists, F, OuterRef, Q, Value
from django.db.models.functions import Coalesce, Concat, NullIf
from django.http import FileResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from ..models import (
    CrmContract, CrmHistoryLog, CrmInvoiceApplication, CrmOpportunity, CrmOpportunityBoardDraft,
    CrmOpportunityDuplicateReview, CrmPaymentRecord,
    CrmShipmentRecord, CrmWorkbenchContractWorkflow,
)
from . import historical_contract_output, opportunity_board as board, views, workbench_direct_contracts as direct_contracts


WIN_STAGES = ("中标待签", "中标确认")
PENDING_STAGE = "待审合同"
PENDING_STATUS = "待审核"
SUBMIT_ACTION = "contract_submit"
SIGNED_STATUS = "已签订"
VOID_STATUS = "已作废"
STATE_LABELS = {
    "draft": "合同草稿", "pending": "待合同审核", "approved": "待签订",
    "signed": "已签订", "voidPending": "待作废审核", "void": "已作废",
}
ACTION_LABELS = {
    "submit": "提交合同审核", "approve": "合同审核通过", "reject": "退回合同",
    "sign": "签订合同", "voidRequest": "申请作废合同", "voidApprove": "批准作废合同",
    "voidReject": "退回作废申请", "preorder": "申请预下单", "preorderApprove": "批准预下单",
    "preorderReject": "退回预下单申请",
}
STATE_TRANSITIONS = {
    "submit": ({"draft"}, "pending"), "approve": ({"pending"}, "approved"),
    "reject": ({"pending", "approved"}, "draft"), "sign": ({"approved"}, "signed"),
    "voidRequest": ({"signed"}, "voidPending"), "voidApprove": ({"voidPending"}, "void"),
    "voidReject": ({"voidPending"}, "signed"),
}
PREORDER_TRANSITIONS = {
    "preorder": ({"none", "rejected"}, "pending"),
    "preorderApprove": ({"pending"}, "approved"), "preorderReject": ({"pending"}, "rejected"),
}
REVIEW_OF = {
    "approve": "submit", "reject": "submit", "sign": "submit",
    "voidApprove": "voidRequest", "voidReject": "voidRequest",
    "preorderApprove": "preorder", "preorderReject": "preorder",
}
REASON_LABELS = {
    "reject": "合同退回原因", "voidRequest": "作废申请原因", "voidReject": "作废退回原因",
    "preorder": "预下单申请原因", "preorderReject": "预下单退回原因",
}


def submitted_contract_reference(opportunity):
    if opportunity is None or views._normalize_opportunity_stage(opportunity.stage) != PENDING_STAGE:
        return None
    return _latest_submission(opportunity)


def _latest_submission(opportunity):
    latest = CrmHistoryLog.objects.filter(
        module=CrmHistoryLog.MODULE_OPPORTUNITY, target_id=opportunity.pk,
        action__in=("create", "stage", "update", "restore", SUBMIT_ACTION),
        summary__regex=r"(^|\n)【商机阶段】[^\n]* > (待审合同|项目待审)(\n|$)",
    ).values_list("action", "summary").first()
    if latest is None or latest[0] != SUBMIT_ACTION:
        return None
    parts = dict(line[1:].split("】", 1) for line in latest[1].splitlines() if line.startswith("【") and "】" in line)
    if parts.get("送审合同") and parts.get("送审版本"):
        return parts["送审合同"], parts["送审版本"]
    return None


def _owner_id(contract, opportunity):
    return opportunity.owner_user_id if opportunity is not None else contract.owner_user_id or contract.created_by


def _won(opportunity):
    return opportunity is None or (opportunity.stage in WIN_STAGES and opportunity.status == views.OPPORTUNITY_STATUS_ACTIVE)


def _state_available(action, contract, workflow):
    if workflow.state == "void" or contract.deleted_at or (workflow._state.adding and contract.status != PENDING_STATUS):
        return False
    if action in PREORDER_TRANSITIONS:
        if action == "preorder" and workflow.state not in {"draft", "pending", "approved"}:
            return False
        return workflow.preorder_state in PREORDER_TRANSITIONS[action][0]
    if action in {"submit", "approve", "sign"} and (
        contract.status != PENDING_STATUS or contract.contract_locked_at or not _won(contract.opportunity)
    ):
        return False
    return workflow.state in STATE_TRANSITIONS[action][0]


def _last_event(workflow, action):
    return next((entry for entry in reversed(workflow.history) if entry.get("action") == action), {})


def _can_act(request, action, contract, workflow):
    actor_id = views.get_request_permission_user_id(request)
    if not actor_id or views._ensure_not_limited_opportunity_role(request) is not None:
        return False
    opportunity = contract.opportunity
    owner_id = _owner_id(contract, opportunity)
    is_admin = views._is_crm_admin_request(request)
    if action == "submit":
        return actor_id == owner_id
    review_of = REVIEW_OF.get(action)
    if review_of is None:
        return actor_id == owner_id or is_admin
    applicant_id = _last_event(workflow, review_of).get("actorId")
    if not applicant_id or actor_id == applicant_id or (review_of == "submit" and actor_id == owner_id):
        return False
    return is_admin or (action == "sign" and bool(
        views._is_assigned_opportunity_business_user(request, opportunity) if opportunity is not None
        else contract.business_user_id and actor_id == contract.business_user_id
    ))


def workflow_payload(request, contract, workflow):
    actor_id = views.get_request_permission_user_id(request)
    opportunity = contract.opportunity
    can_manage = bool(actor_id) and (actor_id == _owner_id(contract, opportunity) or views._is_crm_admin_request(request))
    can_view_history = can_manage or bool(actor_id) and (
        (views._is_assigned_opportunity_business_user(request, opportunity) if opportunity is not None else actor_id == contract.business_user_id)
        or any(entry.get("actorId") == actor_id for entry in workflow.history)
    )
    expired_board_draft = bool(workflow.board_draft_id and board._draft_expired(workflow.board_draft))
    return {
        "status": workflow.state, "preorderStatus": workflow.preorder_state,
        "revision": workflow.revision, "history": workflow.history if can_view_history else [], "canManage": can_manage,
        "allowed": [action for action in ACTION_LABELS if (
            not expired_board_draft and _state_available(action, contract, workflow) and _can_act(request, action, contract, workflow)
        )],
    }


def _submission_problem(contract, opportunity, *, signing=False):
    details = views._contract_details_payload(contract.details)
    delivery = details["delivery"]
    payment = details["payment"]
    required = [
        (contract.signing_date, "签订日期"),
        (contract.buyer_name or details["buyerName"], "客户名称"),
        (contract.contract_amount.is_finite() and contract.contract_amount > 0, "大于零的合同金额"),
        (delivery["date"] or delivery["leadTimeText"] or delivery["standardLeadDays"], "交货时间"),
        (delivery["address"], "收货地址"),
    ]
    if opportunity is not None:
        required.append((opportunity.dealer_customer_name, "经销商"))
    if signing:
        try:
            number = views._normalize_contract_number_text(contract.contract_no, strict=True)
        except ValueError:
            number = ""
        required.append((number, "有效合同编号"))
    if contract.contract_type == "标准合同":
        required.append((contract.seller_name or contract.signing_company, "签约单位"))
    elif contract.contract_type == "非标合同":
        attachments = details.get("attachments") or views._contract_attachments_from_value(
            opportunity.contract_attachment if opportunity is not None else "",
        )
        required.append((attachments, "合同附件"))
    else:
        required.append((False, "合同类型"))
    if payment["mode"] == "manual":
        required.append((payment["manualTerm"], "付款约定"))
    else:
        raw_payment = views._normalize_contract_detail_object(
            views._normalize_contract_detail_object(contract.details, "合同明细", strict=False).get("payment"),
            "合同付款方式", strict=False,
        )
        advance_percent = views._normalize_contract_detail_number(
            raw_payment.get("advancePercent", payment["advancePercent"]), "合同预付款比例",
            strict=False, maximum=100,
        )
        required.append((advance_percent != "", "付款约定"))
    required.extend((
        row["payer"] and (row["payer"] != "我方承担" or row["budget"] != ""), row["name"],
    ) for row in views._normalize_opportunity_auxiliary_expenses(contract.auxiliary_expenses))
    products = details["productLines"]
    required.append((products and all(
        row["productName"] and row["unit"] and (row["quantity"] or 0) > 0 and row["salePrice"] != "" and row["taxRate"] != ""
        for row in products
    ), "产品名称、单位、数量和单价"))
    missing = [label for value, label in required if not value]
    if missing:
        return JsonResponse({"error": f"请完善合同资料：{'、'.join(missing)}"}, status=400)
    return views._validate_crm_date_text(contract.signing_date, "签订日期")


def _queue(request, keyword):
    visible_wins = views._filter_opportunity_queryset_for_crm(request, CrmOpportunity.objects.filter(
        deleted_at__isnull=True, stage__in=WIN_STAGES, status=views.OPPORTUNITY_STATUS_ACTIVE,
    )).order_by()
    visible_contracts = views._contract_visible_queryset(request).filter(status=PENDING_STATUS).filter(
        Q(opportunity_id__in=visible_wins.values("pk")) | Q(opportunity__isnull=True),
    ).order_by()
    approved_reviews = CrmOpportunityDuplicateReview.objects.filter(
        draft_id=OuterRef("workbench_workflow__board_draft_id"), status="approved", superseded_at__isnull=True,
    )
    visible_contracts = visible_contracts.filter(
        ~Q(workbench_workflow__board_draft__duplicate_deadline_at__lte=timezone.now()) | Exists(approved_reviews),
    )
    existing_contracts = CrmContract.objects.filter(opportunity_id=OuterRef("pk"), deleted_at__isnull=True, status=PENDING_STATUS)
    unsaved_wins = visible_wins.filter(~Exists(existing_contracts))
    if keyword:
        visible_contracts = visible_contracts.filter(
            Q(project_name__icontains=keyword) | Q(opportunity__name__icontains=keyword)
            | Q(customer_name__icontains=keyword) | Q(buyer_name__icontains=keyword)
            | Q(opportunity__customer_name__icontains=keyword) | Q(opportunity__order_type__icontains=keyword)
            | Q(workbench_workflow__board_draft__fields__dealerCustomerName__icontains=keyword)
            | Q(workbench_workflow__board_draft__fields__orderType__icontains=keyword)
            | Q(opportunity__dealer_customer_name__icontains=keyword) | Q(contract_no__icontains=keyword)
            | Q(owner__icontains=keyword) | Q(opportunity__owner__icontains=keyword),
        )
        unsaved_wins = unsaved_wins.filter(
            Q(name__icontains=keyword) | Q(customer_name__icontains=keyword)
            | Q(dealer_customer_name__icontains=keyword) | Q(contract_no__icontains=keyword)
            | Q(owner__icontains=keyword) | Q(order_type__icontains=keyword),
        )
    contract_rows = visible_contracts.values(
        row_id=Concat(Value("contract:"), F("pk")),
        row_name=Coalesce(NullIf("project_name", Value("")), "opportunity__name", Value("")),
        opportunityId=Coalesce("opportunity_id", Value(""), output_field=CharField()), contractId=F("pk"),
        customerName=Coalesce("opportunity__customer_name", "customer_name"),
        dealerCustomerName=Coalesce("opportunity__dealer_customer_name", Value("")),
        orderType=Coalesce("opportunity__order_type", Value("")),
        row_owner=Coalesce(NullIf("owner", Value("")), "opportunity__owner", Value("")),
        contractNo=F("contract_no"), row_amount=F("contract_amount"), row_updated=F("updated_at"),
    )
    opportunity_rows = unsaved_wins.values(
        row_id=Concat(Value("opportunity:"), F("pk")), row_name=F("name"),
        opportunityId=F("pk"), contractId=Value(""), customerName=F("customer_name"),
        dealerCustomerName=F("dealer_customer_name"), orderType=F("order_type"), row_owner=F("owner"),
        contractNo=F("contract_no"), row_amount=F("our_amount"), row_updated=F("updated_at"),
    )
    return contract_rows.union(opportunity_rows, all=True).order_by("-row_updated", "row_id")


def _workflow_for(contract):
    workflow = getattr(contract, "workbench_workflow", None)
    if workflow is not None:
        return workflow
    state = {SIGNED_STATUS: "signed", VOID_STATUS: "void"}.get(contract.status, "draft")
    return CrmWorkbenchContractWorkflow(contract_id=contract.pk, state=state)


def _draft_source_changed(contract):
    return contract.opportunity is not None and contract.opportunity.updated_at > contract.updated_at


def _submitted_contract_changed(contract, workflow):
    opportunity = contract.opportunity
    return (
        workflow.submitted_contract_revision != contract.updated_at
        or (opportunity is not None and workflow.submitted_source_revision != opportunity.updated_at)
    )


def _contract_row(request, contract):
    opportunity = contract.opportunity
    workflow = _workflow_for(contract)
    payload = workflow_payload(request, contract, workflow)
    board_fields = workflow.board_draft.fields if workflow.board_draft_id else {}
    return {
        "id": f"contract:{contract.pk}", "contractId": contract.pk, "opportunityId": contract.opportunity_id or "",
        "contractSource": contract.contract_source or ("绑定商机" if opportunity else "直接新增"),
        "name": contract.project_name or (opportunity.name if opportunity else ""),
        "owner": contract.owner or (opportunity.owner if opportunity else ""),
        "customerName": opportunity.customer_name if opportunity else contract.customer_name,
        "dealerCustomerName": opportunity.dealer_customer_name if opportunity else board_fields.get("dealerCustomerName", ""),
        "orderType": opportunity.order_type if opportunity else board_fields.get("orderType", ""), "contractNo": contract.contract_no,
        "amount": float(contract.contract_amount), "canSubmit": "submit" in payload["allowed"],
        "workflowStatus": STATE_LABELS[workflow.state], "workflow": payload,
    }


def _detail_payload(request, contract):
    item = _contract_row(request, contract)
    workflow = _workflow_for(contract)
    opportunity = contract.opportunity
    source_changed = (
        _draft_source_changed(contract) if workflow.state == "draft"
        else workflow.state in {"pending", "approved"} and _submitted_contract_changed(contract, workflow)
    )
    return {
        "item": item, "workflow": item["workflow"], "revision": contract.updated_at.isoformat(),
        "sourceRevision": opportunity.updated_at.isoformat() if opportunity else "", "sourceChanged": source_changed,
        **({"duplicate": direct_contracts.duplicate_payload(request, workflow.board_draft)} if workflow.board_draft_id else {}),
    }


@require_GET
def workbench_contracts(request):
    denied = views._ensure_crm_access(request)
    if denied is not None:
        return denied
    if request.GET.get("capability") == "board-direct":
        response = JsonResponse({"canCreateDirectContract": board._access(request) is None})
        response["Cache-Control"] = "private, no-store"
        return response
    denied = views._ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    page = max(1, min(1000000, views._int(request.GET.get("page"), 1)))
    page_size = min(100, max(1, views._int(request.GET.get("pageSize"), 20)))
    queue = _queue(request, request.GET.get("q", "").strip()[:255])
    total = queue.count()
    total_pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, total_pages)
    rows = list(queue[(page - 1) * page_size:page * page_size])
    contract_ids = [row["contractId"] for row in rows if row["contractId"]]
    contracts = CrmContract.objects.select_related("opportunity", "workbench_workflow__board_draft").in_bulk(contract_ids)
    items = []
    for row in rows:
        if row["contractId"]:
            contract = contracts.get(row["contractId"])
            if contract is not None:
                items.append(_contract_row(request, contract))
            continue
        items.append({
            "id": row["row_id"], "name": row["row_name"], "owner": row["row_owner"],
            "contractSource": "绑定商机",
            "amount": float(row["row_amount"]), "workflowStatus": "待编写", "canSubmit": False,
            **{key: row[key] for key in ("opportunityId", "contractId", "customerName", "dealerCustomerName", "orderType", "contractNo")},
        })
    response = JsonResponse({"items": items, "total": total, "page": page, "pageSize": page_size, "totalPages": total_pages})
    response["Cache-Control"] = "private, no-store"
    return response


@require_GET
def workbench_contract_detail(request, contract_id):
    denied = views._ensure_crm_access(request) or views._ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    contract = views._contract_visible_queryset(request).select_related("opportunity", "workbench_workflow__board_draft").filter(pk=contract_id).first()
    if contract is None:
        return JsonResponse({"error": "合同不存在或当前账号无权查看"}, status=404)
    response = JsonResponse(_detail_payload(request, contract))
    response["Cache-Control"] = "private, no-store"
    return response


@require_GET
def workbench_contract_attachment(request, contract_id, attachment_id):
    denied = views._ensure_crm_access(request)
    if denied is not None:
        return denied
    contract = views._contract_visible_queryset(request).select_related("opportunity").filter(pk=contract_id).first()
    missing = JsonResponse({"error": "合同文件不存在"}, status=404)
    if contract is None:
        return missing
    attachments = views._contract_detail_attachments_from_value(contract.details)
    scopes = set()
    if contract.opportunity is not None:
        attachments.extend(views._opportunity_contract_attachments(contract.opportunity))
    else:
        scopes = {
            f"draft-{views._safe_filename_part(user_id, 'user')}"
            for user_id in (contract.owner_user_id, contract.created_by, views.get_request_permission_user_id(request))
            if user_id
        }
    for attachment in attachments:
        if attachment["id"] != attachment_id:
            continue
        try:
            path = views._contract_attachment_disk_path(attachment["path"])
            if path is None or not path.is_file():
                continue
            if contract.opportunity is None:
                relative_parts = path.relative_to(views._contract_attachment_root().resolve()).parts
                if len(relative_parts) < 2 or relative_parts[0] not in scopes:
                    continue
            response = FileResponse(path.open("rb"), as_attachment=True, filename=attachment["name"])
        except (OSError, ValueError, RuntimeError):
            continue
        response["Cache-Control"] = "private, no-store"
        return response
    return missing


@csrf_exempt
@require_POST
def workbench_contract_output(request):
    denied = views._ensure_crm_access(request)
    if denied is not None:
        return denied
    data = views._body(request)
    contract_id = views._str(data, "contractId").strip()
    opportunity_id = views._str(data, "opportunityId").strip()
    if contract_id:
        contract = views._contract_visible_queryset(request).select_related("opportunity").filter(pk=contract_id).first()
        if contract is None or (opportunity_id and opportunity_id != contract.opportunity_id):
            return JsonResponse({"error": "合同不存在或当前账号无权查看"}, status=404)
        opportunity = contract.opportunity
        workflow = _workflow_for(contract)
        source = {
            "contractDetails": contract.details, "auxiliaryExpenses": contract.auxiliary_expenses,
            "name": contract.project_name or (opportunity.name if opportunity else ""), "contractNo": contract.contract_no,
            "contractSigningDate": contract.signing_date, "signingCompany": contract.seller_name or contract.signing_company,
            "customerName": contract.customer_name or (opportunity.customer_name if opportunity else ""),
            "dealerCustomerName": opportunity.dealer_customer_name if opportunity else (
                workflow.board_draft.fields.get("dealerCustomerName", "") if workflow.board_draft_id else ""
            ),
        }
    elif not opportunity_id and data.get("boardDirect") is True:
        denied = board._access(request)
        if denied is not None:
            return denied
        source = {
            "contractDetails": {}, "auxiliaryExpenses": [],
            "name": "", "contractNo": "", "contractSigningDate": "", "signingCompany": "",
            "customerName": "", "dealerCustomerName": "",
        }
    else:
        opportunity = views._contract_opportunity_for_request(request, opportunity_id)
        if opportunity is None or opportunity.stage not in WIN_STAGES or opportunity.status != views.OPPORTUNITY_STATUS_ACTIVE:
            return JsonResponse({"error": "待签商机不存在或当前账号无权查看"}, status=404)
        source = {
            "contractDetails": opportunity.contract_details, "auxiliaryExpenses": opportunity.auxiliary_expenses,
            "name": opportunity.name, "contractNo": opportunity.contract_no,
            "contractSigningDate": opportunity.contract_signing_date, "signingCompany": opportunity.signing_company,
            "customerName": opportunity.customer_name, "dealerCustomerName": opportunity.dealer_customer_name,
        }

    try:
        file_format, sections = historical_contract_output.output_options(data)
        raw_details = views._normalize_contract_detail_object(
            data.get("contractDetails", source["contractDetails"]), "合同明细", strict=True,
        )
        details = views._normalize_opportunity_contract_details(raw_details, strict="contractDetails" in data)
        payment = views._normalize_contract_detail_object(raw_details.get("payment"), "合同付款方式", strict=False)
        if payment.get("advancePercent") in ("", None):
            details["payment"]["advancePercent"] = ""
        raw_expenses = data.get("auxiliaryExpenses", source["auxiliaryExpenses"])
        expenses = views._normalize_opportunity_auxiliary_expenses(raw_expenses, strict="auxiliaryExpenses" in data)
        expense_keys = {
            str(row.get("key") or "").strip() for row in (raw_expenses if isinstance(raw_expenses, list) else [])
            if isinstance(row, dict) and row.get("payer")
        }
        fields = {
            key: views._normalize_contract_detail_text(data.get(key, source[key]), label, limit, strict=True)
            for key, label, limit in (
                ("name", "项目名称", 255), ("contractSigningDate", "签订日期", 32),
                ("signingCompany", "签约单位", 255), ("customerName", "客户名称", 255),
                ("dealerCustomerName", "经销商", 255),
            )
        }
        details["buyerName"] = details["buyerName"] or fields["customerName"]
        fields.update({
            "contractNo": details["contractNo"] if "contractNo" in raw_details else source["contractNo"],
            "contractDetails": details,
            "auxiliaryExpenses": [row for row in expenses if row["key"] in expense_keys],
        })
    except ValueError as cause:
        return JsonResponse({"error": str(cause)}, status=400)
    return historical_contract_output.output_response(fields, file_format, sections)


def _send_to_business_review(request, contract, opportunity):
    before = views._opportunity_history_snapshot(opportunity)
    details = views._contract_details_payload(contract.details)
    attachments = {
        row["id"]: row
        for row in [
            *views._contract_attachments_from_value(opportunity.contract_attachment),
            *views._contract_attachments_from_value(details.get("attachments")),
        ]
    }
    details.update({"contractNo": contract.contract_no, "signingDate": contract.signing_date, "attachments": list(attachments.values())})
    opportunity.stage = PENDING_STAGE
    opportunity.contract_no = contract.contract_no
    opportunity.contract_signing_date = contract.signing_date
    opportunity.order_time = contract.signing_date
    opportunity.contract_type = contract.contract_type
    opportunity.signing_company = (contract.signing_company or contract.seller_name)[:32]
    opportunity.contract_details = details
    opportunity.contract_attachment = views._serialize_contract_attachments(list(attachments.values()))
    opportunity.our_amount = contract.contract_amount
    opportunity.total_amount = contract.project_total_amount or opportunity.total_amount or contract.contract_amount
    opportunity.amount = opportunity.total_amount
    opportunity.save(update_fields=(
        "stage", "contract_no", "contract_signing_date", "order_time", "contract_type", "signing_company",
        "contract_details", "contract_attachment", "our_amount", "total_amount", "amount", "updated_at",
    ))
    after = views._opportunity_history_snapshot(opportunity)
    change = views._history_diff_lines(before, after, [
        ("stage", "商机阶段"), ("contractNo", "合同编号"), ("ourAmount", "我方金额"), ("totalAmount", "项目总金额"),
    ])
    change.extend((f"【送审合同】{contract.pk}", f"【送审版本】{contract.updated_at.isoformat()}"))
    views._record_crm_history(
        request, CrmHistoryLog.MODULE_OPPORTUNITY, opportunity.pk, opportunity.name,
        SUBMIT_ACTION, views._history_summary("合同已签订，提交商务审核", change),
    )
    views._sync_customer_derived_metrics({opportunity.customer_id})
    transaction.on_commit(views._bump_customer_list_cache_version)


def _has_fulfillment(contract):
    if contract.shipment_records.filter(status=CrmShipmentRecord.STATUS_ACTIVE).exists():
        return True
    if any(views._invoice_legacy_finance_totals(contract)) or any(views._payment_legacy_finance_totals(contract)):
        return True
    ledgers = (
        CrmInvoiceApplication.objects.exclude(status=CrmInvoiceApplication.STATUS_VOID),
        CrmPaymentRecord.objects.exclude(status=CrmPaymentRecord.STATUS_VOID),
    )
    keys = ("contractId", "contract_id", "id")
    if connection.features.supports_json_field_contains:
        relevant_rows = Q()
        for key in keys:
            relevant_rows |= Q(contract_items__contains=[{key: contract.pk}])
        return any(ledger.filter(relevant_rows).exists() for ledger in ledgers)
    return any(
        isinstance(row, dict) and any(row.get(key) == contract.pk for key in keys)
        for ledger in ledgers for rows in ledger.values_list("contract_items", flat=True).iterator()
        if isinstance(rows, list) for row in rows
    )


def _void_contract(request, contract, opportunity):
    contract.status = VOID_STATUS
    contract.save(update_fields=("status", "updated_at"))
    if opportunity is None or views._normalize_opportunity_stage(opportunity.stage) not in {PENDING_STAGE, "已签合同"}:
        return
    submitted = _latest_submission(opportunity)
    if submitted is None or contract.pk != submitted[0]:
        return
    before = views._opportunity_history_snapshot(opportunity)
    opportunity.stage = WIN_STAGES[0]
    opportunity.save(update_fields=("stage", "updated_at"))
    views._record_crm_history(
        request, CrmHistoryLog.MODULE_OPPORTUNITY, opportunity.pk, opportunity.name, "stage",
        views._history_summary("合同作废，商机返回中标待签", views._history_diff_lines(
            before, views._opportunity_history_snapshot(opportunity), [("stage", "商机阶段")],
        )),
    )
    views._sync_customer_derived_metrics({opportunity.customer_id})
    transaction.on_commit(views._bump_customer_list_cache_version)


def _workflow_conflict():
    return JsonResponse({"error": "合同或商机资料已更新，请重新打开后重试", "code": "REVISION_CONFLICT"}, status=409)


def _apply_action(request, contract_id, data, *, compatibility=False):
    denied = views._ensure_crm_access(request) or views._ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    source = views._contract_visible_queryset(request).only("opportunity_id").filter(pk=contract_id).first()
    if source is None:
        return JsonResponse({"error": "合同不存在或当前账号无权查看"}, status=404)
    action = data.get("action")
    if not isinstance(action, str) or action not in ACTION_LABELS:
        return JsonResponse({"error": "合同流程操作不合法"}, status=400)
    raw_reason = data.get("reason", "")
    reason = raw_reason.strip() if isinstance(raw_reason, str) else ""
    if not isinstance(raw_reason, str) or len(reason) > 2000 or (action in REASON_LABELS and not reason):
        return JsonResponse({"error": f"请检查{REASON_LABELS.get(action, '备注')}，最多 2000 字"}, status=400)
    source_revision = data.get("sourceRevision", "")
    revision = data.get("revision")
    workflow_revision = data.get("workflowRevision")
    if not isinstance(revision, str) or not revision.strip() or not isinstance(source_revision, str) or (
        source.opportunity_id and not source_revision.strip()
    ) or (not source.opportunity_id and source_revision) or (not compatibility and type(workflow_revision) is not int):
        return _workflow_conflict()
    with transaction.atomic():
        opportunity = None
        if source.opportunity_id:
            opportunity = CrmOpportunity.objects.select_for_update().filter(pk=source.opportunity_id, deleted_at__isnull=True).first()
            if opportunity is None:
                return JsonResponse({"error": "合同或商机不存在"}, status=404)
        contract = CrmContract.objects.select_for_update().filter(pk=contract_id, opportunity=opportunity, deleted_at__isnull=True).first()
        if contract is None or not views._contract_visible_queryset(request).filter(pk=contract_id).exists():
            return JsonResponse({"error": "合同不存在或当前账号无权查看"}, status=404)
        contract.opportunity = opportunity
        workflow = _workflow_for(contract)
        conflict = views._record_revision_conflict({"updatedAt": revision}, contract, "合同")
        if conflict is None and opportunity is not None:
            conflict = views._record_revision_conflict({"updatedAt": source_revision}, opportunity, "商机")
        if conflict is not None:
            return conflict
        if workflow_revision is not None and workflow_revision != workflow.revision:
            return _workflow_conflict()
        if not _state_available(action, contract, workflow):
            return JsonResponse({"error": "当前合同状态不支持此操作，请刷新后重试"}, status=409)
        if not _can_act(request, action, contract, workflow):
            return views._crm_record_forbidden()
        if action in {"submit", "preorder", "preorderApprove"} and workflow.state == "draft" and _draft_source_changed(contract):
            return JsonResponse({"error": "商机资料已变化，请核对并保存合同草稿后重试"}, status=409)
        if (
            action in {"approve", "sign", "preorder", "preorderApprove"}
            and workflow.state in {"pending", "approved"}
            and _submitted_contract_changed(contract, workflow)
        ):
            return JsonResponse({"error": "已提交的合同或商机资料已变化，请退回草稿核对后重试"}, status=409)
        if action in {"submit", "sign"}:
            problem = _submission_problem(contract, opportunity, signing=action == "sign")
            if problem is not None:
                return problem
        draft = None
        if workflow.board_draft_id and opportunity is None:
            draft = CrmOpportunityBoardDraft.objects.select_for_update().get(pk=workflow.board_draft_id)
            workflow.board_draft = draft
            if board._draft_expired(draft):
                return JsonResponse({"error": "重复确认已过期，合同草稿仅可查看"}, status=409)
            if action in {"submit", "sign"}:
                try:
                    direct_contracts.check_submission(request, contract, draft, signing=action == "sign")
                except ValueError as error:
                    return JsonResponse({"error": str(error)}, status=getattr(error, "status", 400))
        if action in {"voidRequest", "voidApprove"} and _has_fulfillment(contract):
            return JsonResponse({"error": "合同已有有效发货、开票或收款流水，不能作废"}, status=409)

        if action == "submit":
            workflow.submitted_contract_revision = contract.updated_at
            workflow.submitted_source_revision = opportunity.updated_at if opportunity is not None else None
        elif action == "reject":
            workflow.submitted_contract_revision = None
            workflow.submitted_source_revision = None
        elif action == "sign":
            if draft is not None:
                opportunity = direct_contracts.promote(request, contract, draft)
            if opportunity is None:
                contract.status = SIGNED_STATUS
                contract.save(update_fields=("status", "updated_at"))
            else:
                _send_to_business_review(request, contract, opportunity)
        elif action == "voidApprove":
            _void_contract(request, contract, opportunity)
        if action in STATE_TRANSITIONS:
            workflow.state = STATE_TRANSITIONS[action][1]
        else:
            workflow.preorder_state = PREORDER_TRANSITIONS[action][1]
        actor_id, actor_name = views._actor_profile(request)
        workflow.history = [*workflow.history, {
            "id": uuid4().hex, "action": action, "actorId": actor_id, "actorName": actor_name or actor_id,
            "at": timezone.now().isoformat(), "reason": reason, "amount": str(contract.contract_amount),
        }]
        workflow.revision += 1
        workflow.save()
        label = ACTION_LABELS[action]
        views._record_crm_history(
            request, "contract", contract.pk, contract.project_name, action, f"{label}：{reason}" if reason else label,
        )
        transaction.on_commit(views._bump_opportunity_list_cache_version)
        contract.workbench_workflow = workflow
        return JsonResponse({
            **_detail_payload(request, contract),
            "contract": views.serialize_crm_contract(contract, request),
            "opportunity": views.serialize_opportunity(opportunity, request) if opportunity is not None else None,
        })


@csrf_exempt
@require_POST
def workbench_contract_action(request, contract_id):
    try:
        return _apply_action(request, contract_id, views._body(request))
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=getattr(error, "status", 400))


@csrf_exempt
@require_POST
def submit_workbench_contract(request, contract_id):
    return _apply_action(request, contract_id, {**views._body(request), "action": "submit"}, compatibility=True)
