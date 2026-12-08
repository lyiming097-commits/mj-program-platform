"""Retired local execution fixtures cannot create tasks after the ownership cutover."""
from django.core.management.base import CommandError


def issue(*args, **kwargs):
    raise CommandError('生产执行已迁移，请使用采购任务单与生产排程联调数据')


def dispatch(*args, **kwargs):
    raise CommandError('装配执行已迁移，请使用采购任务单与生产排程联调数据')
