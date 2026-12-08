"""Seed fallbacks and repair obsolete paths without restoring recycled products."""
from copy import deepcopy
from hashlib import sha256
from uuid import uuid4

from django.db import migrations
from django.utils import timezone


def initialize_defaults(apps, schema_editor):
    alias = schema_editor.connection.alias
    Category = apps.get_model("product_archive", "ProductArchiveCategory")
    Tree = apps.get_model("product_archive", "ProductArchiveCategoryTree")
    Revision = apps.get_model("product_archive", "ProductArchiveConfigurationRevision")
    Product = apps.get_model("product_archive", "ProductArchiveProduct")
    History = apps.get_model("product_archive", "ProductArchiveHistory")
    Group = apps.get_model("product_archive", "ProductArchiveFieldPermissionGroup")
    Field = apps.get_model("product_archive", "ProductArchiveFieldDefinition")
    name = "默认分类"
    states = []
    for key in ("categories", "product-field-permissions"):
        state, _ = Revision.objects.using(alias).get_or_create(key=key)
        states.append(Revision.objects.using(alias).select_for_update().get(pk=state.pk))
    rows = list(Category.objects.using(alias).select_for_update().order_by("level", "sort_order", "pk"))
    if not rows:
        legacy = Tree.objects.using(alias).filter(key="default").first()
        # A completely unconfigured installation is initialized by its first
        # category save. Do not create a competing catalog before legacy import.
        if legacy is None:
            return
        def import_rows(items, parent=None, level=1):
            for order, item in enumerate(items or []):
                row = Category.objects.using(alias).create(
                    key=item["id"], name=item["name"], parent=parent, level=level, sort_order=order,
                )
                rows.append(row)
                if level < 4:
                    import_rows(item.get("children"), row, level + 1)
        import_rows(legacy.items if legacy else [])
    old_domains = [row.name for row in rows if row.parent_id is None]
    children, by_id = {}, {row.pk: row for row in rows}
    for row in rows:
        children.setdefault(row.parent_id, []).append(row)

    def complete(parent=None, level=1):
        siblings = children.get(parent.pk if parent else None, [])
        fallback = next((row for row in siblings if row.name == name), None)
        ordinary = [row for row in siblings if row.name != name]
        if fallback is None:
            key = "DEFAULT-CATEGORY-" + sha256((parent.key if parent else "").encode()).hexdigest()[:32]
            fallback = Category.objects.using(alias).create(
                key=key, parent_id=parent.pk if parent else None, name=name,
                level=level, sort_order=len(ordinary),
            )
            by_id[fallback.pk] = fallback
        elif fallback.sort_order != len(ordinary):
            fallback.sort_order = len(ordinary)
            fallback.save(using=alias, update_fields=["sort_order"])
        result = []
        for order, row in enumerate(ordinary + [fallback]):
            if row.sort_order != order:
                row.sort_order = order
                row.save(using=alias, update_fields=["sort_order"])
            item = {"id": row.key, "name": row.name}
            if row.name == name:
                item["isDefault"] = True
            if level < 4:
                item["children"] = complete(row, level + 1)
            result.append(item)
        children[parent.pk if parent else None] = ordinary + [fallback]
        return result

    Tree.objects.using(alias).update_or_create(key="default", defaults={"items": complete()})

    def row_path(row):
        values = []
        while row:
            values.append(row.name)
            row = by_id.get(row.parent_id)
        return tuple(reversed(values))

    fields = ("product_domain", "level_two", "category", "level_four")
    payload_keys = ("productDomain", "levelTwo", "category", "levelFour")
    now = timezone.now()
    for product in Product.objects.using(alias).select_for_update().order_by("pk"):
        original = tuple(getattr(product, key) or "" for key in fields)
        node = by_id.get(product.category_node_id)
        invalid = False
        if node is None:
            parent = None
            for index, value in enumerate(original):
                if not value and index > 0 and not any(original[index + 1:]):
                    break
                siblings = children.get(parent.pk if parent else None, [])
                match = next((row for row in siblings if row.name == value), None)
                if match is None:
                    node = next(row for row in siblings if row.name == name)
                    invalid = True
                    break
                node = parent = match
        if node is None:
            continue
        values = (*row_path(node), "", "", "", "")[:4]
        if values == original and product.category_node_id == node.pk:
            continue
        changed_fields = ["category_node", "updated_at"]
        product.category_node_id = node.pk
        product.updated_at = now
        if values != original:
            data = deepcopy(product.payload or {})
            for field, key, value in zip(fields, payload_keys, values):
                setattr(product, field, value)
                if key != "levelFour" or value or key in data:
                    data[key] = value
            data.pop("levelOne", None)
            product.payload, product.updated_at = data, now
            changed_fields.extend([*fields, "payload", "updated_at"])
            action = "分类失效转入默认分类" if invalid else "同步产品分类"
            History.objects.using(alias).create(
                code="DEFAULT-REHOME-" + uuid4().hex, target_type="product", target_id=str(product.pk),
                action=action, operator="系统分类初始化", time_text=timezone.localtime(now).strftime("%Y-%m-%d %H:%M:%S"),
                payload={"targetType": "product", "targetId": str(product.pk), "targetName": product.name,
                         "action": action, "operator": "系统分类初始化", "actorUserId": "system-category-defaults",
                         "actorName": "系统分类初始化", "summary": f"{action}：{' / '.join(original)} → {' / '.join(values).rstrip(' / ')}",
                         "before": dict(zip(payload_keys, original)), "after": dict(zip(payload_keys, values))},
            )
        product.save(using=alias, update_fields=changed_fields)

    # A new root fallback must not inherit a normal group's legacy field grants.
    if name not in old_domains:
        field_keys = set(Field.objects.using(alias).values_list("key", flat=True))
        for group in Group.objects.using(alias).select_for_update().all():
            payload = deepcopy(group.payload or {})
            permissions = payload.get("domainFieldPermissions")
            if not isinstance(permissions, dict) or not permissions:
                permissions = {domain: deepcopy(group.field_permissions or {}) for domain in old_domains}
            keys = field_keys | set(group.field_permissions or {})
            for grants in permissions.values():
                if isinstance(grants, dict):
                    keys.update(grants)
            permissions[name] = {key: "edit" if group.name == "系统管理员" else "hidden" for key in keys}
            payload["domainFieldPermissions"] = permissions
            group.payload = payload
            group.save(using=alias, update_fields=["payload", "updated_at"])
    for state in states:
        state.revision += 1
        state.save(using=alias, update_fields=["revision", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [("product_archive", "0086_product_level_four")]
    operations = [migrations.RunPython(initialize_defaults, migrations.RunPython.noop)]
