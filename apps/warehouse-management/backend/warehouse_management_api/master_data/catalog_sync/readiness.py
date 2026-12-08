from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Q
from django.db import connection
from ...application.errors import DomainError


def usable_condition(prefix=''):
    return Q(**{prefix+'status': '启用', prefix+'catalog_binding__status': 'ready',
                prefix+'unit__regex': r'\S'})


def blocked_reason(material):
    try:
        binding = material.catalog_binding
    except ObjectDoesNotExist:
        return '物料尚未关联产品档案，请先核对来源'
    if binding.status == 'blocked':
        return binding.error_message or '产品档案物料同步存在冲突，请先核对'
    if material.status != '启用' or binding.status != 'ready':
        return '产品档案物料已废弃或尚未同步完成'
    if not material.unit.strip():
        return '物料单位未填写，请先在产品档案补齐'
    return ''


def require_usable(material):
    if connection.in_atomic_block:
        from ..categories.numbering import lock_catalog
        from ..models import Material
        lock_catalog()
        current = Material.objects.select_for_update(of=("self",)).select_related('catalog_binding').get(pk=material.pk)
        # Refresh the caller as well: later unit snapshots must use this locked identity.
        for field in ('code', 'name', 'specification', 'unit', 'status'):
            setattr(material, field, getattr(current, field))
        material = current
    reason = blocked_reason(material)
    if reason:
        raise DomainError(reason, code='MATERIAL_NOT_READY', status_code=409)
