from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("portal_api", "0003_manifest_managed_modules")]

    operations = [
        migrations.DeleteModel(name="PortalModuleAccess"),
        migrations.RemoveField(model_name="portalmodule", name="visibility"),
    ]
