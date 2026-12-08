"""Stable workshop identities. Only installation migrations create these rows."""
from contextlib import contextmanager
from django.db import transaction
from ..shared.errors import require
from ..catalogs.models import Ledger
from ..workspace import workspace_id
from .models import Workshop

NAMES = {'sheet': '钣金车间', 'wood': '木工车间', 'assembly': '装配车间', 'electronics': '电子车间'}


def require_workshops():
    rows = {row.code: row for row in Workshop.objects.filter(ledger_id=workspace_id())}
    require(set(NAMES) <= rows.keys(), '基础车间尚未就绪，请完成生产排程数据库升级',
            code='BASE_WORKSHOPS_NOT_READY', status=503)
    return rows


@contextmanager
def configuration_lock():
    from .aps.models import APSMutex
    with transaction.atomic():
        APSMutex.objects.select_for_update().get(key='shared')
        Ledger.objects.select_for_update().get(pk=workspace_id())
        yield
