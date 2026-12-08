"""Durable merge provenance; commercial lines retain their original identities."""
from django.db import models
from ..shared.models import LedgerRecord, ref


class PurchaseMergeCommand(LedgerRecord):
    operation_id = models.UUIDField()
    signature = models.CharField(max_length=128)
    result = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = "purchase_merge_commands"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=["ledger", "operation_id"], name="purchase_merge_operation_unique"),
        ]


class PurchaseMergeSource(LedgerRecord):
    command = ref("PurchaseMergeCommand", related_name="sources")
    source = models.OneToOneField("PurchaseOrder", on_delete=models.PROTECT, related_name="merge_source")
    target = ref("PurchaseOrder", related_name="merge_sources")
    snapshot = models.JSONField()
    tasks = models.ManyToManyField("ProcurementTask", related_name="historical_purchase_merges")

    class Meta(LedgerRecord.Meta):
        db_table = "purchase_merge_sources"
        constraints = LedgerRecord.Meta.constraints + [
            models.CheckConstraint(condition=~models.Q(source=models.F("target")), name="purchase_merge_distinct_orders"),
        ]
