"""Build a new business opportunity when signing a board contract."""

from decimal import Decimal, ROUND_HALF_UP

from django.utils import timezone
from django.utils.crypto import constant_time_compare

from ..models import CrmCustomer, CrmOpportunity, CrmOpportunityBoardDraft, CrmWorkbenchContractWorkflow
from . import opportunity_board as board, views
from .sales_territories import territory_paths, territory_query


SELECTIONS = ("customerId", "signingCustomerId", "dealerCustomerId", "orderType")
DISPLAY_FIELDS = (*SELECTIONS, "customerName", "signingCustomerName", "dealerCustomerName")


def create_payload(request, data):
    board._require(board._access(request))
    if views._str(data, "contractSource") != "直接新增" or views._str(data, "opportunityId"):
        raise board.BoardError("请从商机看板新增未绑定商机的合同")
    return {**data, "status": "待审核", "ownerUserId": board._actor_id(request)}


def _selection(data, previous):
    raw = data.get("boardDirect", {})
    if not isinstance(raw, dict) or set(raw) - set(SELECTIONS):
        raise board.BoardError("直接合同的客户或业务属性格式不正确")
    return {
        field: views._normalize_contract_detail_text(raw.get(field, previous.get(field)), field, 64, strict=True)
        for field in SELECTIONS
    }


def _project_fields(request, contract, selected):
    date = contract.signing_date
    board._require(views._validate_crm_date_text(date, "签订日期"))
    fields = board._draft_fields(request, board.DIRECT_CONTRACT_STAGE, {
        **selected, "name": contract.project_name, "ownerUserId": contract.owner_user_id,
        "projectTime": date[:7],
    })
    if fields.get("customerId"):
        paths = territory_paths({contract.owner_user_id})
        if paths and not CrmCustomer.objects.filter(territory_query(paths=paths), pk=fields["customerId"]).exists():
            raise board.BoardError("终端用户不在合同负责人负责的区域内", 403)
    return {**fields, "contractSigningDate": date}


def _contract_amount(details):
    total = Decimal("0.00")
    for line in details["productLines"]:
        if line["salePrice"] == "" or line["quantity"] == "":
            return Decimal("0.00")
        total += (Decimal(str(line["salePrice"])) * Decimal(str(line["quantity"]))).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP,
        )
    if total > views.OPPORTUNITY_CONTRACT_DETAIL_MAX_AMOUNT:
        raise board.BoardError("合同产品合计超出允许范围")
    return total


def edit_payload(request, contract, workflow, data):
    draft = workflow.board_draft
    if draft.created_by != board._actor_id(request):
        raise board.BoardError("当前合同草稿不可编辑", 403)
    if not views._str(data, "updatedAt"):
        raise board.BoardError("合同资料已更新，请重新打开后操作", 409)
    return {**data, "ownerUserId": draft.created_by, "status": contract.status}


def validate_attachment_paths(request, details, previous_details):
    existing_paths = {
        views._contract_attachment_path_key(attachment["path"])
        for attachment in views._contract_detail_attachments_from_value(previous_details)
    }
    scope = f"draft-{views._safe_filename_part(board._actor_id(request), 'user')}"
    scope_root = views._contract_attachment_root().resolve() / scope
    files = [
        *details.get("attachments", []),
        *(attachment for line in details["productLines"] for attachment in (line.get("custom") or {}).get("files", [])),
    ]
    for attachment in files:
        path = views._contract_attachment_disk_path(attachment["path"])
        if path is None or scope_root not in path.parents or (
            attachment["path"] not in existing_paths and not path.is_file()
        ):
            raise board.BoardError(f"合同文件「{attachment['name']}」不可用，请重新上传")


def save_contract(request, contract, data, workflow=None):
    if workflow is None:
        draft = CrmOpportunityBoardDraft(id=views._id("opp-draft"), stage=board.DIRECT_CONTRACT_STAGE, created_by=contract.owner_user_id)
    else:
        draft = CrmOpportunityBoardDraft.objects.select_for_update().get(pk=workflow.board_draft_id)
        if board._draft_expired(draft):
            raise board.BoardError("重复确认已过期，合同草稿仅可查看", 409)

    selected = _selection(data, draft.fields)
    fields = _project_fields(request, contract, selected)
    details = views._contract_details_payload(contract.details)
    details.update({"buyerName": fields["signingCustomerName"], "buyerSourceId": fields["signingCustomerId"]})
    details["buyerBusinessInfo"]["name"] = fields["signingCustomerName"]
    contract.details = details
    contract.buyer_name = fields["signingCustomerName"]
    contract.customer_id = fields["customerId"]
    contract.customer_name = fields["customerName"]
    contract.contract_amount = contract.project_total_amount = _contract_amount(details)

    board._lock_customer(fields)
    checked = board._match_duplicates(request, draft.stage, fields, draft=draft)
    if draft.fields.get("duplicateConfirmation") == checked["signature"]:
        fields["duplicateConfirmation"] = checked["signature"]
    draft.fields = fields
    draft.customer_id = fields["customerId"] or None
    draft.project_year = checked["period"]
    if workflow is None:
        draft.save(force_insert=True)
    else:
        draft.revision += 1
    board._track_review(draft, checked)
    draft.save()
    contract.save()
    if workflow is None:
        workflow = CrmWorkbenchContractWorkflow.objects.create(contract=contract, board_draft=draft)
    else:
        workflow.board_draft = draft
    contract.workbench_workflow = workflow


def field_payload(draft):
    return {key: draft.fields.get(key, "") for key in DISPLAY_FIELDS}


def duplicate_payload(request, draft, checked=None):
    is_owner = draft.created_by == board._actor_id(request)
    if draft.promoted_at or not (is_owner or views._is_crm_admin_request(request)):
        return None
    if checked is None:
        checked = board._match_duplicates(request, draft.stage, draft.fields, draft=draft)
    review = board._review_state(draft, checked)
    if review is not None:
        review["canSubmit"] = is_owner and review["canSubmit"]
    return {
        **checked, "draftId": draft.pk, "revision": str(draft.revision),
        "review": review,
        "deadlineAt": draft.duplicate_deadline_at.isoformat() if draft.duplicate_deadline_at else "",
        "canConfirm": is_owner and not board._draft_expired(draft),
        "confirmed": checked["level"] == "self" and draft.fields.get("duplicateConfirmation") == checked["signature"],
    }


def confirm_duplicate(request, draft, signature):
    if draft.stage != board.DIRECT_CONTRACT_STAGE:
        raise board.BoardError("此合同草稿不支持单人确认")
    board._lock_customer(draft.fields)
    checked = board._match_duplicates(request, draft.stage, draft.fields, draft=draft)
    if checked["level"] != "self" or not constant_time_compare(signature, checked["signature"]):
        raise board.BoardError("重复情况已变化，请重新核对", 409)
    draft.fields = {**draft.fields, "duplicateConfirmation": checked["signature"]}
    draft.revision += 1
    draft.save(update_fields=("fields", "revision", "updated_at"))
    board._audit(request, draft, "duplicate_confirm", "确认本人重复商机")
    return duplicate_payload(request, draft, checked)


def check_submission(request, contract, draft, *, signing=False):
    fields = draft.fields
    if board._draft_expired(draft):
        raise board.BoardError("重复确认已过期，合同草稿仅可查看", 409)
    details = views._contract_details_payload(contract.details)
    required = {
        "customerId": "终端用户", "signingCustomerId": "合同对象", "dealerCustomerId": "经销商", "orderType": "业务属性",
    }
    missing = [label for key, label in required.items() if not fields.get(key)]
    if not details["delivery"]["date"]:
        missing.append("交付日期")
    if missing:
        raise board.BoardError(f"请完善直接合同资料：{'、'.join(missing)}")
    board._lock_customer(fields)
    selected = {key: fields[key] for key in SELECTIONS}
    current = _project_fields(request, contract, selected)
    if any(current[key] != fields.get(key) for key in (*DISPLAY_FIELDS, "ownerUserId", "contractSigningDate")):
        raise board.BoardError("合同关联客户资料已更新，请退回草稿并重新保存", 409)
    if not signing:
        return
    checked = board._match_duplicates(request, draft.stage, fields, draft=draft)
    if checked["level"] == "self" and fields.get("duplicateConfirmation") != checked["signature"]:
        raise board.BoardError("同一年度已有本人的相同终端用户商机，请确认重复提示", 409)
    if checked["level"] == "cross" and not board._review_state(draft, checked)["canSave"]:
        raise board.BoardError("同一年度已有其他业务员的商机，请提交领导确认", 409)


def promote(request, contract, draft):
    fields = draft.fields
    opportunity = views._apply_opportunity(CrmOpportunity(opportunity_id=views._id("opp")), {
        **fields, "stage": "中标待签", "status": views.OPPORTUNITY_STATUS_ACTIVE, "source": "直接合同",
        "ourAmount": contract.contract_amount, "totalAmount": contract.contract_amount, "probability": 100,
        "auxiliaryExpenses": contract.auxiliary_expenses,
    }, request)
    opportunity.created_by = contract.created_by
    opportunity.save(force_insert=True)
    views._replace_opportunity_children(opportunity, {"integrators": [{"name": opportunity.dealer_customer_name}]})
    contract.opportunity = opportunity
    contract.contract_source = "绑定商机"
    contract.save(update_fields=("opportunity", "contract_source", "updated_at"))
    draft.promoted_to = opportunity
    draft.promoted_at = timezone.now()
    draft.save(update_fields=("promoted_to", "promoted_at", "updated_at"))
    return opportunity
