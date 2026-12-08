"""Normalize retired warning states while preserving operational locks and seals."""
from django.db.models import Case, CharField, F, Value, When


def normalize_status(status):
    return '正常' if status == '低于安全线' else status


def with_display_status(query):
    return query.annotate(display_status=Case(
        When(status='低于安全线', then=Value('正常')),
        default=F('status'), output_field=CharField()))
