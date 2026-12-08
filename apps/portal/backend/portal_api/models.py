from django.db import models


class PortalModule(models.Model):
    STATUS_ACTIVE = "active"
    STATUS_PLANNED = "planned"
    STATUS_DISABLED = "disabled"
    module_id = models.SlugField(max_length=64, primary_key=True)
    label = models.CharField(max_length=100)
    description = models.CharField(max_length=255, blank=True, default="")
    icon = models.CharField(max_length=64, blank=True, default="PanelsTopLeft")
    path = models.CharField(max_length=255, blank=True, default="")
    status = models.CharField(max_length=16, default=STATUS_ACTIVE, db_index=True)
    sort_order = models.IntegerField(default=0, db_index=True)
    is_registered = models.BooleanField(default=False, db_index=True)
    manifest_revision = models.CharField(max_length=64, blank=True, default="", db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "portal_modules"
        ordering = ["sort_order", "module_id"]
