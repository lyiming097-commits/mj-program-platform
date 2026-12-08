from .consolidation_models import ConsolidationMapping
from .services import DomainValidationError

def projected_snapshot(table, target_id, snapshot):
    """Read projection only; immutable stored snapshot stays byte-for-byte intact.

    An imported task can later receive a *new* snapshot: compare to the original
    source row before projecting, so new IDs are never mapped a second time.
    """
    if not snapshot:
        return snapshot
    from .consolidation import REFS
    field = 'snapshot' if table == 'presales_task_reviews' else 'completion_snapshot'
    provenance = ConsolidationMapping.objects.filter(source_app='after-sales', source_table=table, target_id=target_id).first()
    if not provenance or provenance.source_row.get(field) != snapshot:
        return snapshot
    out = dict(snapshot)
    if 'id' in out:
        out['id'] = target_id if table == 'presales_tasks' else provenance.source_row.get('task_id')
        if table == 'presales_task_reviews':
            task = ConsolidationMapping.objects.get(source_app='after-sales', source_table='presales_tasks', source_id=out['id'])
            out['id'] = task.target_id
    for key, name in REFS.items():
        value = snapshot.get(key)
        if value in (None, ''):
            continue
        values = value if isinstance(value, list) else [value]
        found = dict(ConsolidationMapping.objects.filter(source_app='after-sales', source_table=name, source_id__in=values).values_list('source_id','target_id'))
        if len(found) != len(set(values)):
            raise DomainValidationError('旧快照引用尚未完整迁入', code='LEGACY_SNAPSHOT_UNRESOLVED', status=409)
        out[key] = [found[int(x)] for x in values] if isinstance(value,list) else found[int(value)]
    out['migrationSource'] = 'after-sales'
    return out
