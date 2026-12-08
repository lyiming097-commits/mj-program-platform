"""Retired local execution fixture; use the two-App HTTP handoff harness."""
from django.core.management.base import CommandError

def assemble(*args, **kwargs):
    raise CommandError("生产执行已迁移，请使用两端任务单联调数据，不再生成采购本地装配事实")
