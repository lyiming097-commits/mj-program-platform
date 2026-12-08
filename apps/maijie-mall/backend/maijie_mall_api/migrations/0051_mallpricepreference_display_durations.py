from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("maijie_mall_api", "0050_mallpriceaccesssetting_encrypted_password"),
    ]

    operations = [
        migrations.AddField(
            model_name="mallpricepreference",
            name="display_durations_minutes",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
