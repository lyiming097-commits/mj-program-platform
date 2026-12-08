from django.db import migrations


SALESPERSON_PERMISSIONS = {
    "mall.menu",
    "cart.menu",
    "opportunity.menu",
    "opportunity.edit",
    "solution.edit",
    "solution.export",
    "task.menu",
    "temp_product.edit",
}

PRODUCT_MANAGEMENT_PERMISSIONS = {
    "product.admin",
    "product.edit",
    "product.cost.view",
    "product.purchase.view",
    "product.remark.view",
    "product.supplier.view",
}


def restrict_mall_admin(apps, _schema_editor):
    Permission = apps.get_model("maijie_mall_api", "Permission")
    Role = apps.get_model("maijie_mall_api", "Role")
    role = Role.objects.filter(code="admin", status="active").first()
    if role:
        role.permissions.set(Permission.objects.filter(
            code__in=SALESPERSON_PERMISSIONS | PRODUCT_MANAGEMENT_PERMISSIONS,
        ))


def restore_mall_admin(apps, _schema_editor):
    Permission = apps.get_model("maijie_mall_api", "Permission")
    Role = apps.get_model("maijie_mall_api", "Role")
    role = Role.objects.filter(code="admin", status="active").first()
    if role:
        role.permissions.set(Permission.objects.all())


class Migration(migrations.Migration):
    dependencies = [("maijie_mall_api", "0011_solution_versions_start_at_zero")]
    operations = [migrations.RunPython(restrict_mall_admin, restore_mall_admin)]
