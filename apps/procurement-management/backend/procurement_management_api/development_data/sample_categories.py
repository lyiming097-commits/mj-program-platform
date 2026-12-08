"""Explicit simulated categories for development datasets, never production sync."""
from django.conf import settings
from django.core.management.base import CommandError


def sample_category_id(series_id):
    return 8_000_000_000_000 + series_id.int % 1_000_000_000_000


def sample_category_rule(series, user_id):
    if not settings.DEBUG:
        raise CommandError("模拟分类只能在 DEBUG 开发环境配置")
    if not series.source_category_id:
        series.source_category_id = sample_category_id(series.pk)
        series.source_category_level = 3
        series.save(update_fields=["source_category_id", "source_category_level"])
    return {"categoryId": series.source_category_id, "level": series.source_category_level, "userId": user_id}
