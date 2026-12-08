from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("dev_management_api", "0018_auditlog_detail_version"),
    ]

    operations = [
        migrations.DeleteModel(name="AppExampleHistory"),
        migrations.DeleteModel(name="AppExampleRecord"),
    ]
