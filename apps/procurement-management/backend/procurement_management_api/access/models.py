from django.db import models
from ..shared.models import Record

ROLES = ["supervisor", "purchaser", "finance"]
SCOPES = ["employee", "department", "departmentSub", "excludedEmployee"]


class BusinessRoleRule(Record):
    role = models.CharField(max_length=16, choices=[(x, x) for x in ROLES])
    scope_type = models.CharField(max_length=16, choices=[(x, x) for x in SCOPES])
    target_id = models.CharField(max_length=64)
    target_name = models.CharField(max_length=255)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta(Record.Meta):
        db_table = "business_role_rules"
        constraints = [
            models.UniqueConstraint(
                fields=["role", "scope_type", "target_id"],
                name="business_role_scope_unique",
            )
        ]
