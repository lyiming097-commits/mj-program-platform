from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("maijie_mall_api", "0051_mallpricepreference_display_durations"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="mallpricepreference",
            name="settings_unlocked_at",
        ),
        migrations.RemoveField(
            model_name="mallpricepreference",
            name="settings_unlocked_until",
        ),
    ]
