from django.db import migrations


SOURCE_FIELD = "documentUrls.video"
VIDEO_FIELD = "introductionVideo"


def inherit_video_permissions(apps, _schema_editor):
    DomainConfig = apps.get_model("product_archive", "ProductArchiveDomainFieldConfig")
    PermissionGroup = apps.get_model("product_archive", "ProductArchiveFieldPermissionGroup")

    config = DomainConfig.objects.filter(key="default").first()
    if config is not None and isinstance(config.items, dict):
        items = dict(config.items)
        changed = False
        for domain, fields in items.items():
            if isinstance(fields, list) and SOURCE_FIELD in fields and VIDEO_FIELD not in fields:
                items[domain] = [*fields, VIDEO_FIELD]
                changed = True
            elif isinstance(fields, dict) and fields.get(SOURCE_FIELD) and VIDEO_FIELD not in fields:
                items[domain] = {**fields, VIDEO_FIELD: True}
                changed = True
        if changed:
            config.items = items
            config.save(update_fields=["items", "updated_at"])

    for group in PermissionGroup.objects.all().iterator():
        permissions = dict(group.field_permissions or {})
        changed = False
        if VIDEO_FIELD not in permissions and permissions.get(SOURCE_FIELD) in {"hidden", "readonly", "edit"}:
            permissions[VIDEO_FIELD] = permissions[SOURCE_FIELD]
            changed = True

        payload = dict(group.payload or {})
        domain_permissions = payload.get("domainFieldPermissions")
        if isinstance(domain_permissions, dict):
            next_permissions = dict(domain_permissions)
            for domain, source in domain_permissions.items():
                if isinstance(source, dict) and VIDEO_FIELD not in source and source.get(SOURCE_FIELD) in {"hidden", "readonly", "edit"}:
                    next_permissions[domain] = {**source, VIDEO_FIELD: source[SOURCE_FIELD]}
                    changed = True
            if changed:
                payload["domainFieldPermissions"] = next_permissions

        if changed:
            group.field_permissions = permissions
            group.payload = payload
            group.save(update_fields=["field_permissions", "payload", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [("product_archive", "0066_product_size_image")]

    operations = [migrations.RunPython(inherit_video_permissions, migrations.RunPython.noop)]
