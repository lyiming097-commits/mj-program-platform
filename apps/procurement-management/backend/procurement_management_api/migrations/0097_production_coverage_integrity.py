"""Match the platform's PostgreSQL immutable business evidence and ledger FKs."""
from django.db import migrations


def forward(apps, editor):
    if editor.connection.vendor != 'postgresql':
        return
    for column, target in [('feeding_line_id','production_feeding_task_lines'),
            ('allocation_id','purchase_allocations'), ('contract_id','purchase_contract_versions'),
            ('reservation_owner_id','warehouse_reservation_owners')]:
        editor.execute(f'ALTER TABLE production_issue_coverages ADD CONSTRAINT coverage_ledger_{column} '
            f'FOREIGN KEY (ledger_id, {column}) REFERENCES {target} (ledger_id, id) DEFERRABLE INITIALLY DEFERRED')
    editor.execute('''CREATE FUNCTION pm_production_coverage_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'immutable production issue coverage' USING ERRCODE='23514'; END $$''')
    editor.execute('''CREATE TRIGGER pm_production_coverage_immutable BEFORE UPDATE OR DELETE ON production_issue_coverages
        FOR EACH ROW EXECUTE FUNCTION pm_production_coverage_immutable()''')


def reverse(apps, editor):
    if editor.connection.vendor != 'postgresql':
        return
    editor.execute('DROP TRIGGER IF EXISTS pm_production_coverage_immutable ON production_issue_coverages')
    editor.execute('DROP FUNCTION IF EXISTS pm_production_coverage_immutable()')
    for column in ['feeding_line_id','allocation_id','contract_id','reservation_owner_id']:
        editor.execute(f'ALTER TABLE production_issue_coverages DROP CONSTRAINT coverage_ledger_{column}')


class Migration(migrations.Migration):
    dependencies = [('procurement_management_api', '0096_production_contract_coverage')]
    operations = [migrations.RunPython(forward, reverse)]
