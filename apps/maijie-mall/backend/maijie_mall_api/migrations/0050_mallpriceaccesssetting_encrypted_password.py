from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("maijie_mall_api", "0049_mallpriceaccesssetting_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="mallpriceaccesssetting",
            name="encrypted_password",
            field=models.TextField(blank=True),
        ),
    ]
