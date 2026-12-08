from django.db import migrations, models
import django.db.models.deletion


def keep_one_standard_bom_per_product(apps, schema_editor):
    Version = apps.get_model("product_archive", "ProductArchiveStandardBomVersion")
    product_ids = Version.objects.order_by().values_list("product_id", flat=True).distinct()
    for product_id in product_ids.iterator():
        versions = Version.objects.filter(product_id=product_id)
        keep = (
            versions.filter(status="active", deleted_at__isnull=True).order_by("-updated_at", "-id").first()
            or versions.filter(deleted_at__isnull=True).order_by("-updated_at", "-id").first()
            or versions.order_by("-updated_at", "-id").first()
        )
        if keep is not None:
            versions.exclude(pk=keep.pk).delete()


class Migration(migrations.Migration):

    atomic = False

    dependencies = [
        ("product_archive", "0023_standard_bom_structure"),
    ]

    operations = [
        migrations.RunPython(
            keep_one_standard_bom_per_product,
            migrations.RunPython.noop,
            atomic=True,
        ),
        migrations.RemoveConstraint(
            model_name="productarchivestandardbomversion",
            name="uq_pa_std_bom_product_version",
        ),
        migrations.RemoveConstraint(
            model_name="productarchivestandardbomversion",
            name="uq_pa_std_bom_active_product",
        ),
        migrations.RemoveIndex(
            model_name="productarchivestandardbomversion",
            name="idx_pa_std_bom_product_status",
        ),
        migrations.RemoveIndex(
            model_name="productarchivestandardbomversion",
            name="idx_pa_std_bom_deleted_id",
        ),
        migrations.RemoveIndex(
            model_name="productarchivestandardbomnode",
            name="idx_pa_std_bom_node_tree",
        ),
        migrations.RemoveField(
            model_name="productarchivestandardbomversion",
            name="activated_at",
        ),
        migrations.RemoveField(
            model_name="productarchivestandardbomversion",
            name="deleted_at",
        ),
        migrations.RemoveField(
            model_name="productarchivestandardbomversion",
            name="name",
        ),
        migrations.RemoveField(
            model_name="productarchivestandardbomversion",
            name="source_type",
        ),
        migrations.RemoveField(
            model_name="productarchivestandardbomversion",
            name="status",
        ),
        migrations.RemoveField(
            model_name="productarchivestandardbomversion",
            name="version_code",
        ),
        migrations.AlterField(
            model_name="productarchivestandardbomversion",
            name="product",
            field=models.OneToOneField(
                db_column="product_code",
                on_delete=django.db.models.deletion.CASCADE,
                related_name="standard_bom",
                to="product_archive.productarchiveproduct",
                to_field="code",
            ),
        ),
        migrations.RenameModel(
            old_name="ProductArchiveStandardBomVersion",
            new_name="ProductArchiveStandardBom",
        ),
        migrations.AlterModelOptions(
            name="productarchivestandardbom",
            options={"ordering": ["product_id"]},
        ),
        migrations.AlterModelTable(
            name="productarchivestandardbom",
            table="product_archive_standard_bom",
        ),
        migrations.RenameField(
            model_name="productarchivestandardbomnode",
            old_name="version",
            new_name="bom",
        ),
        migrations.AlterField(
            model_name="productarchivestandardbomnode",
            name="bom",
            field=models.ForeignKey(
                db_column="bom_id",
                on_delete=django.db.models.deletion.CASCADE,
                related_name="nodes",
                to="product_archive.productarchivestandardbom",
            ),
        ),
        migrations.AddIndex(
            model_name="productarchivestandardbomnode",
            index=models.Index(fields=["bom", "parent", "sort_order"], name="idx_pa_std_bom_node_tree"),
        ),
    ]
