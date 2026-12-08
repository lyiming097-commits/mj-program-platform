"""Purchase intent is neither a purchase order nor a warehouse supply fact."""
from django.db import models
from django.db.models import F, Q
from ..shared.models import LedgerRecord, ref, stock_quantity


class PrePurchase(LedgerRecord):
    kind = models.CharField(max_length=16, choices=[("purchase", "普通采购"), ("outsource", "委外")], default="purchase", db_index=True)
    registration = ref("TaskPreparationRegistration", null=True, related_name="pre_purchases")
    task = ref("ProcurementTask", related_name="pre_purchases")
    task_product = ref("TaskProduct", related_name="pre_purchases")
    disposition = ref("MaterialDisposition", related_name="pre_purchases")
    item = ref("Item")
    split_key = models.CharField(max_length=255, blank=True, default="")
    source_key = models.CharField(max_length=64)
    source_path = models.CharField(max_length=1000, blank=True, default="")
    source_signature = models.CharField(max_length=64)
    bom_verification = models.JSONField(default=dict, blank=True)
    item_snapshot = models.JSONField(default=dict)
    task_quantity = stock_quantity(0)
    extra_quantity = stock_quantity(0)
    ordered_task_quantity = stock_quantity(0)
    ordered_extra_quantity = stock_quantity(0)
    required_date = models.DateField()
    handler_user_id = models.CharField(max_length=64)
    purchaser_user_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    purchasing_assignment_snapshot = models.JSONField(default=dict)
    note = models.TextField(blank=True, default="")
    status = models.CharField(max_length=16, default="active")

    class Meta(LedgerRecord.Meta):
        db_table = "pre_purchases"
        indexes = [models.Index(fields=["ledger", "status", "required_date"], name="pre_purchase_pending_idx")]
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=["disposition"], name="pre_purchase_disposition_unique"),
            models.UniqueConstraint(fields=["ledger", "task", "task_product", "disposition", "id"], name="pre_purchase_source_parent"),
            models.CheckConstraint(condition=Q(task_quantity__gte=0, extra_quantity__gte=0,
                ordered_task_quantity__gte=0, ordered_extra_quantity__gte=0,
                ordered_task_quantity__lte=F("task_quantity"), ordered_extra_quantity__lte=F("extra_quantity")), name="pre_purchase_balance_valid"),
            models.CheckConstraint(condition=Q(status__in=["active", "cancelled"]), name="pre_purchase_status_valid"),
            models.CheckConstraint(condition=Q(kind__in=["purchase", "outsource"]), name="pre_purchase_kind_valid"),
        ]


class PurchaseMakingCommand(LedgerRecord):
    operation_id = models.UUIDField(unique=True)
    signature = models.CharField(max_length=64)
    operation = models.CharField(max_length=24, default="make")
    result = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = "purchase_making_commands"
