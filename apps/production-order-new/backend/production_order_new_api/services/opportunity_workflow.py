from ..models import OpportunityWorkflow, OpportunityWorkflowEvent


STAGE_LABELS = dict(OpportunityWorkflow.STAGES)
LEGACY_STAGE_LABELS = {"contracts": "合同登记", "pending_review": "待审", "ordering": "下单"}
STAGE_ORDER = [value for value, _ in OpportunityWorkflow.STAGES]


def allowed_transitions(stage, preorder_used=False):
    if stage == "unconfirmed":
        return {"opportunity_confirmed"}
    index = STAGE_ORDER.index(stage)
    allowed = {stage}
    if stage == "opportunity_confirmed":
        allowed.add("preorder")
        allowed.add("formal_order")
    elif index < len(STAGE_ORDER) - 1:
        allowed.add(STAGE_ORDER[index + 1])
    if stage == "formal_order":
        allowed.add("preorder" if preorder_used else "opportunity_confirmed")
    elif index > 0:
        allowed.add(STAGE_ORDER[index - 1])
    return allowed


def record_stage(workflow, stage, audit, effective_user_id):
    previous = workflow.stage
    workflow.stage = stage
    workflow.updated_by_id = audit["actor_id"]
    workflow.updated_by_name = audit["actor_name"]
    workflow.save(update_fields=["stage", "updated_by_id", "updated_by_name", "updated_at"])
    if previous != stage:
        OpportunityWorkflowEvent.objects.create(
            workflow=workflow, from_stage=previous, to_stage=stage,
            actor_id=audit["actor_id"], actor_name=audit["actor_name"], effective_user_id=effective_user_id,
        )
