from django.db import migrations, models


def backfill_bom_source_snapshots(apps, schema_editor):
    BomRun = apps.get_model("procurement_management_api", "BomRun")
    BomRunLine = apps.get_model("procurement_management_api", "BomRunLine")
    Item = apps.get_model("procurement_management_api", "Item")

    for run in BomRun.objects.select_related(
        "bom_version__bom__product_item", "task_product"
    ).iterator():
        version = run.bom_version
        product_item = None
        if version is not None and version.bom_id:
            product_item = version.bom.product_item
        if product_item is None and run.task_product.item_id:
            product_item = Item.objects.filter(pk=run.task_product.item_id).first()

        source_lines = []
        old_lines = {}
        if version is not None:
            old_lines = {
                str(line.pk): line
                for line in version.lines.all().order_by("line_no", "id")
            }
            for line in old_lines.values():
                source_lines.append({
                    "sourceNodeId": str(line.pk),
                    "lineNo": line.line_no,
                    "parentSourceNodeId": str(line.parent_line_id) if line.parent_line_id else None,
                    "levelPath": line.level_path,
                    "itemCode": line.item_code,
                    "itemName": line.item_name,
                    "model": line.model,
                    "brand": line.brand,
                    "unit": line.unit,
                    "quantity": str(line.quantity),
                    "sourceType": line.source_type,
                })

        run.source_product_code = getattr(product_item, "code", "") or ""
        run.source_bom_revision = (
            f"legacy-v{version.version_no}" if version is not None else ""
        )
        run.source_cache_status = "historical"
        run.bom_source_snapshot = {
            "source": "procurement-local-legacy",
            "productArchiveId": None,
            "kingdeeCode": run.source_product_code,
            "revision": run.source_bom_revision,
            "contentSignature": getattr(version, "content_signature", "") or "",
            "baseOutputQuantity": str(getattr(version, "base_output_quantity", "") or ""),
            "lines": source_lines,
        }
        run.save(update_fields=[
            "source_product_code",
            "source_bom_revision",
            "source_cache_status",
            "bom_source_snapshot",
        ])

        for line in BomRunLine.objects.filter(run_id=run.pk).select_related("bom_line"):
            source = line.bom_line
            line.source_node_id = str(source.pk) if source is not None else ""
            line.source_level_path = getattr(source, "level_path", "") or ""
            line.source_snapshot = {
                "sourceNodeId": line.source_node_id,
                "levelPath": line.source_level_path,
                "itemCode": line.item_code,
                "itemName": line.item_name,
                "model": line.model,
                "brand": line.brand,
                "unit": line.unit,
                "quantity": str(line.quantity),
                "sourceType": line.source_type,
            }
            line.save(update_fields=["source_node_id", "source_level_path", "source_snapshot"])


class Migration(migrations.Migration):
    dependencies = [
        ("procurement_management_api", "0012_paymentrequestline_expense_allocation"),
    ]

    operations = [
        migrations.AddField(
            model_name="bomrun",
            name="bom_source_snapshot",
            field=models.JSONField(default=dict),
        ),
        migrations.AddField(
            model_name="bomrun",
            name="source_bom_revision",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="bomrun",
            name="source_cache_status",
            field=models.CharField(default="fresh", max_length=16),
        ),
        migrations.AddField(
            model_name="bomrun",
            name="source_product_archive_id",
            field=models.PositiveBigIntegerField(null=True),
        ),
        migrations.AddField(
            model_name="bomrun",
            name="source_product_code",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="bomrunline",
            name="source_level_path",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="bomrunline",
            name="source_node_id",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="bomrunline",
            name="source_snapshot",
            field=models.JSONField(default=dict),
        ),
        migrations.RunPython(backfill_bom_source_snapshots, migrations.RunPython.noop),
        migrations.RemoveField(model_name="bomrunline", name="bom_line"),
        migrations.RemoveField(model_name="bomrun", name="bom_version"),
        migrations.DeleteModel(name="BomLine"),
        migrations.DeleteModel(name="BomVersion"),
        migrations.DeleteModel(name="BomDefinition"),
    ]

