from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import JsonResponse

from ..models import ContractRegister, OpportunityWorkflow, SalesOrderRecord
from ..services import DomainError
from ..services.opportunity_workflow import LEGACY_STAGE_LABELS, STAGE_LABELS, record_stage
from ..services.order_execution import order_link, order_stage, sync_contract_total
from .common import actor, api_endpoint, body
from .contract_register import access, available_orders, visible_records
from .opportunity_contracts import verify_opportunity


def can_manage(workflow, user_id, roles):
    return "manager" in roles or (bool(roles.intersection({"sales", "handler"})) and (workflow is None or workflow.owner_user_id == user_id))


def serialize(workflow, count, signed_count, user_id, roles):
    order = workflow.order if workflow and workflow.order_id else None
    stage = order_stage(order) if order else (workflow.stage if workflow else "")
    labels = {**LEGACY_STAGE_LABELS, **STAGE_LABELS, "completed": "已结单", "cancelled": "已取消"}
    can_view_order = bool(order and available_orders(user_id, roles).filter(pk=order.pk).exists())
    return {
        "stage": stage, "stageLabel": labels.get(stage, "未确认"),
        "bindingCount": count, "signedContractCount": signed_count,
        "updatedAt": workflow.updated_at.isoformat() if workflow else "",
        "ownerName": workflow.owner_name if workflow else "",
        "canManage": can_manage(workflow, user_id, roles),
        "order": order_link(order) if can_view_order else None,
        "orderLinked": bool(order), "orderCentric": True,
        "history": [{"id": event.pk, "fromStage": labels.get(event.from_stage, event.from_stage), "toStage": labels.get(event.to_stage, event.to_stage), "actorName": event.actor_name, "createdAt": event.created_at.isoformat()} for event in workflow.events.all()[:50]] if workflow else [],
    }


def response_item(workflow, opportunity_id, user_id, roles):
    records = ContractRegister.objects.filter(crm_opportunity_id=opportunity_id, deleted_at__isnull=True)
    signed = visible_records(user_id, roles).filter(crm_opportunity_id=opportunity_id, status__in={"signed", "executing", "completed"}, contract_type__in={"sales", "service"})
    return serialize(workflow, records.count(), signed.count(), user_id, roles)


@api_endpoint(["GET", "PUT"])
def opportunity_workflow(request, opportunity_id):
    user_id, roles = access(request)
    opportunity = verify_opportunity(request, opportunity_id)
    if request.method == "GET":
        workflow = OpportunityWorkflow.objects.select_related("order").filter(crm_opportunity_id=opportunity_id).first()
        return JsonResponse({"ok": True, "item": response_item(workflow, opportunity_id, user_id, roles)})
    if not roles.intersection({"sales", "handler", "manager"}):
        raise DomainError("当前身份仅可查看商机进度", status=403, code="WORKFLOW_READ_ONLY")
    payload = body(request)
    action = payload.get("action", "")
    try:
        selected_order_id = forms.UUIDField(required=False).clean(payload.get("orderId"))
    except ValidationError:
        raise DomainError("请选择有效订单", code="INVALID_ORDER_ID")
    if action == "bind_order" and not selected_order_id:
        raise DomainError("请选择要关联的订单", code="ORDER_REQUIRED")
    stage = payload.get("stage")
    if action not in {"create_order", "bind_order"} and stage not in {"opportunity_confirmed", "preorder", "formal_order"}:
        raise DomainError("请在订单中分别办理生产、发货、开票和收款，不再手动推进商机履约阶段", code="ORDER_EXECUTION_REQUIRED")
    with transaction.atomic():
        workflow, created = OpportunityWorkflow.objects.get_or_create(crm_opportunity_id=opportunity_id, defaults={
            "owner_user_id": user_id, "owner_name": str(getattr(request, "auth_user_name", "") or user_id)[:128],
            "created_by_id": actor(request)["actor_id"], "created_by_name": actor(request)["actor_name"],
        })
        workflow = OpportunityWorkflow.objects.select_for_update().get(pk=workflow.pk)
        if not can_manage(workflow, user_id, roles):
            raise DomainError("只有流程发起人或管理者可以创建或关联订单", status=403, code="WORKFLOW_FORBIDDEN")
        # Repeated conversion returns the same order, including stale retries.
        if workflow.order_id and action in {"create_order", "bind_order"}:
            if selected_order_id and workflow.order_id != selected_order_id:
                raise DomainError("商机已经绑定订单，不能覆盖原订单", status=409, code="OPPORTUNITY_ALREADY_ORDERED")
            return JsonResponse({"ok": True, "item": response_item(workflow, opportunity_id, user_id, roles)})
        if payload.get("updatedAt", "") != ("" if created else workflow.updated_at.isoformat()):
            raise DomainError("商机进度已更新，请重新读取后核对", status=409, code="WORKFLOW_CONFLICT")
        if created and stage == "formal_order":
            raise DomainError("请先确认成单生成订单", code="ORDER_CONFIRMATION_REQUIRED")
        order = SalesOrderRecord.objects.select_for_update().filter(crm_opportunity_id=opportunity_id, deleted_at__isnull=True).first()
        if selected_order_id:
            candidate = available_orders(user_id, roles).filter(pk=selected_order_id).first()
            if not candidate:
                raise DomainError("订单不存在或无权关联", status=404, code="ORDER_NOT_FOUND")
            if order and candidate.pk != order.pk:
                raise DomainError("商机已有关联订单，请打开原订单", status=409, code="OPPORTUNITY_ALREADY_ORDERED")
            order = SalesOrderRecord.objects.select_for_update().get(pk=candidate.pk)
            if order.crm_opportunity_id and order.crm_opportunity_id != opportunity_id:
                raise DomainError("订单已经关联其他商机", status=409, code="ORDER_ALREADY_BOUND")
        if order and not available_orders(user_id, roles).filter(pk=order.pk).exists():
            raise DomainError("该商机已有订单，当前账号无权关联，请联系订单负责人", status=403, code="ORDER_FORBIDDEN")
        if order and order.lifecycle in {"completed", "cancelled"}:
            raise DomainError("请先重新打开订单后关联商机", status=409, code="ORDER_CLOSED")
        if order and order.locked_at and order.crm_opportunity_id != opportunity_id:
            raise DomainError("订单已核验，不能更换商机来源", status=409, code="ORDER_REVIEW_LOCKED")
        if not order:
            audit = actor(request)
            order = SalesOrderRecord.objects.create(
                project_name=str(opportunity.get("name") or "")[:255],
                crm_opportunity_id=opportunity_id, crm_opportunity_snapshot=opportunity,
                crm_customer_id=str(opportunity.get("customerId") or "")[:128],
                customer_name=str(opportunity.get("customerName") or "")[:255],
                owner_user_id=user_id, owner_name=str(getattr(request, "auth_user_name", "") or user_id),
                business_user_id=user_id, business_user_name=str(getattr(request, "auth_user_name", "") or user_id),
                created_by_id=audit["actor_id"], created_by_name=audit["actor_name"],
                updated_by_id=audit["actor_id"], updated_by_name=audit["actor_name"], contract_register_mode=True,
            )
        elif not order.locked_at:
            order.crm_opportunity_id = opportunity_id
            order.crm_opportunity_snapshot = opportunity
            order.save(update_fields=["crm_opportunity_id", "crm_opportunity_snapshot", "updated_at"])
        # Only contracts the effective user may edit are adopted automatically.
        contracts = ContractRegister.objects.filter(crm_opportunity_id=opportunity_id, deleted_at__isnull=True, order__isnull=True)
        if "manager" not in roles:
            contracts = contracts.filter(owner_user_id=user_id)
        adopted = list(contracts.select_for_update().order_by("pk"))
        for contract in adopted:
            contract.order = order
            contract.save(update_fields=["order", "updated_at"])
        if adopted:
            order.contract_register_mode = True
            order.save(update_fields=["contract_register_mode", "updated_at"])
        sync_contract_total(order)
        workflow.order = order
        workflow.save(update_fields=["order", "updated_at"])
        if stage == "formal_order":
            from .order_execution import change_execution
            change_execution(order, request, "confirm", {})
        record_stage(workflow, "formal_order" if order.lifecycle == "confirmed" else "preorder", actor(request), user_id)
        return JsonResponse({"ok": True, "item": response_item(workflow, opportunity_id, user_id, roles)})
