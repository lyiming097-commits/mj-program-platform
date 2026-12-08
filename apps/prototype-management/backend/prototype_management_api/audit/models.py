from django.db import models


class AuditLog(models.Model):
    object_type = models.CharField(max_length=64)
    object_id = models.CharField(max_length=64)
    object_label_snapshot = models.CharField(max_length=255, blank=True, default="")
    action = models.CharField(max_length=32)
    summary = models.CharField(max_length=255, blank=True, default="")
    subject_user_id = models.CharField(max_length=64, blank=True, default="")
    subject_name_snapshot = models.CharField(max_length=128, blank=True, default="")
    actor_user_id = models.CharField(max_length=64, blank=True, default="")
    actor_name_snapshot = models.CharField(max_length=128, blank=True, default="")
    before_values = models.JSONField(default=dict, blank=True)
    after_values = models.JSONField(default=dict, blank=True)
    detail_version = models.PositiveSmallIntegerField(default=0)
    request_id = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "prototype_management_api"
        db_table = "prototype_sw_audit_logs"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["-created_at", "-id"], name="idx_ps_audit_time_id"),
            models.Index(fields=["object_type", "object_id", "created_at"], name="idx_ps_audit_object_time"),
            models.Index(fields=["subject_user_id", "created_at"], name="idx_ps_audit_subject_time"),
            models.Index(fields=["actor_user_id", "created_at"], name="idx_ps_audit_actor_time"),
            models.Index(fields=["action"], name="idx_ps_audit_action"),
        ]


__all__ = ["AuditLog"]
