"""Append-only deliverable versions referencing the existing private files."""
from django.db import models
from .models import AuditedModel

CATEGORIES = ("需求文件", "方案清单", "布局CAD/PDF", "效果图设计方案", "施工图", "强弱电图", "家具清单", "主材清单", "灯具清单", "线材清单")


class PresalesDeliverable(AuditedModel):
    project = models.ForeignKey("ServiceProject", on_delete=models.PROTECT, related_name="deliverables")
    category = models.CharField(max_length=32, choices=[(x, x) for x in CATEGORIES])
    name = models.CharField(max_length=200)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        db_table = "presales_deliverables"


class PresalesDeliverableVersion(AuditedModel):
    item = models.ForeignKey(PresalesDeliverable, on_delete=models.PROTECT, related_name="versions")
    number = models.PositiveIntegerField()
    name_snapshot = models.CharField(max_length=200)
    source_task = models.ForeignKey("PresalesTask", null=True, blank=True, on_delete=models.PROTECT)
    source_node = models.ForeignKey("ProjectNode", null=True, blank=True, on_delete=models.PROTECT)
    round_id = models.CharField(max_length=80, blank=True, default="")
    source_revision = models.CharField(max_length=80)
    state = models.CharField(max_length=16, default="prepared", choices=[("prepared", "待提交"), ("submitted", "已提交"), ("effective", "已生效"), ("classified", "历史归类")])
    evidence = models.JSONField(default=dict, blank=True)
    effective_at = models.DateTimeField(null=True, blank=True)
    request_key = models.CharField(max_length=80)
    request_payload = models.JSONField(default=dict)
    submitter_name = models.CharField(max_length=128, blank=True)

    def save(self, *args, **kwargs):
        if self.pk:
            frozen = ["item_id", "number", "name_snapshot", "source_task_id", "source_node_id", "round_id", "source_revision", "created_by", "created_actor_id", "request_key", "request_payload", "submitter_name"]
            old = type(self).objects.filter(pk=self.pk).values(*frozen).first()
            if old and any(getattr(self, key) != old[key] for key in frozen):
                from django.core.exceptions import ValidationError
                raise ValidationError("成果版本内容不可修改，请新增版本")
        return super().save(*args, **kwargs)

    class Meta:
        db_table = "presales_deliverable_versions"
        ordering = ["-number"]
        constraints = [models.UniqueConstraint(fields=["item", "number"], name="unique_pdv_number"),
                       models.UniqueConstraint(fields=["created_by", "request_key"], name="unique_pdv_request")]


class PresalesDeliverableFile(models.Model):
    version = models.ForeignKey(PresalesDeliverableVersion, on_delete=models.PROTECT, related_name="files")
    attachment = models.ForeignKey("PrivateAttachment", on_delete=models.PROTECT, related_name="deliverable_files")

    class Meta:
        db_table = "presales_deliverable_files"
        constraints = [models.UniqueConstraint(fields=["version", "attachment"], name="unique_pdv_file")]
