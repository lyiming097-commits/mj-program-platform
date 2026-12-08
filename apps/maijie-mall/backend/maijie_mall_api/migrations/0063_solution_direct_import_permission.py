from django.db import migrations


PERMISSION_CODE = "solution.direct_import"
ROLE_CODE = "solution_direct_importer"


def seed_direct_import_role(apps, _schema_editor):
    Permission = apps.get_model("maijie_mall_api", "Permission")
    Role = apps.get_model("maijie_mall_api", "Role")

    permission, _ = Permission.objects.update_or_create(
        code=PERMISSION_CODE,
        defaults={
            "name": "方案 Excel 直接录入",
            "type": "action",
            "resource": "solution",
            "action": "direct_import",
            "description": "允许在方案 Excel 导入时跳过商品匹配，按表格内容直接录入。",
            "sort_order": 22,
        },
    )
    role, _ = Role.objects.update_or_create(
        code=ROLE_CODE,
        defaults={
            "name": "方案直接录入员",
            "description": "允许使用方案 Excel 直接录入模式。",
            "status": "active",
        },
    )
    role.permissions.set([permission])
    # Keep the dedicated role narrow, while making the capability available
    # to the existing Mall administrator role as required by the UI/API
    # contract.  ``admin`` already receives every permission in the seed
    # migration, but that happened before this permission existed.
    admin = Role.objects.filter(code="admin").first()
    if admin:
        admin.permissions.add(permission)


class Migration(migrations.Migration):
    dependencies = [("maijie_mall_api", "0062_editable_anomaly_reviews")]

    operations = [migrations.RunPython(seed_direct_import_role, migrations.RunPython.noop)]
