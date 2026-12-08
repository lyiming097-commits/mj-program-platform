"""PostgreSQL regression settings; the runner never operates on the dev database."""
import os
from .settings import *  # noqa: F403

test_name = os.getenv("WAREHOUSE_TEST_DB_NAME", "test_warehouse_acceptance")
if not test_name.startswith("test_warehouse_") or test_name == DATABASES["default"]["NAME"]:  # noqa: F405
    raise RuntimeError("Use a distinct test_warehouse_* database")
DATABASES["default"]["TEST"] = {"NAME": test_name}  # noqa: F405
DATABASES["default"]["CONN_MAX_AGE"] = 0  # noqa: F405
