"""Scope fingerprint shared by reads and business commands, without HTTP adapters."""
from ....application.contracts import signature


def scope_signature(connection, warehouses):
    return signature({'company': str(connection.company_id), 'ledger': str(connection.ledger_id),
        'version': connection.version, 'warehouses': [str(row.pk) for row in warehouses]})
