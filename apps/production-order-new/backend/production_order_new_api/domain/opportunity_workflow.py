import uuid

from django.db import models

from .sales_records import SalesRecordAuditFields


OPPORTUNITY_WORKFLOW_STAGES = [
    ("unconfirmed", "未确认"),
    ("opportunity_confirmed", "成单确认"),
    ("preorder", "预订单"),
    ("formal_order", "正式订单"),
    ("design_preparation", "图纸与环境准备"),
    ("production", "正式生产"),
    ("shipment", "发货"),
    ("collection", "回款结算"),
    ("archived", "已归档"),
]


class OpportunityWorkflow(SalesRecordAuditFields):
    """Execution tracking attached to a CRM ID; never a second opportunity."""

    STAGES = OPPORTUNITY_WORKFLOW_STAGES
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    crm_opportunity_id = models.CharField(max_length=128, unique=True)
    order = models.OneToOneField("SalesOrderRecord", null=True, blank=True, on_delete=models.PROTECT, related_name="opportunity_workflow")
    stage = models.CharField(max_length=24, choices=STAGES, default="unconfirmed")
    owner_user_id = models.CharField(max_length=64)
    owner_name = models.CharField(max_length=128)

    class Meta:
        db_table = "production_opportunity_workflow"
        constraints = [models.CheckConstraint(condition=models.Q(stage__in=[value for value, _ in OPPORTUNITY_WORKFLOW_STAGES]), name="chk_opportunity_workflow_stage")]


class OpportunityWorkflowEvent(models.Model):
    workflow = models.ForeignKey(OpportunityWorkflow, on_delete=models.PROTECT, related_name="events")
    from_stage = models.CharField(max_length=24)
    to_stage = models.CharField(max_length=24)
    actor_id = models.CharField(max_length=64)
    actor_name = models.CharField(max_length=128)
    effective_user_id = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "production_opportunity_workflow_event"
        ordering = ["-created_at", "-id"]
