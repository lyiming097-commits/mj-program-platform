"""Historical migration callable: keep its definition and import path stable."""
from django.utils import timezone


def current_development_year() -> int:
    return timezone.localdate().year
