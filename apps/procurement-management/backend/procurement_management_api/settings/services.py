"""Versioned writes; reads and business consumers use resolver.py."""
from copy import deepcopy
from django.db import transaction
from ..audit.services import log
from ..shared.errors import require
from .models import GlobalProcurementSettings
from .resolver import resolve, invalidate_read_cache
from .validation import normalize_global


def _version(actual, expected):
    require(str(actual) == str(expected), "采购设置已被其他人修改，请重新加载后核对",
            code="SETTINGS_REVISION_CONFLICT", status=409)


def _lock_global():
    from ..models import AppConfigurationRevision
    AppConfigurationRevision.objects.select_for_update().get_or_create(key="procurement-global-settings")
    return GlobalProcurementSettings.objects.select_for_update().filter(key="global").first()


@transaction.atomic
def save_global(ctx, payload):
    row = _lock_global()
    _version(row.row_version if row else 0, payload["expectedVersion"])
    before = deepcopy(row.data) if row else {}
    data = normalize_global(payload["data"], ctx=ctx, previous=before)
    from .material_reassignment import apply as reassign
    reassign(ctx, before, data, payload.get('materialReassignment', {}), row.row_version if row else 0)
    if row is None:
        row = GlobalProcurementSettings(created_by_user_id=ctx.user_id)
    else:
        row.row_version += 1
    row.data, row.updated_by_user_id = data, ctx.user_id
    row.save()
    invalidate_read_cache()
    log(ctx, row, "update", {"scope": "global", "before": before, "after": data,
                            "groups": [key for key in data if data.get(key) != before.get(key)]})
    return resolve()
