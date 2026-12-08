from django.db import migrations


MODULE_ID = "product-archive"
MODULE_PATH = "/product-archive/"


def activate_product_archive(apps, schema_editor):
    portal_module = apps.get_model("portal_api", "PortalModule")
    module, created = portal_module.objects.get_or_create(
        module_id=MODULE_ID,
        defaults={
            "label": "产品档案",
            "description": "产品资料、参数、证书管理",
            "path": MODULE_PATH,
            "status": "active",
            "sort_order": 30,
        },
    )
    if created:
        return

    update_fields = []
    if not module.path:
        module.path = MODULE_PATH
        update_fields.append("path")
    if module.status == "planned":
        module.status = "active"
        update_fields.append("status")
    if update_fields:
        module.save(update_fields=[*update_fields, "updated_at"])


def deactivate_product_archive(apps, schema_editor):
    portal_module = apps.get_model("portal_api", "PortalModule")
    module = portal_module.objects.filter(module_id=MODULE_ID).first()
    if module is None or module.path != MODULE_PATH or module.status != "active":
        return
    module.path = ""
    module.status = "planned"
    module.save(update_fields=["path", "status", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [("portal_api", "0001_initial")]

    operations = [
        migrations.RunPython(activate_product_archive, reverse_code=deactivate_product_archive),
    ]
