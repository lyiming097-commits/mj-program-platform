from django.db import models
from ..shared.models import Record


class BusinessAction(Record):
    ledger_id = models.UUIDField(null=True)
    object_type = models.CharField(max_length=32)
    object_id = models.UUIDField(null=True)
    action = models.CharField(max_length=100)
    effective_user_id = models.CharField(max_length=64)
    actor_user_id = models.CharField(max_length=64)
    is_proxy = models.BooleanField(default=False)
    detail = models.JSONField(default=dict)

    class Meta(Record.Meta):
        db_table = "business_actions"
        indexes = [
            models.Index(
                fields=["object_type", "object_id"], name="business_action_object"
            )
        ]
