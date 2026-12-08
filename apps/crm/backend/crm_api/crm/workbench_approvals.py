"""Approval inbox built from the owning CRM workflows and their audit records."""

from typing import NamedTuple

from django.db.models import F, OuterRef, Q, Subquery
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

from ..models import CrmHistoryLog, CrmOpportunity, CrmOpportunityDuplicateReview, CrmWorkbenchContractWorkflow, Employee
from ..workbench_borrowing_models import CrmBorrowingApplication
from . import opportunity_board, views, workbench_contracts
from .workbench_borrowing import BorrowingError, BorrowingScope
from .workbench_contracts import SUBMIT_ACTION
from .special_prices import ROLES as SPECIAL_PRICE_ROLES, approval_requests as special_price_approval_requests


STATUS_LABELS = {
    "pending": "待审批", "approved": "已通过", "rejected": "已退回",
    "withdrawn": "已撤回", "expired": "已过期",
}
CONTRACT_PENDING_STAGES = ("待审合同", "项目待审")
CONTRACT_SIGNED_STAGES = ("已签合同", "项目签订")


class ContractApprovalFlow(NamedTuple):
    type: str
    label: str
    submit: str
    approve: str
    reject: str
    state: str
    pending: str


WORKBENCH_CONTRACT_FLOWS = (
    ContractApprovalFlow("contract-submit", "合同审核", "submit", "approve", "reject", "state", "pending"),
    ContractApprovalFlow("contract-preorder", "预下单申请", "preorder", "preorderApprove", "preorderReject", "preorder_state", "pending"),
    ContractApprovalFlow("contract-void", "合同作废申请", "voidRequest", "voidApprove", "voidReject", "state", "voidPending"),
)


def _iso_time(value):
    if isinstance(value, str):
        return value
    return value.isoformat() if value else ""


def _row(target, approval_type, type_label, title, status, submitted_at, applicant_id, actor, *,
         applicant_name="", amount=None, decided_at=None, can_review=False, reviewed_by="", reviewer_name="", note="",
         summary="", reviewed_by_me=None):
    record_id = target.get("requestId") or target["id"]
    return {
        "id": f"{approval_type}:{record_id}", "type": approval_type,
        "title": title or type_label, "typeLabel": type_label,
        "status": status, "statusLabel": STATUS_LABELS.get(status, status),
        "applicantId": applicant_id or "", "applicantName": applicant_name,
        "submittedAt": _iso_time(submitted_at),
        "decidedAt": _iso_time(decided_at),
        "amount": float(amount) if amount is not None else None,
        "submittedByMe": applicant_id == actor, "canReview": can_review,
        "reviewedByMe": reviewed_by == actor if reviewed_by_me is None else reviewed_by_me,
        "reviewerId": reviewed_by or "", "reviewerName": reviewer_name,
        "note": note, "summary": summary, "target": target,
    }


def _contract_rows(request, actor):
    # Older pending contracts without a stage audit remain actionable for their
    # reviewer. Unknown submitter and submission time are left blank.
    audit = CrmHistoryLog.objects.filter(module=CrmHistoryLog.MODULE_OPPORTUNITY, target_id=OuterRef("pk"))
    submissions = audit.filter(
        action__in=("create", "stage", "update", "restore", SUBMIT_ACTION),
        summary__regex=r"(^|\n)【商机阶段】[^\n]* > (待审合同|项目待审)(\n|$)",
    )
    decisions = audit.filter(
        action="contract_review",
        summary__regex=r"(^|\n)【商机阶段】(待审合同|项目待审) > (已签合同|项目签订)(\n|$)",
    )
    context = views._crm_request_context(request)
    business_owners = context.get("business_owner_user_ids")
    if not context["is_admin"] and business_owners is None:
        business_owners = views._opportunity_owner_user_ids_for_business_user(actor)
    pending = Q(stage__in=CONTRACT_PENDING_STAGES)
    pending_visible = pending if context["is_admin"] else pending & Q(owner_user_id__in=business_owners or ())
    reviews_allowed = not views._context_is_opportunity_readonly_only(context)
    if not reviews_allowed:
        pending_visible = Q(pk__in=[])
    reviewed = Q(stage__in=CONTRACT_SIGNED_STAGES, approval_reviewed__isnull=False) & (
        Q(approval_submitted__isnull=True) | Q(approval_reviewed__gte=F("approval_submitted"))
    )
    records = views._filter_opportunity_queryset_for_crm(request, CrmOpportunity.objects.filter(
        deleted_at__isnull=True, stage__in=(*CONTRACT_PENDING_STAGES, *CONTRACT_SIGNED_STAGES),
    ).exclude(status=views.OPPORTUNITY_STATUS_FAILED))
    records = records.only("name", "stage", "owner_user_id", "contract_no", "customer_name", "our_amount").annotate(
        approval_applicant=Subquery(submissions.values("actor_user_id")[:1]),
        approval_applicant_name=Subquery(submissions.values("actor_name")[:1]),
        approval_submitted=Subquery(submissions.values("created_at")[:1]),
        approval_reviewer=Subquery(decisions.values("actor_user_id")[:1]),
        approval_reviewer_name=Subquery(decisions.values("actor_name")[:1]),
        approval_reviewed=Subquery(decisions.values("created_at")[:1]),
    ).filter(
        pending_visible | pending & Q(approval_applicant=actor)
        | reviewed & (Q(approval_reviewer=actor) | Q(approval_applicant=actor)),
    ).order_by()
    for item in records.iterator(chunk_size=200):
        is_pending = item.stage in CONTRACT_PENDING_STAGES
        can_review = is_pending and reviews_allowed and views._can_review_opportunity_contract(request, item)
        if is_pending and not can_review and item.approval_applicant != actor:
            continue
        yield _row(
            {"kind": "contract", "id": item.pk, "opportunityId": item.pk}, "contract-review", "商务审核", item.name,
            "pending" if is_pending else "approved", item.approval_submitted, item.approval_applicant, actor,
            applicant_name=item.approval_applicant_name or "", amount=item.our_amount, can_review=can_review,
            decided_at=None if is_pending else item.approval_reviewed,
            reviewed_by="" if is_pending else item.approval_reviewer,
            reviewer_name="" if is_pending else item.approval_reviewer_name or "",
            summary=" · ".join(filter(None, (item.contract_no, item.customer_name))),
        )


def _contract_approval_requests(history, flow):
    # The same request may be approved and then returned before signing.
    # Keep the latest outcome and everyone who made a decision on that request.
    decision = None
    reviewers = set()
    latest = True
    for event in reversed(history):
        action = event.get("action")
        if action in (flow.approve, flow.reject):
            decision = decision or event
            reviewers.add(event.get("actorId"))
        elif action == flow.submit:
            yield event, decision, reviewers, latest
            decision = None
            reviewers = set()
            latest = False


def _workbench_contract_rows(request, actor):
    visible_contracts = views._contract_visible_queryset(request).order_by().values("pk")
    workflows = CrmWorkbenchContractWorkflow.objects.filter(
        contract_id__in=visible_contracts,
    ).exclude(history=[]).select_related("contract", "contract__opportunity", "board_draft").order_by()
    for workflow in workflows.iterator(chunk_size=200):
        contract = workflow.contract
        allowed = None
        for flow in WORKBENCH_CONTRACT_FLOWS:
            for submitted, decision, reviewers, latest in _contract_approval_requests(workflow.history, flow):
                pending = latest and decision is None and getattr(workflow, flow.state) == flow.pending
                if decision is None and not pending:
                    continue
                applicant = submitted.get("actorId")
                request_id = submitted.get("id")
                if not applicant or not request_id:
                    continue
                can_review = False
                if pending:
                    if allowed is None:
                        allowed = set(workbench_contracts.workflow_payload(request, contract, workflow)["allowed"])
                    can_review = flow.approve in allowed or flow.reject in allowed
                reviewed_by_me = actor in reviewers
                if applicant != actor and not reviewed_by_me and not can_review:
                    continue
                decided = decision or {}
                target = {
                    "kind": "workbench-contract", "id": contract.pk, "contractId": contract.pk,
                    "opportunityId": contract.opportunity_id or "", "requestId": str(request_id),
                    "submitAction": flow.submit, "approveAction": flow.approve, "rejectAction": flow.reject,
                }
                status = "pending"
                if decision is not None:
                    status = "approved" if decision["action"] == flow.approve else "rejected"
                yield _row(
                    target, flow.type, flow.label, contract.project_name, status, submitted.get("at"), applicant, actor,
                    applicant_name=submitted.get("actorName", ""), amount=submitted.get("amount"), can_review=can_review,
                    decided_at=decided.get("at"), reviewed_by=decided.get("actorId"), reviewed_by_me=reviewed_by_me,
                    reviewer_name=decided.get("actorName", ""), note=(decision or submitted).get("reason", ""),
                    summary=" · ".join(filter(None, (contract.contract_no, contract.customer_name))),
                )


def _duplicate_rows(request, actor):
    if opportunity_board._access(request) is not None:
        return
    rows = CrmOpportunityDuplicateReview.objects.select_related("draft").only(
        "draft__created_by", "draft__deleted_at", "draft__promoted_at", "draft__stage", "owner_user_id",
        "approver_user_ids", "status", "snapshot", "created_at", "decided_at", "deadline_at", "superseded_at",
        "reviewer_user_id", "note",
    )
    pending = rows.filter(status="pending", draft__deleted_at__isnull=True, draft__promoted_at__isnull=True,
                          superseded_at__isnull=True, deadline_at__gt=timezone.now())
    candidates = pending.filter(views._json_list_intersects_query(pending, "approver_user_ids", {actor}))
    rows = rows.filter(Q(draft__created_by=actor) | Q(reviewer_user_id=actor) | Q(pk__in=candidates.values("pk")))
    for item in rows.iterator(chunk_size=200):
        applicant = item.draft.created_by
        status = opportunity_board._request_status(item)
        can_review = status == "pending" and not item.draft.promoted_at and opportunity_board._can_review(request, item)
        if applicant != actor and item.reviewer_user_id != actor and not can_review:
            continue
        snapshot = item.snapshot
        yield _row(
            {"kind": "duplicate", "id": item.draft_id, "requestId": item.pk, "draftId": item.draft_id},
            "opportunity-duplicate",
            "补录历史合同重复确认" if item.draft.stage == opportunity_board.HISTORICAL_STAGE else "重复商机确认",
            snapshot.get("name", ""), status, item.created_at, applicant, actor,
            can_review=can_review, decided_at=item.decided_at, reviewed_by=item.reviewer_user_id,
            note=item.note, summary=snapshot.get("customerName", ""),
        )


def _borrowing_rows(request, actor):
    try:
        scope = BorrowingScope(request)
    except BorrowingError:
        return
    rows = CrmBorrowingApplication.objects.select_related("order").filter(
        Q(order__owner_user_id=actor) | Q(reviewer_user_id=actor) | Q(status="pending", order__status="open"),
    ).only(
        "order__status", "order__owner_user_id", "order__title", "order__no", "order__customer",
        "status", "type", "amount", "created_at", "decided_at", "reviewer_user_id", "note",
    )
    if not scope.context["is_admin"]:
        rows = rows.filter(order__owner_user_id__in=scope.visible_owners)
    for item in rows.iterator(chunk_size=200):
        order = item.order
        can_review = item.status == "pending" and order.status == "open" and scope.reviews(order.owner_user_id)
        if order.owner_user_id != actor and item.reviewer_user_id != actor and not can_review:
            continue
        is_extension = item.type == "extension"
        decided = item.status in {"approved", "rejected"}
        yield _row(
            {"kind": "borrowing", "id": order.pk, "requestId": item.pk, "orderId": order.pk},
            "borrow-extension" if is_extension else "borrow-writeoff", "借用延期" if is_extension else "借用个人冲销",
            order.title or order.no, item.status, item.created_at, order.owner_user_id, actor,
            amount=item.amount, can_review=can_review, decided_at=item.decided_at,
            reviewed_by=item.reviewer_user_id if decided else "", note=item.note,
            summary=" · ".join(filter(None, (order.no, order.customer))),
        )


def _special_price_rows(actor):
    for item in special_price_approval_requests(actor).iterator(chunk_size=200):
        decision = item.decisions[-1] if item.decisions else {}
        yield _row(
            {"kind": "special-price", "id": item.opportunity_id, "opportunityId": item.opportunity_id,
             "requestId": str(item.pk)}, "special-price", "特价申请", item.opportunity_name,
            item.status, item.created_at, item.applicant_id, actor, applicant_name=item.applicant_name,
            amount=sum(line["requested"] for line in item.items) / 100,
            can_review=item.next_reviewer_id == actor and item.status == "pending", reviewed_by=decision.get("actor", ""),
            reviewed_by_me=actor in item.reviewed_by, reviewer_name=decision.get("name", ""),
            decided_at=decision.get("time"), note=decision.get("note", item.note), summary=item.solution_name,
        )


@require_GET
def workbench_approvals(request):
    actor = views.get_request_permission_user_id(request)
    if not actor:
        return JsonResponse({"error": "请先登录"}, status=401)
    denied = views._ensure_crm_access(request)
    if denied is not None:
        return denied
    context = views._crm_request_context(request)
    if context["permission"] == views.CRM_PERMISSION_ATTENDANCE or views._context_is_solution_only(context):
        return JsonResponse({"error": "当前账号没有审批管理访问权限"}, status=403)

    rows = [
        *_contract_rows(request, actor), *_workbench_contract_rows(request, actor),
        *_duplicate_rows(request, actor), *_borrowing_rows(request, actor),
    ]
    if context["permission"] in SPECIAL_PRICE_ROLES:
        rows.extend(_special_price_rows(actor))
    if request.GET.get("summary") == "1":
        response = JsonResponse({"actorId": actor, "pendingCount": sum(item["canReview"] for item in rows)})
        response["Cache-Control"] = "private, no-store"
        return response
    name_ids = {item[key] for item in rows for key in ("applicantId", "reviewerId") if item[key]}
    names = dict(Employee.objects.filter(pk__in=name_ids).values_list("pk", "name"))
    for item in rows:
        item["applicantName"] = item["applicantName"] or names.get(item["applicantId"], "")
        item["reviewerName"] = item["reviewerName"] or names.get(item["reviewerId"], "")
    rows.sort(key=lambda item: item["id"])
    rows.sort(key=lambda item: item["submittedAt"], reverse=True)
    response = JsonResponse({"actorId": actor, "items": rows})
    response["Cache-Control"] = "private, no-store"
    return response
