from django.db import models
from django.db.models import Q
from ..shared.models import LedgerRecord, ref


class ReminderTask(LedgerRecord):
    number = models.CharField(max_length=100)
    task = ref("ProcurementTask", null=True, related_name="reminders")
    purchase_order = ref("PurchaseOrder", null=True, related_name="reminders")
    node_key = models.CharField(max_length=64)
    sender_user_id = models.CharField(max_length=64)
    sender_name = models.CharField(max_length=255)
    recipient_user_id = models.CharField(max_length=64)
    recipient_name = models.CharField(max_length=255)
    content = models.TextField(blank=True, default="")
    due_date = models.DateField(null=True)
    status = models.CharField(max_length=16, default="open", choices=[("open", "未办结"), ("done", "已办结")])
    completed_at = models.DateTimeField(null=True)
    completed_by_user_id = models.CharField(max_length=64, blank=True, default="")
    completed_by_name = models.CharField(max_length=255, blank=True, default="")
    completion_note = models.TextField(blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "reminder_tasks"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=["ledger", "number"], name="reminder_number_unique"),
            models.CheckConstraint(condition=(Q(task__isnull=False, purchase_order__isnull=True) | Q(task__isnull=True, purchase_order__isnull=False)), name="reminder_target_exactly_one"),
            models.CheckConstraint(condition=Q(status__in=["open", "done"]), name="reminder_valid_status"),
        ]
        indexes = [
            models.Index(fields=["ledger", "recipient_user_id", "status"], name="reminder_recipient_status"),
            models.Index(fields=["ledger", "sender_user_id", "status"], name="reminder_sender_status"),
        ]


class ReminderCommand(LedgerRecord):
    operation_id = models.UUIDField()
    signature = models.CharField(max_length=64)
    reminder = ref("ReminderTask")

    class Meta(LedgerRecord.Meta):
        db_table = "reminder_commands"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=["ledger", "operation_id"], name="reminder_command_operation_unique"),
        ]
