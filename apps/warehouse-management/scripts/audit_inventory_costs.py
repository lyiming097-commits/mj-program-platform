"""Run through manage.py shell before/after the additive cost migration (read only)."""
import hashlib
import json
import os

from django.apps import apps
from django.db import connection, connections, transaction


def audit():
    result = {}
    baseline = os.getenv('COST_AUDIT_BASELINE_DB')
    if baseline:
        if not baseline.startswith('warehouse_cost_migration_audit_'):
            raise ValueError('Only an explicitly named local audit database is allowed')
        connections.databases['cost_baseline'] = {**connections.databases['default'], 'NAME': baseline}
    mismatches = []
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute('SET TRANSACTION READ ONLY')
            models = [model for model in apps.get_models() if model._meta.app_label in (
                'warehouse_inventory', 'warehouse_operations', 'warehouse_source_documents')]
            for model in sorted(models, key=lambda item: item._meta.db_table):
                columns = [field.column for field in model._meta.concrete_fields if field.name != 'zero_cost_confirmed']
                quoted = ','.join(connection.ops.quote_name(column) for column in columns)
                table = connection.ops.quote_name(model._meta.db_table)
                where, params = '', []
                baseline_rows = None
                if baseline:
                    with connections['cost_baseline'].cursor() as prior:
                        prior.execute(f'SELECT {quoted} FROM {table} ORDER BY id')
                        baseline_rows = prior.fetchall()
                    id_index = columns.index('id')
                    where, params = ' WHERE id = ANY(%s)', [[row[id_index] for row in baseline_rows]]
                cursor.execute(f'SELECT {quoted} FROM {table}{where} ORDER BY id', params)
                rows = cursor.fetchall()
                if baseline_rows is not None and rows != baseline_rows:
                    mismatches.append(model._meta.db_table)
                result[model._meta.db_table] = {'count': len(rows), 'sha256': hashlib.sha256(
                    json.dumps(rows, default=str, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()}
            cursor.execute('''SELECT count(*) FROM inventory_balances b LEFT JOIN
                (SELECT balance_id, sum(quantity_delta) AS quantity, sum(locked_quantity_delta) AS locked
                 FROM inventory_ledger_entries GROUP BY balance_id) l ON l.balance_id=b.id
                 WHERE b.on_hand_quantity <> coalesce(l.quantity,0) OR b.locked_quantity <> coalesce(l.locked,0)''')
            result['balanceLedgerDifferences'] = cursor.fetchone()[0]
    if baseline:
        result['historicalMismatchedTables'] = mismatches
    return result


print(json.dumps(audit(), ensure_ascii=False, sort_keys=True, indent=2))
