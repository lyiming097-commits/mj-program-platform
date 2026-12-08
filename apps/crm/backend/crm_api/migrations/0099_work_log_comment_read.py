from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0098_builtin_not_attending_group")]
    operations = [
        migrations.AddField(
            model_name="crmworklogcommentrecipient",
            name="read_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
