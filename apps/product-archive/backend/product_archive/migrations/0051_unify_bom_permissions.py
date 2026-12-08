from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0050_product_optional_groups"),
    ]

    operations = [
        migrations.RenameModel(
            old_name="ProductArchiveBaseBomMaintenancePermission",
            new_name="ProductArchiveBomPermission",
        ),
        migrations.RenameField(
            model_name="productarchivebompermission",
            old_name="scopes",
            new_name="administrator_scopes",
        ),
        migrations.AddField(
            model_name="productarchivebompermission",
            name="viewer_scopes",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AlterModelTable(
            name="productarchivebompermission",
            table="product_archive_bom_permission",
        ),
    ]
