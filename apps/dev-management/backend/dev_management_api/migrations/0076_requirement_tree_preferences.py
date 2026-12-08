from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0075_external_people")]

    operations = [
        migrations.AddField(
            model_name="appuserpreference",
            name="requirement_tree_settings",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
