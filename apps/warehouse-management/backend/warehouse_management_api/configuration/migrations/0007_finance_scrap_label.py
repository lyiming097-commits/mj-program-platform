from django.db import migrations


def correct_builtin_label(apps, schema_editor):
    # Only the exact default introduced in 0002 is corrected. Preserve names
    # customized by users, ordering, visibility, timestamps and revisions.
    Field = apps.get_model('warehouse_configuration', 'MovementListField')
    Field.objects.using(schema_editor.connection.alias).filter(
        field_key='scrapQuantity', source_key='scrapQuantity', label='损耗数量',
        description='Excel截图字段；明细级，按真实值查询',
    ).update(label='报废数量')


class Migration(migrations.Migration):
    dependencies = [('warehouse_configuration', '0006_finance_receiver_defaults')]
    operations = [migrations.RunPython(correct_builtin_label, migrations.RunPython.noop)]
