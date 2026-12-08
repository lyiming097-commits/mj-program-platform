"""Preview, validate and atomically clear only explicitly obsolete description columns."""
from collections import Counter

from django.conf import settings
from django.db import connection, transaction

from ...application.errors import DomainError
from .audit import digest, inventory_errors, preserved_facts, warehouse_models
from .policy import SPECS, conflict_reason, obsolete_values


def _plan():
    changes, skipped = [], []
    for model, profile, filters, header_links, line_links in SPECS:
        documents = model.objects.filter(**filters).select_related('company').prefetch_related('lines').order_by('pk')
        for document in documents.iterator(chunk_size=200):
            lines = list(document.lines.all())
            context = {'companyId': str(document.company_id), 'companyName': document.company.name,
                       'documentNo': document.document_no, 'documentId': str(document.pk), 'profile': profile}
            reason = conflict_reason(document, profile, lines, header_links, line_links)
            if reason:
                skipped.append({**context, 'reason': reason})
                continue
            for instance, is_line in [(document, False), *((line, True) for line in lines)]:
                obsolete = obsolete_values(instance, profile, line=is_line)
                if obsolete:
                    changes.append({**context, 'table': instance._meta.db_table, 'id': str(instance.pk), 'changes': obsolete})
    report = {'preview': True, 'database': connection.settings_dict['NAME'], 'changes': changes, 'skipped': skipped,
              'recordCount': len(changes), 'fieldCount': sum(len(row['changes']) for row in changes),
              'fieldCounts': dict(sorted(Counter(f"{row['table']}.{field}" for row in changes for field in row['changes']).items()))}
    report['planHash'] = digest(report)
    return report


def _lock_warehouse_tables():
    tables = ', '.join(connection.ops.quote_name(model._meta.db_table) for model in warehouse_models())
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL lock_timeout = '5s'")
        # Reads remain available while the short audit/update transaction runs.
        cursor.execute(f'LOCK TABLE {tables} IN SHARE ROW EXCLUSIVE MODE')


def _verify_updates(changes):
    models = {model._meta.db_table: model for model in warehouse_models()}
    for row in changes:
        values = models[row['table']].objects.values(*row['changes']).get(pk=row['id'])
        if any(values[field] != change['to'] for field, change in row['changes'].items()):
            raise DomainError('清理结果不一致，整批已回滚', code='DESCRIPTION_CLEANUP_PRESERVATION')


def cleanup_description_fields(*, apply=False, expected_plan=None):
    local_hosts = ('', 'localhost', '127.0.0.1', '::1', 'warehouse-management-postgres', 'mj_warehouse_management_postgres')
    if not settings.DEBUG or connection.vendor != 'postgresql' or connection.settings_dict.get('HOST', '') not in local_hosts:
        raise DomainError('扩展字段清理仅支持本地 DEBUG PostgreSQL 环境', code='LOCAL_ONLY')
    with transaction.atomic():
        if apply:
            _lock_warehouse_tables()
        report = _plan()
        if not apply:
            return report
        if not expected_plan or expected_plan != report['planHash']:
            raise DomainError('清理范围已变化或缺少预览摘要，请重新预览', code='DESCRIPTION_CLEANUP_PLAN_CHANGED')
        before = preserved_facts(report['changes'])
        before_errors = inventory_errors()
        models = {model._meta.db_table: model for model in warehouse_models()}
        for row in report['changes']:
            # Do not call save(): timestamps, versions, signatures and events
            # belong to real business commands and must remain byte-for-byte.
            models[row['table']].objects.filter(pk=row['id']).update(**{field: change['to'] for field, change in row['changes'].items()})
        _verify_updates(report['changes'])
        after = preserved_facts(report['changes'])
        after_errors = inventory_errors()
        if before != after or before_errors != after_errors:
            raise DomainError('非目标业务数据或库存核对结果发生变化，整批已回滚', code='DESCRIPTION_CLEANUP_PRESERVATION')
        return {**report, 'preview': False, 'preservedTables': after, 'inventoryErrorsBefore': before_errors,
                'inventoryErrorsAfter': after_errors, 'preservedFactsUnchanged': True}
