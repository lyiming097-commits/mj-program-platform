from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('dev_management_api', '0010_migrate_version_branch_data'),
    ]

    operations = [
        migrations.AddIndex(
            model_name='versionbranch',
            index=models.Index(fields=['product_scope_key', 'status'], name='idx_dev_ver_branch_scope'),
        ),
        migrations.AddConstraint(
            model_name='versionbranch',
            constraint=models.UniqueConstraint(
                fields=('product_scope_key',),
                condition=models.Q(branch_type='main', status='active') & ~models.Q(product_scope_key=''),
                name='uniq_dev_active_main_scope',
            ),
        ),
        migrations.AddConstraint(
            model_name='versionbranch',
            constraint=models.UniqueConstraint(
                fields=('product_scope_key', 'name'),
                condition=models.Q(status='active') & ~models.Q(product_scope_key=''),
                name='uniq_dev_active_branch_name',
            ),
        ),
    ]
