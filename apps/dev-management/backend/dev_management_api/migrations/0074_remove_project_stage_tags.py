from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0073_custom_catalog_soft_delete")]

    operations = [
        migrations.RemoveField(model_name="projecttemplatestage", name="tag"),
        migrations.RemoveField(model_name="projectstage", name="tag"),
        migrations.DeleteModel(name="ProjectStageTag"),
    ]
