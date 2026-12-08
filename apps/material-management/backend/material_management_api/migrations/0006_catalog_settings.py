from django.db import migrations


def seed(apps, schema_editor):
    Settings=apps.get_model('material_management_api','CatalogSettings')
    Settings.objects.get_or_create(pk=1,defaults={'dictionaries':{
        'materialCategory':['组件','零件','原材料'],'supplyType':['自制','外购','委外'],
        'workshopProcess':['钣金下料','钣金折弯','钣金五金','钣金焊接','钣金喷塑','木工','装配']}})


class Migration(migrations.Migration):
    dependencies=[('material_management_api','0005_bom_catalogsettings_initialcatalogimport_material_and_more')]
    operations=[migrations.RunPython(seed,migrations.RunPython.noop)]
