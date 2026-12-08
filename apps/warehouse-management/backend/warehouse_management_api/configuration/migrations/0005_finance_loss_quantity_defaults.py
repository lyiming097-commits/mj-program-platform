from django.db import migrations
from django.db.models import Max


def fill_missing(apps, schema_editor):
    Company = apps.get_model('warehouse_companies', 'WarehouseCompany')
    Field = apps.get_model('warehouse_configuration', 'MovementListField')
    alias = schema_editor.connection.alias
    for company_id in Company.objects.using(alias).values_list('pk', flat=True):
        fields = Field.objects.using(alias).filter(company_id=company_id)
        if fields.filter(field_key='lossQuantity').exists():
            continue
        position = fields.aggregate(value=Max('sort_order'))['value'] or 0
        Field.objects.using(alias).create(
            company_id=company_id, field_key='lossQuantity', source_key='lossQuantity',
            label='损耗数量（来源）', description='Excel截图字段；明细级，不参与自动耗用计算',
            enabled=True, sort_order=position + 1,
        )


class Migration(migrations.Migration):
    dependencies = [('warehouse_configuration', '0004_finance_source_type_defaults')]
    operations = [migrations.RunPython(fill_missing, migrations.RunPython.noop)]
