"""Keep independent feature migrations independently deployable."""
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ('procurement_management_api', '0102_supplier_return_controls'),
        ('procurement_management_api', '0103_production_master_sources'),
    ]
    operations = []
