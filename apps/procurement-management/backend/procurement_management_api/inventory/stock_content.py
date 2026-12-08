"""Content identity excludes observation metadata, includes every display field/fact ID."""
import hashlib
import json
import os


def reuse_enabled():
    return os.environ.get('PROCUREMENT_STOCK_CONTENT_REUSE', '1').lower() not in ('0', 'false', 'off')


def display_digest(read, lookup):
    digest = hashlib.sha256()

    def add(value):
        digest.update(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode())
        digest.update(b'\n')

    add({'scope': read['scopeSignature'], 'companies': sorted(read['companies'], key=lambda c: c['id'])})
    for row in sorted(read['rows'], key=lambda r: r['materialId']):
        add({k: v for k, v in row.items() if k != 'positions'})
        for position in sorted(row['positions'], key=lambda p: (p['companyId'], p['warehouseId'])):
            fact = lookup[(row['materialId'], position['companyId'], position['warehouseId'])]
            add({'position': position, 'factId': str(fact.pk), 'itemId': str(fact.item_id) if fact.item_id else None})
    return digest.hexdigest()
