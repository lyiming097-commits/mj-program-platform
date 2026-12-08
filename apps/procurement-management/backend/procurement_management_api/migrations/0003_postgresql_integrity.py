"""PostgreSQL composite foreign keys and immutable external/contract facts.
SQLite intentionally skips these checks; PostgreSQL integration tests are required.
"""

from django.db import migrations

FOREIGN_KEYS = [
    (
        "warehouse_feedbacks",
        ["ledger_id", "production_line_id"],
        "production_lines",
        ["ledger_id", "id"],
    ),
    (
        "warehouse_feedbacks",
        ["ledger_id", "task_id"],
        "procurement_tasks",
        ["ledger_id", "id"],
    ),
    (
        "demand_documents",
        ["ledger_id", "related_task_id"],
        "procurement_tasks",
        ["ledger_id", "id"],
    ),
    (
        "demand_lines",
        ["ledger_id", "document_id"],
        "demand_documents",
        ["ledger_id", "id"],
    ),
    (
        "task_sources",
        ["ledger_id", "task_id"],
        "procurement_tasks",
        ["ledger_id", "id"],
    ),
    (
        "task_sources",
        ["ledger_id", "document_id"],
        "demand_documents",
        ["ledger_id", "id"],
    ),
    (
        "task_products",
        ["ledger_id", "task_id"],
        "procurement_tasks",
        ["ledger_id", "id"],
    ),
    (
        "task_product_sources",
        ["ledger_id", "task_id"],
        "procurement_tasks",
        ["ledger_id", "id"],
    ),
    (
        "task_product_sources",
        ["ledger_id", "task_product_id"],
        "task_products",
        ["ledger_id", "id"],
    ),
    (
        "task_product_sources",
        ["ledger_id", "document_id"],
        "demand_documents",
        ["ledger_id", "id"],
    ),
    (
        "task_product_sources",
        ["ledger_id", "demand_line_id"],
        "demand_lines",
        ["ledger_id", "id"],
    ),
    (
        "intake_reviews",
        ["ledger_id", "task_id"],
        "procurement_tasks",
        ["ledger_id", "id"],
    ),
    (
        "task_assignments",
        ["ledger_id", "task_id"],
        "procurement_tasks",
        ["ledger_id", "id"],
    ),
    (
        "task_assignments",
        ["ledger_id", "task_product_id"],
        "task_products",
        ["ledger_id", "id"],
    ),
    (
        "source_change_requests",
        ["ledger_id", "task_id"],
        "procurement_tasks",
        ["ledger_id", "id"],
    ),
    (
        "bom_runs",
        ["ledger_id", "task_product_id"],
        "task_products",
        ["ledger_id", "id"],
    ),
    ("bom_run_lines", ["ledger_id", "run_id"], "bom_runs", ["ledger_id", "id"]),
    (
        "bom_run_lines",
        ["ledger_id", "parent_line_id"],
        "bom_run_lines",
        ["ledger_id", "id"],
    ),
    (
        "material_dispositions",
        ["ledger_id", "bom_run_line_id"],
        "bom_run_lines",
        ["ledger_id", "id"],
    ),
    (
        "purchase_orders",
        ["ledger_id", "supplier_profile_id"],
        "supplier_ledger_profiles",
        ["ledger_id", "id"],
    ),
    (
        "purchase_orders",
        ["ledger_id", "generated_contract_id"],
        "purchase_contract_versions",
        ["ledger_id", "id"],
    ),
    (
        "purchase_orders",
        ["ledger_id", "ordered_contract_id"],
        "purchase_contract_versions",
        ["ledger_id", "id"],
    ),
    (
        "purchase_order_lines",
        ["ledger_id", "order_id"],
        "purchase_orders",
        ["ledger_id", "id"],
    ),
    (
        "purchase_order_lines",
        ["ledger_id", "disposition_id"],
        "material_dispositions",
        ["ledger_id", "id"],
    ),
    (
        "purchase_allocations",
        ["ledger_id", "order_id"],
        "purchase_orders",
        ["ledger_id", "id"],
    ),
    (
        "purchase_allocations",
        ["ledger_id", "order_line_id"],
        "purchase_order_lines",
        ["ledger_id", "id"],
    ),
    (
        "purchase_allocations",
        ["ledger_id", "task_id"],
        "procurement_tasks",
        ["ledger_id", "id"],
    ),
    (
        "purchase_allocations",
        ["ledger_id", "task_product_id"],
        "task_products",
        ["ledger_id", "id"],
    ),
    (
        "purchase_allocations",
        ["ledger_id", "disposition_id"],
        "material_dispositions",
        ["ledger_id", "id"],
    ),
    (
        "purchase_contract_versions",
        ["ledger_id", "order_id"],
        "purchase_orders",
        ["ledger_id", "id"],
    ),
    (
        "purchase_reviews",
        ["ledger_id", "order_id"],
        "purchase_orders",
        ["ledger_id", "id"],
    ),
    (
        "purchase_reviews",
        ["ledger_id", "contract_id"],
        "purchase_contract_versions",
        ["ledger_id", "id"],
    ),
    (
        "arrival_followups",
        ["ledger_id", "order_id"],
        "purchase_orders",
        ["ledger_id", "id"],
    ),
    (
        "arrival_followups",
        ["ledger_id", "order_line_id"],
        "purchase_order_lines",
        ["ledger_id", "id"],
    ),
    (
        "return_requests",
        ["ledger_id", "order_id"],
        "purchase_orders",
        ["ledger_id", "id"],
    ),
    (
        "return_requests",
        ["ledger_id", "order_line_id"],
        "purchase_order_lines",
        ["ledger_id", "id"],
    ),
    (
        "return_requests",
        ["ledger_id", "warehouse_feedback_id"],
        "warehouse_feedbacks",
        ["ledger_id", "id"],
    ),
    (
        "return_resolutions",
        ["ledger_id", "return_id"],
        "return_requests",
        ["ledger_id", "id"],
    ),
    (
        "return_resolutions",
        ["ledger_id", "warehouse_feedback_id"],
        "warehouse_feedbacks",
        ["ledger_id", "id"],
    ),
    (
        "inventory_reservations",
        ["ledger_id", "disposition_id"],
        "material_dispositions",
        ["ledger_id", "id"],
    ),
    (
        "inventory_reservations",
        ["ledger_id", "inventory_snapshot_id"],
        "inventory_snapshots",
        ["ledger_id", "id"],
    ),
    (
        "inventory_transfer_requests",
        ["target_ledger_id", "disposition_id"],
        "material_dispositions",
        ["ledger_id", "id"],
    ),
    (
        "inventory_transfer_requests",
        ["ledger_id", "source_snapshot_id"],
        "inventory_snapshots",
        ["ledger_id", "id"],
    ),
    (
        "stock_confirmations",
        ["ledger_id", "policy_id"],
        "inventory_policies",
        ["ledger_id", "id"],
    ),
    (
        "stock_confirmations",
        ["ledger_id", "document_id"],
        "demand_documents",
        ["ledger_id", "id"],
    ),
    (
        "production_orders",
        ["ledger_id", "disposition_id"],
        "material_dispositions",
        ["ledger_id", "id"],
    ),
    (
        "production_orders",
        ["ledger_id", "task_id"],
        "procurement_tasks",
        ["ledger_id", "id"],
    ),
    (
        "production_lines",
        ["ledger_id", "order_id"],
        "production_orders",
        ["ledger_id", "id"],
    ),
    (
        "warehouse_feedbacks",
        ["ledger_id", "order_line_id"],
        "purchase_order_lines",
        ["ledger_id", "id"],
    ),
    (
        "attachment_links",
        ["ledger_id", "attachment_id"],
        "attachments",
        ["ledger_id", "id"],
    ),
    (
        "task_assignments",
        ["ledger_id", "task_id", "task_product_id"],
        "task_products",
        ["ledger_id", "task_id", "id"],
    ),
    (
        "task_product_sources",
        ["ledger_id", "task_id", "task_product_id"],
        "task_products",
        ["ledger_id", "task_id", "id"],
    ),
    (
        "task_product_sources",
        ["ledger_id", "document_id", "demand_line_id"],
        "demand_lines",
        ["ledger_id", "document_id", "id"],
    ),
    (
        "task_product_sources",
        ["ledger_id", "task_id", "document_id"],
        "task_sources",
        ["ledger_id", "task_id", "document_id"],
    ),
    (
        "purchase_allocations",
        ["ledger_id", "task_id", "task_product_id"],
        "task_products",
        ["ledger_id", "task_id", "id"],
    ),
    (
        "purchase_allocations",
        ["ledger_id", "order_id", "order_line_id"],
        "purchase_order_lines",
        ["ledger_id", "order_id", "id"],
    ),
    (
        "arrival_followups",
        ["ledger_id", "order_id", "order_line_id"],
        "purchase_order_lines",
        ["ledger_id", "order_id", "id"],
    ),
    (
        "return_requests",
        ["ledger_id", "order_id", "order_line_id"],
        "purchase_order_lines",
        ["ledger_id", "order_id", "id"],
    ),
    (
        "purchase_reviews",
        ["ledger_id", "order_id", "contract_id"],
        "purchase_contract_versions",
        ["ledger_id", "order_id", "id"],
    ),
    (
        "purchase_orders",
        ["ledger_id", "id", "generated_contract_id"],
        "purchase_contract_versions",
        ["ledger_id", "order_id", "id"],
    ),
    (
        "purchase_orders",
        ["ledger_id", "id", "ordered_contract_id"],
        "purchase_contract_versions",
        ["ledger_id", "order_id", "id"],
    ),
    (
        "bom_lines",
        ["bom_version_id", "parent_line_id"],
        "bom_lines",
        ["bom_version_id", "id"],
    ),
    (
        "bom_run_lines",
        ["ledger_id", "run_id", "parent_line_id"],
        "bom_run_lines",
        ["ledger_id", "run_id", "id"],
    ),
]
IMMUTABLE = {
    "purchase_contract_versions": [
        "ledger_id",
        "order_id",
        "version_no",
        "content_signature",
        "header_snapshot",
        "lines_snapshot",
        "total_amount",
    ],
    "bom_versions": [
        "bom_id",
        "version_no",
        "base_output_quantity",
        "content_signature",
    ],
    "warehouse_feedbacks": [
        "ledger_id",
        "order_line_id",
        "production_line_id",
        "task_id",
        "kind",
        "source_revision",
        "received_quantity",
        "inspected_quantity",
        "qualified_quantity",
        "abnormal_quantity",
        "source_snapshot",
        "as_of",
    ],
    "inventory_snapshots": [
        "ledger_id",
        "item_id",
        "source_app",
        "warehouse_external_id",
        "source_revision",
        "qualified_on_hand",
        "reserved_quantity",
        "pending_inspection_quantity",
        "as_of",
    ],
    "imported_snapshots": [
        "kind",
        "source_key",
        "source_revision",
        "content_signature",
        "payload",
    ],
}


def forward(apps, schema_editor):
    Revision = apps.get_model("procurement_management_api", "AppConfigurationRevision")
    for key in ["business-roles", "snapshot-imports", "workspace-preferences"]:
        Revision.objects.get_or_create(key=key, defaults={"revision": 1})
    if schema_editor.connection.vendor != "postgresql":
        return
    quote = schema_editor.quote_name
    for index, (table, columns, parent, targets) in enumerate(FOREIGN_KEYS):
        name = f"pm_composite_fk_{index:02d}"
        schema_editor.execute(
            f"ALTER TABLE {quote(table)} ADD CONSTRAINT {quote(name)} FOREIGN KEY ({', '.join(map(quote, columns))}) REFERENCES {quote(parent)} ({', '.join(map(quote, targets))}) DEFERRABLE INITIALLY DEFERRED"
        )
    for table, columns in IMMUTABLE.items():
        fields_new = ", ".join("NEW." + quote(x) for x in columns)
        fields_old = ", ".join("OLD." + quote(x) for x in columns)
        function = "pm_immutable_" + table
        schema_editor.execute(
            f"CREATE FUNCTION {quote(function)}() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF ROW({fields_new}) IS DISTINCT FROM ROW({fields_old}) THEN RAISE EXCEPTION 'immutable snapshot: {table}' USING ERRCODE = '23514'; END IF; RETURN NEW; END $$"
        )
        schema_editor.execute(
            f"CREATE TRIGGER pm_immutable BEFORE UPDATE ON {quote(table)} FOR EACH ROW EXECUTE FUNCTION {quote(function)}()"
        )


def backward(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    quote = schema_editor.quote_name
    for table in IMMUTABLE:
        schema_editor.execute(f"DROP TRIGGER IF EXISTS pm_immutable ON {quote(table)}")
        schema_editor.execute(
            f"DROP FUNCTION IF EXISTS {quote('pm_immutable_' + table)}()"
        )
    for index, (table, _, _, _) in reversed(list(enumerate(FOREIGN_KEYS))):
        schema_editor.execute(
            f"ALTER TABLE {quote(table)} DROP CONSTRAINT IF EXISTS {quote(f'pm_composite_fk_{index:02d}')}"
        )


class Migration(migrations.Migration):
    dependencies = [
        (
            "procurement_management_api",
            "0002_attachment_bomdefinition_catalogproduct_ledger_and_more",
        )
    ]
    operations = [migrations.RunPython(forward, backward)]
