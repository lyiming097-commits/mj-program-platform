"""Immutable snapshot rows: indexed position ranges, never full JSON reloads."""
from django.db import connections
from ....application.errors import DomainError


def store_rows(snapshot, items):
    """The caller atomically publishes the metadata and all its ordered rows."""
    model = snapshot.rows.model
    db = connections[snapshot._state.db]
    if db.vendor == 'postgresql':
        from psycopg import sql
        from psycopg.types.json import Jsonb

        statement = sql.SQL('COPY {} (snapshot_id, position, source_key, payload) FROM STDIN').format(
            sql.Identifier(model._meta.db_table))
        with db.cursor() as cursor, db.wrap_database_errors:
            with cursor.cursor.copy(statement) as writer:
                for position, item in enumerate(items):
                    writer.write_row((snapshot.pk, position, item['key'], Jsonb(item)))
        return
    for start in range(0, len(items), 1000):
        model.objects.using(db.alias).bulk_create([
            model(snapshot_id=snapshot.pk, position=start + index,
                  source_key=item['key'], payload=item)
            for index, item in enumerate(items[start:start + 1000])
        ], batch_size=1000)


def offset_after(snapshot, key):
    if key is None:
        return 0
    if not isinstance(key, str) or not key:
        raise ValueError()
    position = snapshot.rows.filter(source_key=key).values_list('position', flat=True).first()
    if position is None:
        raise ValueError()
    return position + 1


def read_page(snapshot, offset, limit):
    if type(offset) is not int or not 0 <= offset <= snapshot.row_count:
        raise ValueError()
    rows = list(snapshot.rows.filter(position__gte=offset).order_by('position')
                .values_list('payload', flat=True)[:limit])
    if len(rows) != min(limit, snapshot.row_count - offset):
        # An incomplete/removed cache must never look like a complete stock read.
        raise DomainError('读取快照不完整，请重新读取', code='SNAPSHOT_EXPIRED', status_code=409)
    return rows, offset + len(rows) < snapshot.row_count
