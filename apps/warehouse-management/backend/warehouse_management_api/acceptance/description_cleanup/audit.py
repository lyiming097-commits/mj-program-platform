"""Hash every non-target warehouse fact, including all balances, events and ledgers."""
import hashlib
import json

from django.apps import apps

from ...companies.checks import balance_errors


def warehouse_models():
    return sorted((model for model in apps.get_models() if model._meta.app_label.startswith('warehouse_')
                   and model._meta.managed and not model._meta.proxy), key=lambda model: model._meta.db_table)


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def preserved_facts(changes):
    ignored = {}
    for row in changes:
        ignored.setdefault(row['table'], {})[str(row['id'])] = set(row['changes'])
    report = {}
    for model in warehouse_models():
        hashed = hashlib.sha256()
        count = 0
        for row in model.objects.order_by('pk').values().iterator(chunk_size=500):
            for field in ignored.get(model._meta.db_table, {}).get(str(row[model._meta.pk.attname]), ()):
                row.pop(field)
            hashed.update((json.dumps(row, ensure_ascii=False, sort_keys=True, default=str) + '\n').encode())
            count += 1
        report[model._meta.db_table] = {'count': count, 'sha256': hashed.hexdigest()}
    return report


def inventory_errors():
    return balance_errors(apps)
