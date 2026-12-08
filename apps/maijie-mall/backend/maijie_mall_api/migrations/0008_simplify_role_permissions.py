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


def update_role_permissions(apps, _schema_editor):
    Permission = apps.get_model("maijie_mall_api", "Permission")
    Role = apps.get_model("maijie_mall_api", "Role")
    RoleAssignmentRule = apps.get_model("maijie_mall_api", "RoleAssignmentRule")

    catalog_permission, _ = Permission.objects.update_or_create(
        code="catalog.admin",
        defaults={
            "name": "商城类目设置",
            "type": "menu",
            "sort_order": 14,
        },
    )

    active_specs = {
        "salesperson": ("业务员", SALESPERSON_PERMISSIONS),
        "product_manager": (
            "商品管理员",
            set(Permission.objects.exclude(code__in={"system.menu", "catalog.admin"}).values_list("code", flat=True)),
        ),
        "admin": ("商城管理员", set(Permission.objects.values_list("code", flat=True))),
    }
    for code, (name, permission_codes) in active_specs.items():
        role, _ = Role.objects.update_or_create(
            code=code,
            defaults={"name": name, "status": "active"},
        )
        role.permissions.set(Permission.objects.filter(code__in=permission_codes))

    retired_roles = Role.objects.filter(code__in={"manager", "viewer"})
    RoleAssignmentRule.objects.filter(role__in=retired_roles).delete()
    retired_roles.update(status="inactive")
    for role in retired_roles:
        role.permissions.clear()


class Migration(migrations.Migration):
    dependencies = [("maijie_mall_api", "0007_recalculate_solution_total_cost")]
    operations = [migrations.RunPython(update_role_permissions, migrations.RunPython.noop)]
