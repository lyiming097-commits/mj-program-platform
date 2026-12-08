from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0077_sales_territories")]
    operations = [
        migrations.AddField(model_name="employee", name="pinyin", field=models.TextField(blank=True, default="")),
        migrations.AddField(model_name="employee", name="pinyin_initials", field=models.TextField(blank=True, default="")),
    ]
