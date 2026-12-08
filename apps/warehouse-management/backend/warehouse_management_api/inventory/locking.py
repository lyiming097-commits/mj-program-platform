import hashlib
from django.db import connection


def lock_command(namespace, key):
    if not connection.in_atomic_block:
        raise RuntimeError("Command locks require a transaction")
    if connection.vendor == "postgresql":
        value = int.from_bytes(hashlib.blake2b(f"{namespace}:{key}".encode(), digest_size=8).digest(), "big", signed=True)
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [value])
