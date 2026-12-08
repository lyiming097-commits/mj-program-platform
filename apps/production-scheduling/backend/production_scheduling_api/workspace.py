"""One production workspace; Ledger is an internal compatibility foreign key only.

Only the migration creates this row. Queries must never create a new scope or
let a URL/user preference select one. Keep existing document ownership checks.
"""
from .catalogs.models import Ledger
from .shared.errors import require

WORKSPACE_CODE = '__production_workspace__'


def workspace():
    row = Ledger.objects.filter(code=WORKSPACE_CODE, enabled=True).first()
    require(row, '生产排程统一工作区尚未就绪，请完成数据库迁移', code='WORKSPACE_NOT_READY', status=503)
    return row


def workspace_id():
    return workspace().pk
