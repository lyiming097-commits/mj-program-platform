from django.db import migrations


def forward(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    q = schema_editor.quote_name
    schema_editor.execute(
        f"CREATE UNIQUE INDEX {q('input_invoice_active_number_uq')} "
        f"ON {q('input_invoices')} (ledger_id, invoice_number) WHERE status <> 'void'"
    )
    schema_editor.execute(
        f"CREATE UNIQUE INDEX {q('payment_transaction_active_voucher_uq')} "
        f"ON {q('payment_transactions')} (ledger_id, bank_voucher) WHERE is_void = false"
    )


def backward(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    q = schema_editor.quote_name
    schema_editor.execute(f"DROP INDEX IF EXISTS {q('payment_transaction_active_voucher_uq')}")
    schema_editor.execute(f"DROP INDEX IF EXISTS {q('input_invoice_active_number_uq')}")


class Migration(migrations.Migration):
    dependencies = [("procurement_management_api", "0008_settlement_models")]
    operations = [migrations.RunPython(forward, backward)]
