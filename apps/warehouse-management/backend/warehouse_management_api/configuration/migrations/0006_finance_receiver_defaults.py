from django.db import migrations
from django.db.models import Max


def fill_missing(apps, schema_editor):
    Company = apps.get_model('warehouse_companies', 'WarehouseCompany')
    Field = apps.get_model('warehouse_configuration', 'MovementListField')
    alias = schema_editor.connection.alias
    for company_id in Company.objects.using(alias).values_list('pk', flat=True):
        fields = Field.objects.using(alias).filter(company_id=company_id)
        if fields.filter(field_key='receiverName').exists():
            continue
        position = fields.aggregate(value=Max('sort_order'))['value'] or 0
        Field.objects.using(alias).create(
            company_id=company_id, field_key='receiverName', source_key='receiverName',
            label='领料人', description='Excel截图字段；单据级，经办人员描述快照',
            enabled=True, sort_order=position + 1,
        )


class Migration(migrations.Migration):
    dependencies = [('warehouse_configuration', '0005_finance_loss_quantity_defaults')]
    operations = [migrations.RunPython(fill_missing, migrations.RunPython.noop)]
