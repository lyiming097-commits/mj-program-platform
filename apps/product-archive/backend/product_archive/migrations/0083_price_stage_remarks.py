from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("product_archive", "0082_bom_material_timing")]
    operations = [
        migrations.AddField(model_name="productarchivepricemodification", name="remarks", field=models.JSONField(default=dict)),
        migrations.AddField(model_name="productarchivepricesubmission", name="remarks", field=models.JSONField(default=dict)),
        migrations.AddField(model_name="productarchivepricesubmission", name="draft_remarks", field=models.JSONField(default=dict)),
    ]
