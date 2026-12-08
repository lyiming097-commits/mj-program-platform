"""Keep converted counterparts out of every ordinary requirement lookup."""
from django.db import models

from ..shared.exceptions import DomainError


class ActiveRequirementManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(transferred_at__isnull=True)


def lock_active_requirement(item):
    locked = type(item).objects.select_for_update().filter(pk=item.pk, deleted_at__isnull=True).first()
    if locked is None:
        raise DomainError("需求已转换或删除，请刷新后重试", code="REQUIREMENT_NO_LONGER_ACTIVE", status_code=409)
    return locked
