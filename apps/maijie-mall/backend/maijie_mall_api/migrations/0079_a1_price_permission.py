from django.db import migrations


def seed_access(apps, _schema_editor):
    Permission = apps.get_model("maijie_mall_api", "Permission")
    Role = apps.get_model("maijie_mall_api", "Role")
    permission, _ = Permission.objects.update_or_create(
        code="solution.a1.edit", defaults={
            "name": "维护 A1 单价", "type": "action", "resource": "solution", "action": "a1.edit",
            "sort_order": 81,
            "description": "在已有业务访问和编辑范围内维护方案、模板及临时产品 A1，不授予 A0/BOM 或权限管理能力。",
        },
    )
    role, _ = Role.objects.get_or_create(
        code="a1_price_editor", defaults={"name": "A1 核价员", "status": "active"},
    )
    role.permissions.add(permission)
    admin = Role.objects.filter(code="admin").first()
    if admin:
        admin.permissions.add(permission)


class Migration(migrations.Migration):
    dependencies = [("maijie_mall_api", "0078_temp_product_import_fingerprint")]
    operations = [migrations.RunPython(seed_access, migrations.RunPython.noop)]
