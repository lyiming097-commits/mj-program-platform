from django.db import migrations, models


FIELD_PERMISSION_RANK = {"hidden": 0, "readonly": 1, "edit": 2}
CATEGORY_ALIAS_KEYS = ("levelOne", "levelTwo", "category")


def strongest_permission(values):
    best = "hidden"
    for value in values:
        permission = value if value in FIELD_PERMISSION_RANK else "hidden"
        if FIELD_PERMISSION_RANK[permission] > FIELD_PERMISSION_RANK[best]:
            best = permission
    return best


def forwards(apps, schema_editor):
    ProductArchiveProduct = apps.get_model("product_archive", "ProductArchiveProduct")
    ProductArchiveFieldPermissionGroup = apps.get_model("product_archive", "ProductArchiveFieldPermissionGroup")

    for product in ProductArchiveProduct.objects.all().iterator():
        payload = dict(product.payload or {})
        domain = str(payload.get("productDomain") or payload.get("levelOne") or product.product_domain or "").strip()
        payload.pop("levelOne", None)
        payload["productDomain"] = domain
        product.product_domain = domain
        product.payload = payload
        product.save(update_fields=["product_domain", "payload", "updated_at"])

    for group in ProductArchiveFieldPermissionGroup.objects.all().iterator():
        scopes = dict(group.scopes or {})
        if "managedDomains" not in scopes and "managedCategories" in scopes:
            scopes["managedDomains"] = scopes.get("managedCategories")
        scopes.pop("managedCategories", None)

        permissions = dict(group.field_permissions or {})
        alias_values = [
            permissions.get(key)
            for key in CATEGORY_ALIAS_KEYS
            if permissions.get(key) not in (None, "")
        ]
        if alias_values and permissions.get("categoryInfo") in (None, ""):
            permissions["categoryInfo"] = strongest_permission(alias_values)
        for key in CATEGORY_ALIAS_KEYS:
            permissions.pop(key, None)

        group.scopes = scopes
        group.field_permissions = permissions
        group.save(update_fields=["scopes", "field_permissions", "updated_at"])


def backwards(apps, schema_editor):
    ProductArchiveProduct = apps.get_model("product_archive", "ProductArchiveProduct")
    ProductArchiveFieldPermissionGroup = apps.get_model("product_archive", "ProductArchiveFieldPermissionGroup")

    for product in ProductArchiveProduct.objects.all().iterator():
        payload = dict(product.payload or {})
        domain = str(payload.get("productDomain") or product.product_domain or "").strip()
        payload.pop("productDomain", None)
        payload["levelOne"] = domain
        product.product_domain = domain
        product.payload = payload
        product.save(update_fields=["product_domain", "payload", "updated_at"])

    for group in ProductArchiveFieldPermissionGroup.objects.all().iterator():
        scopes = dict(group.scopes or {})
        if "managedCategories" not in scopes and "managedDomains" in scopes:
            scopes["managedCategories"] = scopes.get("managedDomains")
        scopes.pop("managedDomains", None)
        group.scopes = scopes
        group.save(update_fields=["scopes", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0006_split_product_parameters"),
    ]

    operations = [
        migrations.RenameField(
            model_name="productarchiveproduct",
            old_name="level_one",
            new_name="product_domain",
        ),
        migrations.AlterField(
            model_name="productarchiveproduct",
            name="product_domain",
            field=models.CharField(blank=True, db_index=True, max_length=128),
        ),
        migrations.RunPython(forwards, backwards),
    ]
