"""All category/code writers use this lock before locking individual codes/rows."""
import re
from ...inventory.locking import lock_command
from django.db import connection
from ...application.errors import DomainError
from .models import MaterialCategory


def lock_catalog():
    # Atomic decorators reuse their Atomic object across calls/threads. Never cache
    # ownership on those objects; PostgreSQL owns the lock and releases it on rollback.
    lock_command('material-catalog', 'structure-and-numbers')


def reserve_code(code):
    parent, separator, tail = code.rpartition('.')
    if not separator or not re.fullmatch(r'[0-9]+', tail):
        return
    value = int(tail)
    if value >= 2**63 - 1:
        raise DomainError('物料编号末段超出范围', code='MATERIAL_NUMBER_EXHAUSTED')
    MaterialCategory.objects.filter(code=parent, number_counter__lt=value).update(number_counter=value)

