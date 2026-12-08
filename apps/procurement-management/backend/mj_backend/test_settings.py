"""Isolated PostgreSQL validation; never point the runner at a business database."""
import os
from .settings import *  # noqa: F403

test_name = os.getenv('PROCUREMENT_TEST_DB_NAME', 'test_procurement_warehouse_sync')
if not test_name.startswith('test_procurement_') or test_name == DATABASES['default']['NAME']:  # noqa: F405
    raise RuntimeError('Use a distinct test_procurement_* database')
DATABASES['default']['TEST'] = {'NAME': test_name}  # noqa: F405
DATABASES['default']['CONN_MAX_AGE'] = 0  # noqa: F405
