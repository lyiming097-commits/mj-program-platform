from django.db import migrations
from django.db.models import Max


def fill_missing(apps, schema_editor):
    Company = apps.get_model('warehouse_companies', 'WarehouseCompany')
    Field = apps.get_model('warehouse_configuration', 'MovementListField')
    alias = schema_editor.connection.alias
    for company_id in Company.objects.using(alias).values_list('pk', flat=True):
        fields = Field.objects.using(alias).filter(company_id=company_id)
        if fields.filter(field_key='sourceDocumentTypeName').exists():
            continue
        position = fields.aggregate(value=Max('sort_order'))['value'] or 0
        Field.objects.using(alias).create(
            company_id=company_id, field_key='sourceDocumentTypeName',
            source_key='sourceDocumentTypeName', label='来源单据类型（快照）',
            description='Excel截图字段；单据级，保留来源原始类型名称',
            enabled=True, sort_order=position + 1,
        )


class Migration(migrations.Migration):
    dependencies = [('warehouse_configuration', '0003_finance_feeding_defaults')]
    operations = [migrations.RunPython(fill_missing, migrations.RunPython.noop)]
