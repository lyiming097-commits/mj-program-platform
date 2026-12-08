"""Online, restartable indexes; keep metadata fields in the atomic 0084."""
from django.db import migrations, models


class AddHistoryIndex(migrations.AddIndex):
    atomic = False

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        if schema_editor.connection.vendor != 'postgresql':
            return super().database_forwards(app_label, schema_editor, from_state, to_state)
        model = to_state.apps.get_model(app_label, self.model_name)
        if not self.allow_migrate_model(schema_editor.connection.alias, model):
            return
        # A stopped concurrent build can leave an INVALID index; a prior index
        # in this non-atomic migration may already be complete on the next run.
        with schema_editor.connection.cursor() as cursor:
            cursor.execute("""SELECT i.indisvalid, i.indrelid = to_regclass(%s),
                ARRAY(SELECT a.attname FROM unnest(i.indkey) WITH ORDINALITY AS k(attnum, n)
                      JOIN pg_attribute a ON a.attrelid=i.indrelid AND a.attnum=k.attnum ORDER BY k.n)
                FROM pg_index i WHERE i.indexrelid=to_regclass(%s)""",
                [model._meta.db_table, self.index.name])
            existing = cursor.fetchone()
        if existing:
            columns = [model._meta.get_field(field).column for field in self.index.fields]
            if not existing[1] or list(existing[2]) != columns:
                raise RuntimeError('Existing history index has an unexpected definition: '+self.index.name)
            if existing[0]:
                return
            schema_editor.execute('DROP INDEX CONCURRENTLY '+schema_editor.quote_name(self.index.name))
        schema_editor.add_index(model, self.index, concurrently=True)

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        if schema_editor.connection.vendor != 'postgresql':
            return super().database_backwards(app_label, schema_editor, from_state, to_state)
        model = from_state.apps.get_model(app_label, self.model_name)
        if self.allow_migrate_model(schema_editor.connection.alias, model):
            schema_editor.remove_index(model, self.index, concurrently=True)


class Migration(migrations.Migration):
    atomic = False
    dependencies = [('procurement_management_api', '0084_warehouse_history_cleanup')]
    operations = [
        AddHistoryIndex('warehousestockrow', models.Index(fields=['snapshot', 'id'], name='stock_cleanup_order')),
        AddHistoryIndex('warehousesyncpage', models.Index(fields=['run', 'id'], name='sync_page_cleanup_order')),
    ]
