from django.db import models


class PrototypeRequirement(models.Model):
    class Status(models.TextChoices):
        PROTOTYPE = "prototype", "原型阶段"
        DEVELOPED = "developed", "已开发"
        ABANDONED = "abandoned", "已放弃"

    name = models.CharField(max_length=200)
    customer = models.CharField(max_length=200, blank=True, default="")
    description = models.TextField(blank=True, default="")
    remarks = models.TextField(blank=True, default="")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PROTOTYPE)
    owner_user_id = models.CharField(max_length=64, blank=True, default="")
    owner_name_snapshot = models.CharField(max_length=255, blank=True, default="")
    revision = models.PositiveBigIntegerField(default=1)
    next_version = models.PositiveIntegerField(default=1)
    created_by = models.CharField(max_length=64)
    created_by_name = models.CharField(max_length=255, blank=True, default="")
    updated_by = models.CharField(max_length=64)
    updated_by_name = models.CharField(max_length=255, blank=True, default="")
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by_name = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-id"]
        indexes = [models.Index(fields=["deleted_at", "status"], name="proto_req_deleted_status")]


class PrototypeVersion(models.Model):
    requirement = models.ForeignKey(PrototypeRequirement, on_delete=models.PROTECT, related_name="versions")
    number = models.PositiveIntegerField()
    change_notes = models.TextField(blank=True, default="")
    created_by = models.CharField(max_length=64)
    created_by_name = models.CharField(max_length=255, blank=True, default="")
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by_name = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-number"]
        constraints = [models.UniqueConstraint(fields=["requirement", "number"], name="proto_unique_version")]


class PrototypeAttachment(models.Model):
    class Category(models.TextChoices):
        PROTOTYPE = "prototype", "原型附件"
        OTHER = "other", "其他附件"
        ARCHITECTURE = "architecture", "架构图"

    version = models.ForeignKey(PrototypeVersion, on_delete=models.PROTECT, related_name="attachments")
    category = models.CharField(max_length=16, choices=Category.choices)
    name = models.CharField(max_length=255)
    size = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    # Files share the App's persistent PostgreSQL volume and database backups.
    # Architecture images can be replaced by deleting the old attachment and adding a new one.
    content = models.BinaryField(editable=False)

    class Meta:
        ordering = ["id"]


class PrototypeActivity(models.Model):
    requirement = models.ForeignKey(PrototypeRequirement, on_delete=models.PROTECT, related_name="activities")
    action = models.CharField(max_length=32)
    actor_user_id = models.CharField(max_length=64)
    actor_name = models.CharField(max_length=255, blank=True, default="")
    operator_user_id = models.CharField(max_length=64, blank=True, default="")
    operator_name = models.CharField(max_length=255, blank=True, default="")
    details = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
