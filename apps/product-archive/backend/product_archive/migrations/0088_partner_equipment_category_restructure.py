"""Apply the agreed partner-equipment catalog without replacing product records.

The data migration is atomic. Existing matching category IDs and their media
survive; obsolete branches are emptied into their nearest surviving parent's
fallback before their nodes are removed. Recycled products stay recycled.
"""
from copy import deepcopy
from hashlib import sha256

from django.db import migrations
from django.db.models import Q
from django.utils import timezone


DOMAIN = "合作设备"
DEFAULT_NAME = "默认分类"
TARGET_BRANCHES = (
    ("显示类", "显示类产品", (
        ("触控一体机", ("98寸", "86寸")),
        ("LED屏", ("1.5", "1.86", "2.0")),
        ("投影机", ("短焦", "超短焦", "长焦")),
        ("幕布", ("120寸", "150寸")),
        ("辅助显示屏", ("55寸", "65寸")),
    )),
    ("音频类", "音频类产品", (
        ("单班教室", ()), ("合班教室", ()), ("阶梯教室", ()),
    )),
    ("录播类", "录播类产品", (
        ("常态录播", ()), ("精品录播", ()),
    )),
    ("网络类", "网络类产品", (
        ("交换机", ("16口", "16口带POE", "24口", "24口带POE", "48口", "48口带POE")),
    )),
)
PRODUCT_FIELDS = ("product_domain", "level_two", "category", "level_four")
PAYLOAD_KEYS = ("productDomain", "levelTwo", "category", "levelFour")


def restructure_partner_equipment(apps, schema_editor, *, preserve_artificial_intelligence=True):
    alias = schema_editor.connection.alias
    Category = apps.get_model("product_archive", "ProductArchiveCategory")
    Product = apps.get_model("product_archive", "ProductArchiveProduct")
    Tree = apps.get_model("product_archive", "ProductArchiveCategoryTree")
    Revision = apps.get_model("product_archive", "ProductArchiveConfigurationRevision")
    History = apps.get_model("product_archive", "ProductArchiveHistory")

    # Do not seed a partner domain into an unrelated/fresh installation.
    if not Category.objects.using(alias).filter(parent=None, name=DOMAIN).exists():
        return
    state, _ = Revision.objects.using(alias).get_or_create(key="categories")
    state = Revision.objects.using(alias).select_for_update().get(pk=state.pk)
    rows = list(Category.objects.using(alias).select_for_update().order_by("level", "sort_order", "pk"))
    old_by_id = {row.pk: row for row in rows}
    old_children = {}
    for row in rows:
        old_children.setdefault(row.parent_id, []).append(row)
    root = next((row for row in old_children.get(None, []) if row.name == DOMAIN), None)
    if root is None:
        return

    def old_path(row):
        path = []
        while row is not None:
            path.append(row.name)
            row = old_by_id.get(row.parent_id)
        return tuple(reversed(path))

    subtree_rows = [row for row in rows if old_path(row)[:1] == (DOMAIN,)]
    subtree_ids = {row.pk for row in subtree_rows}
    old_path_by_id = {row.pk: old_path(row) for row in subtree_rows}
    old_id_by_path = {path: pk for pk, path in old_path_by_id.items()}
    kept_ids = {root.pk}

    def plan_node(parent, name, level, *, aliases=(), descendants=(), preserve=False):
        siblings = old_children.get(parent["row"].pk, []) if parent["row"] is not None else []
        matches = [row for row in siblings if row.name in (name, *aliases)]
        if len(matches) > 1:
            raise RuntimeError(f"合作设备分类存在重名映射，请先核对：{' / '.join((*parent['path'], name))}")
        row = matches[0] if matches else None
        if row is not None:
            key = row.key
            kept_ids.add(row.pk)
        elif name == DEFAULT_NAME:
            key = "DEFAULT-CATEGORY-" + sha256(parent["key"].encode()).hexdigest()[:32]
        else:
            key = "PARTNER-CATEGORY-" + sha256(f"{parent['key']}\0{name}".encode()).hexdigest()[:32]
        result = {"row": row, "key": key, "name": name, "level": level,
                  "path": (*parent["path"], name), "children": []}
        if level < 4:
            if preserve and row is not None:
                result["children"] = [plan_node(result, child.name, level + 1, preserve=True)
                                      for child in old_children.get(row.pk, []) if child.name != DEFAULT_NAME]
            else:
                result["children"] = [plan_node(result, child_name, level + 1,
                                                descendants=tuple((leaf, ()) for leaf in leaves))
                                      for child_name, leaves in descendants]
            result["children"].append(plan_node(result, DEFAULT_NAME, level + 1, preserve=preserve))
        return result

    plan = {"row": root, "key": root.key, "name": root.name, "level": 1, "path": (DOMAIN,), "children": []}
    plan["children"] = [plan_node(plan, name, 2, aliases=(legacy,), descendants=children)
                        for name, legacy, children in TARGET_BRANCHES]
    if preserve_artificial_intelligence:
        for row in old_children.get(root.pk, []):
            if row.name == "人工智能教室产品":
                plan["children"].append(plan_node(plan, row.name, 2, preserve=True))
    plan["children"].append(plan_node(plan, DEFAULT_NAME, 2))
    removed_rows = [row for row in subtree_rows if row.pk not in kept_ids]
    # Media URLs and physical paths include the category database ID. Refuse an
    # implicit delete instead of losing files or making copied metadata unreadable.
    media_rows = [row for row in removed_rows if row.introduction_media and (
        not isinstance(row.introduction_media, dict) or any(row.introduction_media.values()))]
    if media_rows:
        paths = [" / ".join(old_path_by_id[row.pk]) for row in media_rows]
        raise RuntimeError("以下旧分类仍有介绍资料，分类重构已停止，请先确定资料归属：" + "；".join(paths))

    changed = False
    target_by_old_id, defaults_by_old_parent = {}, {}

    def save_plan(node, parent=None, order=0):
        nonlocal changed
        row = node["row"]
        if row is None:
            row = Category.objects.using(alias).create(
                key=node["key"], name=node["name"], parent=parent,
                level=node["level"], sort_order=order,
            )
            node["row"] = row
            changed = True
        else:
            target_by_old_id[row.pk] = node
            values = (node["name"], node["level"], order)
            if (row.name, row.level, row.sort_order) != values and row.pk != root.pk:
                row.name, row.level, row.sort_order = values
                row.save(using=alias, update_fields=["name", "level", "sort_order", "updated_at"])
                changed = True
        for index, child in enumerate(node["children"]):
            save_plan(child, row, index)
            if child["name"] == DEFAULT_NAME:
                defaults_by_old_parent[row.pk] = child

    save_plan(plan, order=root.sort_order)
    now = timezone.now()
    products = Product.objects.using(alias).select_for_update().filter(
        Q(category_node_id__in=subtree_ids) | Q(product_domain=DOMAIN, category_node_id__isnull=True),
    ).order_by("pk")
    for product in products:
        original = tuple(getattr(product, field) or "" for field in PRODUCT_FIELDS)
        old_id = product.category_node_id
        if old_id is None:
            # Historical unbound records may refer to a removed descendant.
            path = tuple(value for value in original if value)
            old_id = next((old_id_by_path[path[:depth]] for depth in range(len(path), 0, -1)
                           if path[:depth] in old_id_by_path), root.pk)
            exact_match = old_path_by_id[old_id] == path
        else:
            exact_match = True
        target = target_by_old_id.get(old_id) if exact_match else None
        if target is None:
            parent_id = old_id
            while parent_id not in defaults_by_old_parent:
                parent_id = old_by_id[parent_id].parent_id
            target = defaults_by_old_parent[parent_id]
        values = (*target["path"], "", "", "", "")[:4]
        if original == values and product.category_node_id == target["row"].pk:
            continue
        if not isinstance(product.payload, dict):
            raise RuntimeError(f"产品 {product.pk} 的档案内容不是对象，分类重构已停止")
        payload = deepcopy(product.payload)
        for field, key, value in zip(PRODUCT_FIELDS, PAYLOAD_KEYS, values):
            setattr(product, field, value)
            if key != "levelFour" or value or key in payload:
                payload[key] = value
        payload.pop("levelOne", None)
        product.payload = payload
        product.category_node_id = target["row"].pk
        product.updated_at = now
        product.save(using=alias, update_fields=[*PRODUCT_FIELDS, "category_node", "payload", "updated_at"])
        action = "合作设备分类调整"
        History.objects.using(alias).get_or_create(
            code=f"PARTNER-CATEGORY-0088-{product.pk}",
            defaults={
                "target_type": "product", "target_id": str(product.pk), "action": action,
                "operator": "系统分类调整", "time_text": timezone.localtime(now).strftime("%Y-%m-%d %H:%M:%S"),
                "payload": {
                    "targetType": "product", "targetId": str(product.pk), "targetName": product.name,
                    "action": action, "operator": "系统分类调整", "actorUserId": "system-partner-category-restructure",
                    "actorName": "系统分类调整",
                    "summary": f"{action}：{' / '.join(value for value in original if value)} → {' / '.join(target['path'])}",
                    "before": dict(zip(PAYLOAD_KEYS, original)), "after": dict(zip(PAYLOAD_KEYS, values)),
                },
            },
        )
        changed = True

    for row in sorted(removed_rows, key=lambda value: (value.level, value.pk), reverse=True):
        row.delete(using=alias)
        changed = True

    current_children = {}
    for row in Category.objects.using(alias).order_by("level", "sort_order", "pk"):
        current_children.setdefault(row.parent_id, []).append(row)

    def serialize(row):
        item = {"id": row.key, "name": row.name}
        if row.name == DEFAULT_NAME:
            item["isDefault"] = True
        if row.level < 3 or (row.level == 3 and current_children.get(row.pk)):
            item["children"] = [serialize(child) for child in current_children.get(row.pk, [])]
        return item

    items = [serialize(row) for row in current_children.get(None, [])]
    tree = Tree.objects.using(alias).filter(key="default").first()
    if tree is None or tree.items != items:
        Tree.objects.using(alias).update_or_create(key="default", defaults={"items": items})
        changed = True
    if changed:
        state.revision += 1
        state.save(using=alias, update_fields=["revision", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [("product_archive", "0087_default_categories")]
    operations = [migrations.RunPython(restructure_partner_equipment, migrations.RunPython.noop)]
