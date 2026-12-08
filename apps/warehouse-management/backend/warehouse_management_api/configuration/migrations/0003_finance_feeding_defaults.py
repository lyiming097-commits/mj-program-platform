from django.db import migrations
from django.db.models import Max


def fill_missing(apps, schema_editor):
    Company=apps.get_model('warehouse_companies','WarehouseCompany')
    Field=apps.get_model('warehouse_configuration','MovementListField')
    alias=schema_editor.connection.alias
    for company_id in Company.objects.using(alias).values_list('pk',flat=True):
        position=Field.objects.using(alias).filter(company_id=company_id).aggregate(value=Max('sort_order'))['value'] or 0
        for key,label in [('requiredQuantity','投料需求数量（来源）'),('plannedIssueQuantity','计划发料数量（来源）')]:
            if Field.objects.using(alias).filter(company_id=company_id,field_key=key).exists():continue
            position+=1
            Field.objects.using(alias).create(company_id=company_id,field_key=key,source_key=key,label=label,
                description='Excel截图字段；明细级，按真实值查询',enabled=True,sort_order=position)


class Migration(migrations.Migration):
    dependencies=[('warehouse_configuration','0002_finance_field_defaults')]
    operations=[migrations.RunPython(fill_missing,migrations.RunPython.noop)]
