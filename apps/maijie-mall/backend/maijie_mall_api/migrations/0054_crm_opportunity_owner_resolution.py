from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("maijie_mall_api", "0053_category_introduction_media"),
    ]

    operations = [
        migrations.AlterField(
            model_name="opportunity",
            name="owner",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="opportunities",
                to="maijie_mall_api.appuser",
            ),
        ),
        migrations.AddField(
            model_name="opportunity",
            name="crm_owner_override",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="crm_owner_overrides",
                to="maijie_mall_api.appuser",
            ),
        ),
        migrations.AddField(
            model_name="opportunity",
            name="crm_owner_name",
            field=models.CharField(blank=True, default="", max_length=200),
        ),
    ]
