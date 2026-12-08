from django.db import migrations


def text(value):
    return str(value or "").strip()


def repair_permission_domain_scope_ids(apps, schema_editor):
    Category = apps.get_model("product_archive", "ProductArchiveCategory")
    CategoryTree = apps.get_model("product_archive", "ProductArchiveCategoryTree")
    PermissionGroup = apps.get_model("product_archive", "ProductArchiveFieldPermissionGroup")

    domains_by_id = {
        text(row.key): text(row.name)
        for row in Category.objects.filter(level=1).only("key", "name")
        if text(row.key) and text(row.name)
    }
    if not domains_by_id:
        tree = CategoryTree.objects.filter(key="default").first()
        items = tree.items if tree and isinstance(tree.items, list) else []
        domains_by_id = {
            text(item.get("id")): text(item.get("name"))
            for item in items
            if isinstance(item, dict) and text(item.get("id")) and text(item.get("name"))
        }
    ids_by_name = {}
    for domain_id, domain_name in domains_by_id.items():
        ids_by_name.setdefault(domain_name, []).append(domain_id)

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
                continue
            original_id = text(
                item.get("id")
                or item.get("domainId")
                or item.get("categoryId")
                or item.get("targetId")
            )
            original_name = text(item.get("name") or item.get("label"))
            if not original_id:
                changed = True
                continue

            domain_id = original_id
            domain_name = domains_by_id.get(original_id, "")
            if not domain_name and original_name:
                matching_ids = ids_by_name.get(original_name) or []
                if len(matching_ids) == 1:
                    domain_id = matching_ids[0]
                    domain_name = domains_by_id[domain_id]

            if domain_id in seen_ids:
                changed = True
                continue
            seen_ids.add(domain_id)
            canonical = {"id": domain_id, "name": domain_name or original_name}
            repaired.append(canonical)
            if canonical != item:
                changed = True

        if not changed and scopes.get("managedDomains") == repaired:
            continue
        scopes["managedDomains"] = repaired
        scopes.pop("managedCategories", None)
        group.scopes = scopes
        group.save(update_fields=["scopes", "updated_at"])


class Migration(migrations.Migration):

    dependencies = [
        ("product_archive", "0037_remove_base_bom_volume_fields"),
    ]

    operations = [
        migrations.RunPython(repair_permission_domain_scope_ids, migrations.RunPython.noop),
    ]
