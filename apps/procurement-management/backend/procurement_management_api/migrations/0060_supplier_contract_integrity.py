from django.db import migrations


RELATIONS = [
    ('purchase_orders', 'supplier_contract_original_id', 'attachments', 'pm_supplier_original_ledger'),
    ('purchase_contract_versions', 'original_attachment_id', 'attachments', 'pm_version_original_ledger'),
    ('supplier_contract_commands', 'order_id', 'purchase_orders', 'pm_supplier_command_ledger'),
]


def forward(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    for table, column, parent, name in RELATIONS:
        schema_editor.execute(f'ALTER TABLE {table} ADD CONSTRAINT {name} FOREIGN KEY (ledger_id, {column}) '
                              f'REFERENCES {parent} (ledger_id, id) DEFERRABLE INITIALLY DEFERRED')
    schema_editor.execute('''CREATE FUNCTION pm_immutable_supplier_original() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF ROW(NEW.source, NEW.original_attachment_id) IS DISTINCT FROM ROW(OLD.source, OLD.original_attachment_id) THEN
        RAISE EXCEPTION 'immutable supplier contract original' USING ERRCODE = '23514';
      END IF;
      RETURN NEW;
    END $$''')
    schema_editor.execute('''CREATE TRIGGER pm_immutable_supplier_original BEFORE UPDATE ON purchase_contract_versions
                           FOR EACH ROW EXECUTE FUNCTION pm_immutable_supplier_original()''')


def backward(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    schema_editor.execute('DROP TRIGGER IF EXISTS pm_immutable_supplier_original ON purchase_contract_versions')
    schema_editor.execute('DROP FUNCTION IF EXISTS pm_immutable_supplier_original()')
    for table, _, _, name in reversed(RELATIONS):
        schema_editor.execute(f'ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {name}')


class Migration(migrations.Migration):
    dependencies = [('procurement_management_api', '0059_supplier_contract_upload')]
    operations = [migrations.RunPython(forward, backward)]
