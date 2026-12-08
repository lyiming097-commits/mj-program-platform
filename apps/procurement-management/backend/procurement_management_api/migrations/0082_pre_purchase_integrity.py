from django.db import migrations


def forward(apps, editor):
    if editor.connection.vendor != 'postgresql':
        return
    links = [
        ('pre_purchases', 'ledger_id,task_id,task_product_id', 'task_products', 'ledger_id,task_id,id'),
        ('pre_purchases', 'ledger_id,disposition_id', 'material_dispositions', 'ledger_id,id'),
        ('pre_purchases', 'ledger_id,registration_id', 'task_preparation_registrations', 'ledger_id,id'),
        ('purchase_allocations', 'ledger_id,task_id,task_product_id,disposition_id,pre_purchase_id', 'pre_purchases', 'ledger_id,task_id,task_product_id,disposition_id,id'),
    ]
    for i, (table, columns, parent, target) in enumerate(links):
        editor.execute(f'ALTER TABLE {table} ADD CONSTRAINT pm_pre_purchase_fk_{i} FOREIGN KEY ({columns}) REFERENCES {parent} ({target}) DEFERRABLE INITIALLY DEFERRED')
    editor.execute("""CREATE FUNCTION pm_assert_pre_purchase_source(source_id uuid) RETURNS void LANGUAGE plpgsql AS $$
    DECLARE source_row pre_purchases; actual_task numeric; actual_extra numeric;
    BEGIN
      SELECT * INTO source_row FROM pre_purchases WHERE id=source_id FOR UPDATE;
      IF NOT FOUND THEN RETURN; END IF;
      SELECT COALESCE(SUM(a.quantity) FILTER (WHERE a.allocation_kind='task'),0),
        COALESCE(SUM(a.quantity) FILTER (WHERE a.allocation_kind='extra_stock'),0)
      INTO actual_task, actual_extra FROM purchase_allocations a JOIN purchase_orders o ON o.id=a.order_id
      WHERE a.pre_purchase_id=source_id AND o.status NOT IN ('cancelled','merged');
      IF actual_task <> source_row.ordered_task_quantity OR actual_extra <> source_row.ordered_extra_quantity THEN
        RAISE EXCEPTION 'pre purchase allocation balance mismatch' USING ERRCODE='23514'; END IF;
      IF EXISTS(SELECT 1 FROM purchase_allocations a JOIN purchase_order_lines l ON l.id=a.order_line_id
        JOIN purchase_orders o ON o.id=a.order_id WHERE a.pre_purchase_id=source_id AND
        (l.item_id IS DISTINCT FROM source_row.item_id OR o.document_origin <> 'pre_purchase' OR
        a.source_required_date IS DISTINCT FROM source_row.required_date OR
        a.source_registered_at IS DISTINCT FROM source_row.created_at OR
        l.unit IS DISTINCT FROM source_row.item_snapshot->>'unit' OR
        l.model IS DISTINCT FROM source_row.item_snapshot->>'model')) THEN
        RAISE EXCEPTION 'pre purchase source mismatch' USING ERRCODE='23514'; END IF;
      IF NOT EXISTS(SELECT 1 FROM material_dispositions d JOIN bom_run_lines l ON l.id=d.bom_run_line_id
        JOIN bom_runs r ON r.id=l.run_id WHERE d.id=source_row.disposition_id AND d.action='purchase'
        AND d.source_key=source_row.source_key AND r.task_product_id=source_row.task_product_id
        AND r.split_key=source_row.split_key AND l.item_id=source_row.item_id
        AND l.source_level_path=source_row.source_path) THEN
        RAISE EXCEPTION 'pre purchase demand source mismatch' USING ERRCODE='23514'; END IF;
      IF source_row.registration_id IS NOT NULL AND NOT EXISTS(
        SELECT 1 FROM task_preparation_registrations r WHERE r.id=source_row.registration_id
        AND r.task_id=source_row.task_id AND r.task_product_id=source_row.task_product_id
        AND r.split_key=source_row.split_key AND r.action='parts') THEN
        RAISE EXCEPTION 'pre purchase registration mismatch' USING ERRCODE='23514'; END IF;
    END $$""")
    editor.execute("""CREATE FUNCTION pm_check_pre_purchase_balance() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF TG_TABLE_NAME = 'pre_purchases' THEN
        IF TG_OP <> 'DELETE' THEN PERFORM pm_assert_pre_purchase_source(NEW.id); END IF;
        IF TG_OP <> 'INSERT' THEN PERFORM pm_assert_pre_purchase_source(OLD.id); END IF;
      ELSIF TG_TABLE_NAME = 'purchase_orders' THEN
        PERFORM pm_assert_pre_purchase_source(a.pre_purchase_id) FROM purchase_allocations a
          WHERE a.order_id=COALESCE(NEW.id,OLD.id) AND a.pre_purchase_id IS NOT NULL ORDER BY a.pre_purchase_id;
      ELSE
        IF TG_OP <> 'DELETE' THEN PERFORM pm_assert_pre_purchase_source(NEW.pre_purchase_id); END IF;
        IF TG_OP <> 'INSERT' THEN PERFORM pm_assert_pre_purchase_source(OLD.pre_purchase_id); END IF;
      END IF;
      RETURN NULL;
    END $$""")
    for table in ('pre_purchases', 'purchase_allocations', 'purchase_orders'):
        editor.execute(f'CREATE CONSTRAINT TRIGGER pm_pre_purchase_balance AFTER INSERT OR UPDATE OR DELETE ON {table} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pm_check_pre_purchase_balance()')
    editor.execute("""CREATE FUNCTION pm_check_made_purchase_lines() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE v_order_id uuid; order_ids uuid[];
    BEGIN
      IF TG_TABLE_NAME = 'purchase_orders' THEN order_ids := ARRAY[NEW.id, OLD.id];
      ELSE order_ids := ARRAY[NEW.order_id, OLD.order_id]; END IF;
      FOR v_order_id IN SELECT DISTINCT unnest(order_ids) LOOP
      IF NOT EXISTS(SELECT 1 FROM purchase_orders o WHERE o.id=v_order_id AND o.document_origin='pre_purchase') THEN CONTINUE; END IF;
      IF NOT EXISTS(SELECT 1 FROM purchase_order_lines l WHERE l.order_id=v_order_id) OR EXISTS(
        SELECT 1 FROM purchase_order_lines l LEFT JOIN purchase_allocations a ON a.order_line_id=l.id
        WHERE l.order_id=v_order_id GROUP BY l.id HAVING
          l.disposition_id IS NOT NULL OR COUNT(a.id)=0 OR COUNT(a.id)<>COUNT(a.pre_purchase_id)
          OR COALESCE(SUM(a.quantity),0)<>l.quantity
          OR COALESCE(SUM(a.quantity) FILTER (WHERE a.allocation_kind='extra_stock'),0)<>l.extra_stock_quantity
      ) THEN RAISE EXCEPTION 'made purchase line allocation mismatch' USING ERRCODE='23514'; END IF;
      IF EXISTS(SELECT 1 FROM purchase_order_lines l JOIN purchase_allocations a ON a.order_line_id=l.id
        JOIN pre_purchases p ON p.id=a.pre_purchase_id WHERE l.order_id=v_order_id AND
        (l.item_id IS DISTINCT FROM p.item_id OR l.model IS DISTINCT FROM p.item_snapshot->>'model'
        OR l.unit IS DISTINCT FROM p.item_snapshot->>'unit')) THEN
        RAISE EXCEPTION 'made purchase line source mismatch' USING ERRCODE='23514'; END IF;
      END LOOP;
      RETURN NULL;
    END $$""")
    for table in ('purchase_orders', 'purchase_order_lines', 'purchase_allocations'):
        editor.execute(f'CREATE CONSTRAINT TRIGGER pm_made_purchase_lines AFTER INSERT OR UPDATE OR DELETE ON {table} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pm_check_made_purchase_lines()')



def backward(apps, editor):
    if editor.connection.vendor != 'postgresql':
        return
    for table in ('purchase_orders', 'purchase_allocations', 'pre_purchases'):
        editor.execute(f'DROP TRIGGER IF EXISTS pm_pre_purchase_balance ON {table}')
    for table in ('purchase_orders', 'purchase_order_lines', 'purchase_allocations'):
        editor.execute(f'DROP TRIGGER IF EXISTS pm_made_purchase_lines ON {table}')
    editor.execute('DROP FUNCTION IF EXISTS pm_check_made_purchase_lines()')
    editor.execute('DROP FUNCTION IF EXISTS pm_check_pre_purchase_balance()')
    editor.execute('DROP FUNCTION IF EXISTS pm_assert_pre_purchase_source(uuid)')
    for i, table in reversed(list(enumerate(['pre_purchases', 'pre_purchases', 'pre_purchases', 'purchase_allocations']))):
        editor.execute(f'ALTER TABLE {table} DROP CONSTRAINT IF EXISTS pm_pre_purchase_fk_{i}')


class Migration(migrations.Migration):
    dependencies = [('procurement_management_api', '0081_pre_purchase_document_making')]
    operations = [migrations.RunPython(forward, backward)]
