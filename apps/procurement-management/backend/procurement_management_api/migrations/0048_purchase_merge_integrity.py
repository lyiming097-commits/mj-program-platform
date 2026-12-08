"""Keep merge provenance and its historical task links within one ledger."""
from django.db import migrations


def forward(apps, editor):
    if editor.connection.vendor != 'postgresql':
        return
    for field, parent in [('command', 'purchase_merge_commands'), ('source', 'purchase_orders'), ('target', 'purchase_orders')]:
        editor.execute(f'ALTER TABLE purchase_merge_sources ADD CONSTRAINT pm_merge_{field}_ledger_fk FOREIGN KEY (ledger_id, {field}_id) REFERENCES {parent}(ledger_id,id) DEFERRABLE INITIALLY DEFERRED')
    editor.execute('''CREATE FUNCTION pm_merge_task_ledger() RETURNS trigger LANGUAGE plpgsql AS $$
      BEGIN
        IF NOT EXISTS (SELECT 1 FROM purchase_merge_sources s JOIN procurement_tasks t ON t.ledger_id=s.ledger_id
          WHERE s.id=NEW.purchasemergesource_id AND t.id=NEW.procurementtask_id)
        THEN RAISE EXCEPTION 'merge task ledger mismatch' USING ERRCODE='23514'; END IF;
        RETURN NEW;
      END $$''')
    editor.execute('CREATE TRIGGER pm_merge_task_ledger BEFORE INSERT OR UPDATE ON purchase_merge_sources_tasks FOR EACH ROW EXECUTE FUNCTION pm_merge_task_ledger()')
    editor.execute('''CREATE FUNCTION pm_merge_snapshot_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
      BEGIN
        IF ROW(NEW.ledger_id,NEW.command_id,NEW.source_id,NEW.target_id,NEW.snapshot)
          IS DISTINCT FROM ROW(OLD.ledger_id,OLD.command_id,OLD.source_id,OLD.target_id,OLD.snapshot)
        THEN RAISE EXCEPTION 'immutable merge provenance' USING ERRCODE='23514'; END IF;
        RETURN NEW;
      END $$''')
    editor.execute('CREATE TRIGGER pm_merge_snapshot_immutable BEFORE UPDATE ON purchase_merge_sources FOR EACH ROW EXECUTE FUNCTION pm_merge_snapshot_immutable()')


def backward(apps, editor):
    if editor.connection.vendor != 'postgresql':
        return
    editor.execute('DROP TRIGGER IF EXISTS pm_merge_snapshot_immutable ON purchase_merge_sources')
    editor.execute('DROP FUNCTION IF EXISTS pm_merge_snapshot_immutable()')
    editor.execute('DROP TRIGGER IF EXISTS pm_merge_task_ledger ON purchase_merge_sources_tasks')
    editor.execute('DROP FUNCTION IF EXISTS pm_merge_task_ledger()')
    for field in ['command','source','target']:
        editor.execute(f'ALTER TABLE purchase_merge_sources DROP CONSTRAINT IF EXISTS pm_merge_{field}_ledger_fk')


class Migration(migrations.Migration):
    dependencies=[('procurement_management_api','0047_finished_inbound_dispatch')]
    operations=[migrations.RunPython(forward,backward)]
