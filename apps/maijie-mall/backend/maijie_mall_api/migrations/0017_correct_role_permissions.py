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

PRODUCT_MANAGER_PERMISSIONS = SALESPERSON_PERMISSIONS | {
    "product.admin",
    "product.cost.view",
    "product.purchase.view",
    "product.remark.view",
    "product.supplier.view",
    "temp_product.review",
}

PROJECT_MANAGER_PERMISSIONS = SALESPERSON_PERMISSIONS | {"solution.review"}


def correct_role_permissions(apps, _schema_editor):
    Permission = apps.get_model("maijie_mall_api", "Permission")
    Role = apps.get_model("maijie_mall_api", "Role")

    Permission.objects.filter(code="product.edit").delete()

    product_manager = Role.objects.filter(code="product_manager", status="active").first()
    if product_manager:
        product_manager.permissions.set(
            Permission.objects.filter(code__in=PRODUCT_MANAGER_PERMISSIONS)
        )

    project_manager = Role.objects.filter(code="project_manager", status="active").first()
    if project_manager:
        project_manager.permissions.set(
            Permission.objects.filter(code__in=PROJECT_MANAGER_PERMISSIONS)
        )

    admin = Role.objects.filter(code="admin", status="active").first()
    if admin:
        admin.permissions.set(Permission.objects.all())


class Migration(migrations.Migration):
    dependencies = [("maijie_mall_api", "0016_align_role_permissions")]
    operations = [migrations.RunPython(correct_role_permissions, migrations.RunPython.noop)]
