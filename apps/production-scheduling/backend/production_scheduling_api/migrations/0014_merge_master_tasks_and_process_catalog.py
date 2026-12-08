"""Keep independent feature migrations independently deployable."""
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ('production_scheduling_api', '0012_process_material_catalog'),
        ('production_scheduling_api', '0013_master_tasks'),
    ]
    operations = []
