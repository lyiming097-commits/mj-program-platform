from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("production_order_new_api", "0038_salesexpenserecord_owner"),
    ]

    operations = [
        migrations.AddField(
            model_name="salesorderrecord",
            name="archived_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="salesorderrecord",
            name="archived_by_id",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="salesorderrecord",
            name="archived_by_name",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
    ]
