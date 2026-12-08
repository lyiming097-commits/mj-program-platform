"""Short database deadlines for resumable maintenance, never business writes."""
from time import monotonic

from django.db import connection


class MaintenanceDeadlineExceeded(TimeoutError):
    pass


class BatchDeadline:
    def __init__(self, round_deadline):
        self.ends_at = min(round_deadline, monotonic() + 2.0)

    def arm(self):
        remaining = self.ends_at - monotonic()
        if remaining <= 0:
            raise MaintenanceDeadlineExceeded('历史清理批次预算已用尽')
        if connection.vendor == 'postgresql':
            milliseconds = max(1, int(remaining * 1000))
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('statement_timeout', %s, true), "
                               "set_config('lock_timeout', %s, true)",
                               [str(milliseconds), str(min(250, milliseconds))])


def database_error_code(exc):
    cause = exc.__cause__
    return getattr(cause, 'sqlstate', None) or getattr(cause, 'pgcode', None) or ''
