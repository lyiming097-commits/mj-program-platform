from django.db import migrations


DOMAIN_NAME_ALIASES = {
    "装修": "配套工程",
    "线材": "配套线材",
}


def text(value):
    return str(value or "").strip()


def repair_permission_domain_scopes(apps, schema_editor):
    CategoryTree = apps.get_model("product_archive", "ProductArchiveCategoryTree")
    PermissionGroup = apps.get_model("product_archive", "ProductArchiveFieldPermissionGroup")

    tree = CategoryTree.objects.filter(key="default").first()
    current_domains = {}
    for item in tree.items if tree and isinstance(tree.items, list) else []:
        if not isinstance(item, dict):
            continue
        domain_id = text(item.get("id"))
        domain_name = text(item.get("name"))
        if domain_id and domain_name:
            current_domains[domain_name] = {"id": domain_id, "name": domain_name}

    if not current_domains:
        return

    for group in PermissionGroup.objects.all().iterator():
        scopes = dict(group.scopes or {})
        managed_domains = scopes.get("managedDomains")
        if managed_domains is None:
            managed_domains = scopes.get("managedCategories")
        if not isinstance(managed_domains, list):
            continue

        repaired = []
        seen_ids = set()
        changed = "managedCategories" in scopes
        for item in managed_domains:
            if not isinstance(item, dict):
                repaired.append(item)
                continue
            old_name = text(item.get("name") or item.get("label"))
            canonical_name = DOMAIN_NAME_ALIASES.get(old_name, old_name)
            canonical = current_domains.get(canonical_name)
            if canonical is None:
                repaired.append(item)
                continue
            if canonical["id"] in seen_ids:
                changed = True
                continue
            seen_ids.add(canonical["id"])
            repaired.append(dict(canonical))
            if item != canonical:
                changed = True

        if not changed and scopes.get("managedDomains") == repaired:
            continue
        scopes["managedDomains"] = repaired
        scopes.pop("managedCategories", None)
        group.scopes = scopes
        group.save(update_fields=["scopes", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0033_base_bom_material_subject_levels"),
    ]

    operations = [
        migrations.RunPython(repair_permission_domain_scopes, migrations.RunPython.noop),
    ]
