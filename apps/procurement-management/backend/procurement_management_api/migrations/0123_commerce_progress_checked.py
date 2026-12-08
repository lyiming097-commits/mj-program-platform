from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('procurement_management_api', '0122_commerce_line_progress')]
    operations = [migrations.AddField(model_name='commercesource', name='progress_checked_at', field=models.DateTimeField(null=True, db_index=True))]
