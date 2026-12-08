"""Explicit physical schema changes for future versioned domain migrations."""
from django.db import migrations
from . import BY_SLUG


class RunDomainSQL(migrations.RunSQL):
    """Run SQL containing {schema} against a fixed, explicit list of domains.

    Common product properties live in the original compatibility projection.
    Domain-specific extra columns belong to a module's own model/serializer.
    Never use Django's plain AddField on an owned public compatibility view.
    """
    def __init__(self, sql, reverse_sql=None, *, domains, state_operations=None):
        if not isinstance(sql, str) or '{schema}' not in sql:
            raise ValueError('Domain SQL must explicitly contain {schema}')
        if reverse_sql is not None and not isinstance(reverse_sql, str):
            raise ValueError('reverse_sql must be a string')
        self.domains = tuple(domains)
        if not self.domains or any(slug not in BY_SLUG for slug in self.domains):
            raise ValueError('Specify existing fixed product domains')
        super().__init__(sql, reverse_sql, state_operations=state_operations)

    def deconstruct(self):
        name, args, kwargs = super().deconstruct()
        kwargs['domains'] = self.domains
        return name, args, kwargs

    def _run_sql(self, schema_editor, sql):
        if schema_editor.connection.vendor != 'postgresql':
            return
        for slug in self.domains:
            statement = sql.replace('{schema}', schema_editor.quote_name(BY_SLUG[slug][1]))
            super()._run_sql(schema_editor, statement)
