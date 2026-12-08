"""Local display metadata, applied only after CRM has authorized the records."""
from django.db.models import Count

from ..models import ContractRegister, OpportunityWorkflow
from .opportunity_workflow import STAGE_LABELS
from .order_execution import order_stage


def annotate_contract_bindings(items):
    ids = list({str(item.get("id") or "") for item in items if isinstance(item, dict)} - {""})
    counts = {}
    workflows = {}
    order_links = {}
    for offset in range(0, len(ids), 500):
        counts.update({row["crm_opportunity_id"]: row["count"] for row in (
            ContractRegister.objects.filter(deleted_at__isnull=True, crm_opportunity_id__in=ids[offset:offset + 500])
            .order_by().values("crm_opportunity_id").annotate(count=Count("id"))
        )})
        workflows.update({flow.crm_opportunity_id: order_stage(flow.order) if flow.order_id else flow.stage for flow in OpportunityWorkflow.objects.select_related("order").filter(crm_opportunity_id__in=ids[offset:offset + 500])})
        order_links.update({flow.crm_opportunity_id: bool(flow.order_id) for flow in OpportunityWorkflow.objects.filter(crm_opportunity_id__in=ids[offset:offset + 500])})
    # Expose only the binding count to authorized opportunity viewers. Contract
    # contents and files continue to require the contract ledger's object ACL.
    for item in items:
        if isinstance(item, dict):
            item["localContractCount"] = counts.get(str(item.get("id") or ""), 0)
            item["localWorkflowStage"] = workflows.get(str(item.get("id") or ""), "")
            item["localOrderLinked"] = order_links.get(str(item.get("id") or ""), False)
    return items


def display_stage(item):
    if item.get("localWorkflowStage") in {"completed", "cancelled"}:
        return {"completed": "已结单", "cancelled": "已取消"}[item["localWorkflowStage"]]
    if item.get("localWorkflowStage") in STAGE_LABELS:
        return STAGE_LABELS[item["localWorkflowStage"]]
    return "失败/放弃" if item.get("status") == "失败/放弃" or item.get("stage") == "失败/放弃" else item.get("stage") or "在跟线索"
