from django.db import migrations


MODELS = ('PaymentApproval', 'EmployeeAdvance', 'ExpenseBeneficiary', 'ExpenseCostVersion', 'ExpenseCostLine', 'InvoiceProductLine', 'SettlementReminder', 'SettlementJob')
EXTRA = [('PaymentRequestLine','task_product'),('PaymentRequestLine','purchase_allocation'),('PaymentRequestLine','employee_advance')]


def links(apps):
    result=[]
    for name in MODELS:
        model=apps.get_model('procurement_management_api',name)
        for field in model._meta.fields:
            parent=field.remote_field.model if field.is_relation else None
            if parent and parent._meta.model_name!='ledger' and any(x.name=='ledger' for x in parent._meta.fields):
                result.append((model._meta.db_table,field.column,parent._meta.db_table))
    for name,field in EXTRA:
        model=apps.get_model('procurement_management_api',name);ref=model._meta.get_field(field)
        result.append((model._meta.db_table,ref.column,ref.remote_field.model._meta.db_table))
    return result


def forward(apps,editor):
    if editor.connection.vendor!='postgresql':return
    for index,(table,column,parent) in enumerate(links(apps)):
        editor.execute(f'ALTER TABLE {table} ADD CONSTRAINT pm_settle_v3_fk_{index} FOREIGN KEY (ledger_id,{column}) REFERENCES {parent}(ledger_id,id) DEFERRABLE INITIALLY DEFERRED')
    editor.execute('''CREATE FUNCTION pm_settle_v3_totals() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE r payment_requests; rid uuid; tid uuid; tx payment_transactions;
    BEGIN
      IF TG_TABLE_NAME='payment_requests' THEN rid:=COALESCE(NEW.id,OLD.id);
      ELSE rid:=COALESCE(NEW.request_id,OLD.request_id); END IF;
      SELECT * INTO r FROM payment_requests WHERE id=rid;
      IF NOT FOUND OR r.flow_version<>3 THEN RETURN NULL; END IF;
      IF r.amount IS DISTINCT FROM (SELECT COALESCE(SUM(amount),0) FROM payment_request_lines WHERE request_id=rid) THEN
        RAISE EXCEPTION 'settlement request amount mismatch' USING ERRCODE='23514'; END IF;
      IF EXISTS(SELECT 1 FROM payment_request_lines l LEFT JOIN purchase_allocations a ON a.id=l.purchase_allocation_id
        WHERE l.request_id=rid AND l.purchase_allocation_id IS NOT NULL AND
        (a.order_id IS DISTINCT FROM l.purchase_order_id OR a.task_product_id IS DISTINCT FROM l.task_product_id)) THEN
        RAISE EXCEPTION 'settlement product source mismatch' USING ERRCODE='23514'; END IF;
      IF EXISTS(SELECT 1 FROM payment_transactions t WHERE t.request_id=rid AND
        t.amount IS DISTINCT FROM (SELECT COALESCE(SUM(amount),0) FROM payment_transaction_lines WHERE transaction_id=t.id)) THEN
        RAISE EXCEPTION 'settlement transaction allocation mismatch' USING ERRCODE='23514'; END IF;
      IF EXISTS(SELECT 1 FROM payment_transaction_lines l JOIN payment_transactions t ON t.id=l.transaction_id
        JOIN payment_request_lines rl ON rl.id=l.request_line_id WHERE l.request_id=rid AND
        (rl.request_id<>l.request_id OR t.request_id<>l.request_id)) THEN
        RAISE EXCEPTION 'settlement transaction request mismatch' USING ERRCODE='23514'; END IF;
      IF EXISTS(SELECT 1 FROM payment_request_lines l WHERE l.request_id=rid AND l.amount <
        (SELECT COALESCE(SUM(tl.amount),0) FROM payment_transaction_lines tl JOIN payment_transactions t ON t.id=tl.transaction_id
         WHERE tl.request_line_id=l.id AND NOT t.is_void)) THEN
        RAISE EXCEPTION 'settlement line overpaid' USING ERRCODE='23514'; END IF;
      RETURN NULL;
    END $$''')
    for table in ('payment_requests','payment_request_lines','payment_transactions','payment_transaction_lines'):
        editor.execute(f'CREATE CONSTRAINT TRIGGER pm_settle_v3_totals AFTER INSERT OR UPDATE OR DELETE ON {table} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pm_settle_v3_totals()')


def backward(apps,editor):
    if editor.connection.vendor!='postgresql':return
    for table in ('payment_requests','payment_request_lines','payment_transactions','payment_transaction_lines'):
        editor.execute(f'DROP TRIGGER IF EXISTS pm_settle_v3_totals ON {table}')
    editor.execute('DROP FUNCTION IF EXISTS pm_settle_v3_totals()')
    for index,(table,_,_) in enumerate(links(apps)):
        editor.execute(f'ALTER TABLE {table} DROP CONSTRAINT IF EXISTS pm_settle_v3_fk_{index}')


class Migration(migrations.Migration):
    dependencies=[('procurement_management_api','0107_settlement_payment_accounts')]
    operations=[migrations.RunPython(forward,backward)]
