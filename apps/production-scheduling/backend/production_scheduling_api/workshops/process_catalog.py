"""Database-owned process definitions; issued steps always retain their snapshot."""
from .process_models import ProcessDefinition
from ..shared.errors import require


def definitions():
    return {row.code: row for row in ProcessDefinition.objects.select_related('workshop').order_by('workshop__code', 'name', 'code')}


def options(*, catalog=None, include=(), workshop=None):
    catalog = definitions() if catalog is None else catalog
    return [{'code': row.code, 'name': row.name, 'workshopCode': row.workshop.code,
             'enabled': row.enabled, 'version': str(row.row_version), 'disabled': not row.enabled}
            for row in catalog.values() if (row.enabled or row.code in include)
            and (not workshop or row.workshop.code == workshop)]


def validate_codes(codes, *, catalog=None, assembly_only=False):
    catalog = definitions() if catalog is None else catalog
    for code in codes:
        row = catalog.get(code)
        require(row and row.enabled, '工序不存在或已停用，请进入工序目录核对', code='PROCESS_DEFINITION_UNAVAILABLE', status=409)
        require(not assembly_only or row.workshop.code == 'assembly', '装配任务仅可使用装配车间工序',
                code='ASSEMBLY_PROCESS_WORKSHOP_MISMATCH', status=409)
    return catalog
