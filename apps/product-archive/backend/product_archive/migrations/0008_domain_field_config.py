from django.db import migrations, models


SYSTEM_PRODUCT_FIELD_KEYS = [
    "imageData",
    "shortName",
    "name",
    "model",
    "code",
    "unit",
    "brand",
    "categoryInfo",
    "lifecycle",
    "packageInfo",
    "configInfo",
    "owner",
    "priceInfo.bomPrice",
    "priceInfo.a0Factor",
    "priceInfo.a1Factor",
    "priceInfo.dealerFactor",
    "priceInfo.marketFactor",
    "priceInfo.a0Auto",
    "priceInfo.a1Auto",
    "priceInfo.dealerAuto",
    "priceInfo.marketAuto",
    "priceInfo.a0Approved",
    "priceInfo.a1Approved",
    "priceInfo.dealerApproved",
    "priceInfo.marketApproved",
    "documentUrls.brochure",
    "documentUrls.render",
    "documentUrls.spec",
    "documentUrls.video",
    "documentUrls.productManual",
    "documentUrls.installManual",
    "documentUrls.manual",
    "productCreateDelete",
    "parameterInfo",
    "certificateInfo",
]

MANAGED_SCOPE_BACKUP_KEY = "_migration0008ManagedScopes"
DOMAIN_CONFIG_BACKUP_KEY = "_migration0008DomainFieldConfig"


def text(value):
    return str(value or "").strip()


def list_value(value):
    return value if isinstance(value, list) else []


def domain_names_from_tree(rows):
    result = []
    seen = set()
    for row in list_value(rows):
        if not isinstance(row, dict):
            continue
        name = text(row.get("name"))
        if not name or name in seen or name == "未分类":
            continue
        seen.add(name)
        result.append(name)
    return result


def normalize_scope_items(items):
    result = []
    for item in list_value(items):
        if isinstance(item, dict):
            item_id = text(item.get("id") or item.get("categoryId") or item.get("domainId") or item.get("targetId"))
            item_name = text(item.get("name") or item.get("label") or item_id)
        else:
            item_id = text(item)
            item_name = item_id
        if item_id or item_name:
            result.append({"id": item_id or item_name, "name": item_name or item_id})
    return result


def forwards(apps, schema_editor):
    ProductArchiveCategoryTree = apps.get_model("product_archive", "ProductArchiveCategoryTree")
    ProductArchiveProduct = apps.get_model("product_archive", "ProductArchiveProduct")
    ProductArchiveFieldPermissionGroup = apps.get_model("product_archive", "ProductArchiveFieldPermissionGroup")
    ProductArchiveDomainFieldConfig = apps.get_model("product_archive", "ProductArchiveDomainFieldConfig")

    tree = ProductArchiveCategoryTree.objects.filter(key="default").first()
    domains = domain_names_from_tree(tree.items if tree else [])
    for product_domain in ProductArchiveProduct.objects.exclude(product_domain="").values_list("product_domain", flat=True).distinct():
        name = text(product_domain)
        if name and name not in domains and name != "未分类":
            domains.append(name)

    restored_domain_config = None
    for group in ProductArchiveFieldPermissionGroup.objects.all().iterator():
        candidate = dict(group.payload or {}).get(DOMAIN_CONFIG_BACKUP_KEY)
        if isinstance(candidate, dict):
            restored_domain_config = candidate
            break

    ProductArchiveDomainFieldConfig.objects.update_or_create(
        key="default",
        defaults={
            "items": (
                restored_domain_config
                if restored_domain_config is not None
                else {domain: list(SYSTEM_PRODUCT_FIELD_KEYS) for domain in domains}
            )
        },
    )

    for group in ProductArchiveFieldPermissionGroup.objects.all().iterator():
        scopes = dict(group.scopes or {})
        managed_items = normalize_scope_items(scopes.get("managedDomains") or scopes.get("managedCategories"))
        managed_names = [text(item.get("name")) for item in managed_items if text(item.get("name"))]
        if not managed_names:
            managed_names = list(domains)

        payload = dict(group.payload or {})
        if MANAGED_SCOPE_BACKUP_KEY not in payload:
            payload[MANAGED_SCOPE_BACKUP_KEY] = {
                "managedDomainsPresent": "managedDomains" in scopes,
                "managedDomains": scopes.get("managedDomains"),
                "managedCategoriesPresent": "managedCategories" in scopes,
                "managedCategories": scopes.get("managedCategories"),
            }
        domain_permissions = payload.get("domainFieldPermissions")
        if not isinstance(domain_permissions, dict):
            domain_permissions = {}
        for domain in managed_names:
            domain_permissions.setdefault(domain, dict(group.field_permissions or {}))
        payload["domainFieldPermissions"] = domain_permissions
        scopes.pop("managedDomains", None)
        scopes.pop("managedCategories", None)
        group.scopes = scopes
        group.payload = payload
        group.save(update_fields=["scopes", "payload", "updated_at"])


def backwards(apps, schema_editor):
    ProductArchiveFieldPermissionGroup = apps.get_model("product_archive", "ProductArchiveFieldPermissionGroup")
    ProductArchiveDomainFieldConfig = apps.get_model("product_archive", "ProductArchiveDomainFieldConfig")

    config = ProductArchiveDomainFieldConfig.objects.filter(key="default").first()
    domain_config = dict(config.items or {}) if config and isinstance(config.items, dict) else None

    for group in ProductArchiveFieldPermissionGroup.objects.all().iterator():
        scopes = dict(group.scopes or {})
        payload = dict(group.payload or {})
        backup = payload.get(MANAGED_SCOPE_BACKUP_KEY)
        if isinstance(backup, dict):
            if backup.get("managedDomainsPresent"):
                scopes["managedDomains"] = backup.get("managedDomains")
            else:
                scopes.pop("managedDomains", None)
            if backup.get("managedCategoriesPresent"):
                scopes["managedCategories"] = backup.get("managedCategories")
            else:
                scopes.pop("managedCategories", None)
        else:
            domain_permissions = payload.get("domainFieldPermissions")
            managed_names = list(domain_permissions) if isinstance(domain_permissions, dict) else []
            if not managed_names and domain_config is not None:
                managed_names = list(domain_config)
            scopes["managedDomains"] = [
                {"id": domain, "name": domain}
                for domain in managed_names
                if text(domain)
            ]
        if domain_config is not None:
            payload[DOMAIN_CONFIG_BACKUP_KEY] = domain_config
        group.scopes = scopes
        group.payload = payload
        group.save(update_fields=["scopes", "payload", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0007_product_domain_concept"),
    ]

    operations = [
        migrations.CreateModel(
            name="ProductArchiveDomainFieldConfig",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("key", models.CharField(default="default", max_length=64, unique=True)),
                ("items", models.JSONField(blank=True, default=dict)),
            ],
            options={
                "db_table": "product_archive_domain_field_config",
            },
        ),
        migrations.RunPython(forwards, backwards),
    ]
