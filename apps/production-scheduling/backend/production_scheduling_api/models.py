from django.db import models


class AppPermissionRule(models.Model):
    PERMISSION_ADMIN = "admin"
    SCOPE_DEPARTMENT = "department"
    SCOPE_DEPARTMENT_WITH_SUB = "departmentSub"
    SCOPE_EMPLOYEE = "employee"
    SCOPE_EXCLUDED_EMPLOYEE = "excludedEmployee"

    PERMISSION_CHOICES = [
        (PERMISSION_ADMIN, "管理员权限"),
    ]
    SCOPE_CHOICES = [
        (SCOPE_DEPARTMENT, "部门"),
        (SCOPE_DEPARTMENT_WITH_SUB, "部门及下级"),
        (SCOPE_EMPLOYEE, "成员"),
        (SCOPE_EXCLUDED_EMPLOYEE, "排除成员"),
    ]

    permission = models.CharField(max_length=16, choices=PERMISSION_CHOICES)
    scope_type = models.CharField(max_length=16, choices=SCOPE_CHOICES)
    target_id = models.CharField(max_length=64)
    target_name = models.CharField(max_length=255, blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    created_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "app_permission_rules"
        ordering = ["permission", "scope_type", "sort_order", "target_name", "target_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["permission", "scope_type", "target_id"],
                name="uniq_app_perm_rule",
            ),
        ]
        indexes = [
            models.Index(fields=["permission", "scope_type"], name="idx_app_perm_scope"),
        ]


class AppConfigurationRevision(models.Model):
    key = models.CharField(max_length=64, unique=True)
    revision = models.PositiveBigIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "app_configuration_revisions"
        ordering = ["key"]


class UserPreferences(models.Model):
    user_id = models.CharField(max_length=64, unique=True)
    value = models.JSONField(default=dict)
    revision = models.PositiveBigIntegerField(default=1)
    class Meta:
        db_table = 'user_preferences'

from .catalogs.models import *  # noqa: F401,F403,E402

from .tasks.models import *  # noqa: F401,F403,E402

from .bom.models import *  # noqa: F401,F403,E402

from .production.models import *  # noqa: F401,F403,E402

from .workshops.models import *  # noqa: F401,F403,E402

from .workshops.process_models import *  # noqa: F401,F403,E402

from .workshops.feeding_models import *  # noqa: F401,F403,E402

from .workshops.production_sheets.models import *  # noqa: F401,F403,E402

from .workshops.aps.models import *  # noqa: F401,F403,E402

from .assembly.models import *  # noqa: F401,F403,E402

from .warehouse.models import *  # noqa: F401,F403,E402

from .warehouse_sync.reservations.models import *  # noqa: F401,F403,E402

from .attachments.models import *  # noqa: F401,F403,E402

from .audit.models import *  # noqa: F401,F403,E402

from .production_bridge.models import *  # noqa: F401,F403
from .task_handoff.models import *  # noqa: F401,F403
from .process_materials.models import *  # noqa: F401,F403
from .master_tasks.models import *  # noqa: F401,F403
