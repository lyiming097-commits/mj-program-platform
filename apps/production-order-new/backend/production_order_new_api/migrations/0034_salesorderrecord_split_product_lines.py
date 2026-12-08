import copy

from django.db import migrations, models


def _product_lines(details):
    rows = details.get("productLines") if isinstance(details, dict) else None
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def _normalize_rows(rows, details):
    contract_lines = {
        str(line.get("id") or "").strip(): line
        for line in _product_lines(details)
        if str(line.get("id") or "").strip()
    }
    normalized = []
    for raw_row in rows if isinstance(rows, list) else []:
        if not isinstance(raw_row, dict):
            continue
        row = copy.deepcopy(raw_row)
        source_id = str(row.get("sourceContractLineId") or "").strip()
        source = contract_lines.get(source_id)
        existing_snapshot = row.get("sourceContractLineSnapshot")
        if source is not None:
            row["sourceGroup"] = "contract"
            row["sourceContractLineSnapshot"] = copy.deepcopy(source)
        else:
            row["sourceGroup"] = "other"
            if not isinstance(existing_snapshot, dict):
                existing_snapshot = {"id": source_id} if source_id else {}
            row["sourceContractLineSnapshot"] = copy.deepcopy(existing_snapshot)
        normalized.append(row)
    return normalized


def move_split_lines_forward(apps, schema_editor):
    SalesOrderRecord = apps.get_model("production_order_new_api", "SalesOrderRecord")
    for order in SalesOrderRecord.objects.all().iterator():
        details = dict(order.details) if isinstance(order.details, dict) else {}
        rows = _normalize_rows(details.get("splitProductLines"), details)
        details["splitProductLines"] = copy.deepcopy(rows)
        order.split_product_lines = rows
        order.details = details
        order.save(update_fields=["split_product_lines", "details"])


def move_split_lines_backward(apps, schema_editor):
    SalesOrderRecord = apps.get_model("production_order_new_api", "SalesOrderRecord")
    for order in SalesOrderRecord.objects.all().iterator():
        details = dict(order.details) if isinstance(order.details, dict) else {}
        rows = order.split_product_lines if isinstance(order.split_product_lines, list) else []
        details["splitProductLines"] = copy.deepcopy(rows)
        order.details = details
        order.save(update_fields=["details"])


class Migration(migrations.Migration):
    dependencies = [
        ("production_order_new_api", "0033_sales_record_persistence"),
    ]

    operations = [
        migrations.AddField(
            model_name="salesorderrecord",
            name="split_product_lines",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.RunPython(move_split_lines_forward, move_split_lines_backward),
    ]
