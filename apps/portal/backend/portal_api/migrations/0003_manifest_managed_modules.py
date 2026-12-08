from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("portal_api", "0002_activate_product_archive")]

    operations = [
        migrations.AddField(
            model_name="portalmodule",
            name="icon",
            field=models.CharField(blank=True, default="PanelsTopLeft", max_length=64),
        ),
        migrations.AddField(
            model_name="portalmodule",
            name="is_registered",
            field=models.BooleanField(db_index=True, default=False),
        ),
        migrations.AddField(
            model_name="portalmodule",
            name="manifest_revision",
            field=models.CharField(blank=True, db_index=True, default="", max_length=64),
        ),
    ]
