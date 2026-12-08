from django.db import models
from ..shared.models import LedgerRecord, ref


class Attachment(LedgerRecord):
    storage_key = models.CharField(max_length=255, unique=True)
    filename = models.CharField(max_length=255)
    size = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    content_type = models.CharField(max_length=160, default="application/octet-stream")

    class Meta(LedgerRecord.Meta):
        db_table = "attachments"


class AttachmentLink(LedgerRecord):
    attachment = ref("Attachment", related_name="links")
    object_type = models.CharField(max_length=32)
    object_id = models.UUIDField()

    class Meta(LedgerRecord.Meta):
        db_table = "attachment_links"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["attachment", "object_type", "object_id"],
                name="attachment_link_unique",
            )
        ]
