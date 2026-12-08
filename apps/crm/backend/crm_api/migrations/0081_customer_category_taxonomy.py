from django.db import migrations


CATEGORY_TREE = [
    ("cat-school", "学校", [
        ("cat-school-undergraduate", "本科院校"),
        ("cat-school-vocational-college", "高职（高等职业院校 / 大专）"),
        ("cat-school-open-university", "开放大学（原电大）"),
        ("cat-school-senior-university", "老年大学"),
        ("cat-school-party-school", "党校（行政学院）"),
        ("cat-school-technician-college", "技师学院"),
        ("cat-school-technical-school", "技工学校（技校）"),
        ("cat-school-secondary-vocational", "中职学校（中专、职业中专、职高）"),
        ("cat-school-special-education", "特殊教育学校（盲校、聋校、培智学校）"),
        ("cat-school-specialized", "专门学校（原工读学校）"),
        ("cat-school-youth-palace", "少年宫（青少年活动中心）"),
        ("cat-school-senior-high", "普通高中（普高）"),
        ("cat-school-junior-high", "初级中学（初中）"),
        ("cat-school-primary", "小学"),
        ("cat-school-preschool", "幼儿园（学前教育）"),
    ]),
    ("cat-dealer", "经销商", [
        ("cat-dealer-core", "核心经销商"),
        ("cat-dealer-important", "重要经销商"),
        ("cat-dealer-ordinary", "普通经销商"),
    ]),
    ("cat-management-department", "管理部门", [
        ("cat-management-ministry", "教育部"),
        ("cat-management-province", "教育厅"),
        ("cat-terminal-bureau", "教育局"),
        ("cat-management-equipment-center", "装备中心"),
        ("cat-management-street", "街道"),
        ("cat-management-human-resources", "人社部门"),
        ("cat-management-party-school", "党校管理部门"),
        ("cat-management-youth-palace", "少年宫管理部门"),
        ("cat-management-senior-university", "老年大学管理部门"),
    ]),
    ("cat-terminal", "大客户", [
        ("cat-terminal-school", "运营商"),
        ("cat-terminal-state-owned", "大国企"),
        ("cat-terminal-strategic-partner", "战略合作企业"),
        ("cat-terminal-custom-partner", "定制合作企业"),
        ("cat-terminal-foreign-trade", "外贸客户"),
    ]),
    ("cat-channel", "友商", [
        ("cat-channel-dealer", "强用户友商"),
        ("cat-channel-integrator", "弱用户友商"),
    ]),
]

OBSOLETE_BUILTIN_CHILD_IDS = {
    "cat-dealer-strong-user",
    "cat-dealer-weak-user",
    "cat-school-higher",
    "cat-school-general",
}


def forwards(apps, schema_editor):
    Category = apps.get_model("crm_api", "CrmCustomerCategory")
    Customer = apps.get_model("crm_api", "CrmCustomer")
    database = schema_editor.connection.alias
    canonical_roots = {name: root_id for root_id, name, _ in CATEGORY_TREE}
    root_aliases = {
        row["category_id"]: canonical_roots[row["name"]]
        for row in Category.objects.using(database).filter(parent__isnull=True).values("category_id", "name")
        if row["name"] in canonical_roots and row["category_id"] != canonical_roots[row["name"]]
    }

    for root_index, (root_id, root_name, children) in enumerate(CATEGORY_TREE):
        root, _ = Category.objects.using(database).get_or_create(
            category_id=root_id,
            defaults={"name": root_name, "sort_order": root_index, "created_by": "system", "updated_by": "system"},
        )
        if root.name != root_name or root.parent_id is not None or root.sort_order != root_index:
            root.name = root_name
            root.parent_id = None
            root.sort_order = root_index
            root.updated_by = "system"
            root.save(using=database, update_fields=["name", "parent", "sort_order", "updated_by"])
        for child_index, (child_id, child_name) in enumerate(children):
            child, _ = Category.objects.using(database).get_or_create(
                category_id=child_id,
                defaults={
                    "name": child_name,
                    "parent_id": root_id,
                    "sort_order": child_index,
                    "created_by": "system",
                    "updated_by": "system",
                },
            )
            if child.name != child_name or child.parent_id != root_id or child.sort_order != child_index:
                child.name = child_name
                child.parent_id = root_id
                child.sort_order = child_index
                child.updated_by = "system"
                child.save(using=database, update_fields=["name", "parent", "sort_order", "updated_by"])

    # Older catalogs used generated IDs for built-in roots. Move their children
    # before removing duplicate roots so custom children and customer links survive.
    for alias_id, canonical_id in root_aliases.items():
        Category.objects.using(database).filter(parent_id=alias_id).update(parent_id=canonical_id)
    if root_aliases:
        Category.objects.using(database).filter(category_id__in=root_aliases).delete()

    Category.objects.using(database).filter(
        category_id__in=OBSOLETE_BUILTIN_CHILD_IDS,
    ).delete()

    # Preserve administrator-defined categories; only normalize customer values
    # whose IDs still resolve to the selected root and child.
    categories = list(Category.objects.using(database).all().values("category_id", "name", "parent_id"))
    roots_by_id = {
        row["category_id"]: row["name"]
        for row in categories
        if not row["parent_id"]
    }
    roots_by_name = {name: category_id for category_id, name in roots_by_id.items()}
    children_by_parent_and_name = {
        (row["parent_id"], row["name"]): row["category_id"]
        for row in categories
        if row["parent_id"]
    }
    children_by_id = {
        row["category_id"]: row
        for row in categories
        if row["parent_id"]
    }

    updates = []
    queryset = Customer.objects.using(database).all().only(
        "customer_id", "category_level1_id", "category_level2_id", "category_level1", "category_level2",
    )
    for customer in queryset.iterator(chunk_size=1000):
        root_id = root_aliases.get(customer.category_level1_id, customer.category_level1_id)
        if root_id not in roots_by_id:
            root_id = roots_by_name.get(customer.category_level1, "")
        root_name = roots_by_id.get(root_id, "")
        child_id = customer.category_level2_id
        child_name = customer.category_level2
        if root_name:
            if child_name == "幼教" and root_id == "cat-school":
                child_name = "幼儿园（学前教育）"
                child_id = "cat-school-preschool"
            child = children_by_id.get(child_id)
            if child is None or child["parent_id"] != root_id:
                child_id = children_by_parent_and_name.get((root_id, child_name), "")
                child = children_by_id.get(child_id)
            next_child_id = child["category_id"] if child and child["parent_id"] == root_id else ""
            next_child_name = child["name"] if next_child_id else child_name
            next_values = (root_id, next_child_id, root_name, next_child_name)
        else:
            next_values = ("", "", customer.category_level1, customer.category_level2)

        current_values = (
            customer.category_level1_id,
            customer.category_level2_id,
            customer.category_level1,
            customer.category_level2,
        )
        if current_values != next_values:
            customer.category_level1_id, customer.category_level2_id, customer.category_level1, customer.category_level2 = next_values
            updates.append(customer)

    if updates:
        Customer.objects.using(database).bulk_update(
            updates,
            ["category_level1_id", "category_level2_id", "category_level1", "category_level2"],
            batch_size=1000,
        )


def advance_category_revision(apps, schema_editor):
    Revision = apps.get_model("crm_api", "CrmConfigurationRevision")
    database = schema_editor.connection.alias
    state, _ = Revision.objects.using(database).select_for_update().get_or_create(
        key="customer-categories", defaults={"revision": 1},
    )
    state.revision = max(1, int(state.revision or 1)) + 1
    state.save(using=database, update_fields=["revision", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0080_work_log_profiles")]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
        migrations.RunPython(advance_category_revision, migrations.RunPython.noop),
    ]
