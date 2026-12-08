"""Ledger boundaries and append-only production history on PostgreSQL."""
from django.db import migrations

MODELS = ["AssemblySheet", "AssemblyTarget", "AssemblySheetLine", "Workshop", "WorkshopCommand", "WorkshopOperation", "WorkshopResource", "ResourceFault", "WorkshopTask", "WorkshopSchedule", "WarehouseCollaboration", "ProductionReport", "ProductionHandoff", "ProductionAllocation"]
IMMUTABLE = ["production_reports", "production_handoffs", "workshop_commands"]


def forward(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    q = schema_editor.quote_name
    for name in MODELS:
        model = apps.get_model("procurement_management_api", name)
        for field in model._meta.fields:
            parent = field.related_model if field.is_relation else None
            if not parent or not any(x.name == "ledger" for x in parent._meta.fields):
                continue
            constraint = f"pm_ws_{model._meta.model_name}_{field.name}"
            schema_editor.execute(f'ALTER TABLE {q(model._meta.db_table)} ADD CONSTRAINT {q(constraint)} FOREIGN KEY (ledger_id, {q(field.column)}) REFERENCES {q(parent._meta.db_table)} (ledger_id, id) DEFERRABLE INITIALLY DEFERRED')
    for table in IMMUTABLE:
        function = "pm_ws_immutable_" + table
        schema_editor.execute(f"CREATE FUNCTION {q(function)}() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'immutable workshop history: {table}' USING ERRCODE = '23514'; END $$")
        schema_editor.execute(f"CREATE TRIGGER pm_ws_immutable BEFORE UPDATE OR DELETE ON {q(table)} FOR EACH ROW EXECUTE FUNCTION {q(function)}()")


def backward(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    q = schema_editor.quote_name
    for table in IMMUTABLE:
        schema_editor.execute(f"DROP TRIGGER IF EXISTS pm_ws_immutable ON {q(table)}")
        schema_editor.execute(f"DROP FUNCTION IF EXISTS {q('pm_ws_immutable_' + table)}()")
    for name in reversed(MODELS):
        model = apps.get_model("procurement_management_api", name)
        for field in model._meta.fields:
            parent = field.related_model if field.is_relation else None
            if parent and any(x.name == "ledger" for x in parent._meta.fields):
                schema_editor.execute(f"ALTER TABLE {q(model._meta.db_table)} DROP CONSTRAINT IF EXISTS {q(f'pm_ws_{model._meta.model_name}_{field.name}')}")


class Migration(migrations.Migration):
    dependencies = [("procurement_management_api", "0006_productionorder_progress_authority_assemblysheet_and_more")]
    operations = [migrations.RunPython(forward, backward)]
