"""Forward-only migration checks in an isolated, disposable database."""
from copy import deepcopy

from django.db import connections
from django.db.backends.sqlite3.base import DatabaseWrapper
from django.test import SimpleTestCase


class IsolatedMigrationTestCase(SimpleTestCase):
    databases = {"default"}

    def setUp(self):
        super().setUp()
        original = connections["default"]
        config = deepcopy(original.settings_dict)
        config.update(ENGINE="django.db.backends.sqlite3", NAME=":memory:", OPTIONS={},
                      CONN_MAX_AGE=0, CONN_HEALTH_CHECKS=False)
        isolated = DatabaseWrapper(config, alias="default")
        connections["default"] = isolated

        def restore():
            isolated.close()
            connections["default"] = original

        self.addCleanup(restore)
