from django.db import migrations


def align_role_permissions(apps, _schema_editor):
    Permission = apps.get_model("maijie_mall_api", "Permission")
    Role = apps.get_model("maijie_mall_api", "Role")
    permission, _ = Permission.objects.update_or_create(
        code="temp_product.review",
        defaults={
            "name": "审核商品转正",
            "type": "action",
            "sort_order": 19,
        },
    )
    for role in Role.objects.exclude(code="product_manager"):
        role.permissions.remove(permission)
    product_manager = Role.objects.filter(code="product_manager", status="active").first()
    if product_manager:
        product_manager.permissions.add(permission)


def remove_review_permission(apps, _schema_editor):
    Permission = apps.get_model("maijie_mall_api", "Permission")
    Permission.objects.filter(code="temp_product.review").delete()


class Migration(migrations.Migration):
    dependencies = [("maijie_mall_api", "0015_recalculate_solution_totals_by_classroom")]
    operations = [migrations.RunPython(align_role_permissions, remove_review_permission)]
