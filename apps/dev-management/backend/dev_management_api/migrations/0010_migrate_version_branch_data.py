from importlib import import_module

from django.db import migrations


data_migration = import_module(
    'dev_management_api.migrations.0009_version_branch_sources'
)


class Migration(migrations.Migration):

    dependencies = [
        ('dev_management_api', '0009_version_branch_sources'),
    ]

    operations = [
        migrations.RunPython(
            data_migration.migrate_version_branches,
            data_migration.reverse_version_types,
        ),
    ]
