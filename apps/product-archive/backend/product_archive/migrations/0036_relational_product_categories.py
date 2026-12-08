import django.db.models.deletion
from django.db import migrations, models
from django.db.models import Q


def create_relational_categories(apps, schema_editor):
    Category = apps.get_model("product_archive", "ProductArchiveCategory")
    CategoryTree = apps.get_model("product_archive", "ProductArchiveCategoryTree")
    Product = apps.get_model("product_archive", "ProductArchiveProduct")

    tree = CategoryTree.objects.filter(key="default").first()
    items = tree.items if tree is not None and isinstance(tree.items, list) else []
    paths = {}
    used_keys = set()

    def unique_key(raw_key, level, positions):
        base = str(raw_key or "").strip() or f"legacy-{'-'.join(str(value) for value in positions)}"
        candidate = base[:128]
        suffix = 1
        while candidate in used_keys:
            marker = f"-{suffix}"
            candidate = f"{base[:128 - len(marker)]}{marker}"
            suffix += 1
        used_keys.add(candidate)
        return candidate

    def create_rows(rows, level, parent=None, parent_path=(), positions=()):
        for index, row in enumerate(rows if isinstance(rows, list) else []):
            if not isinstance(row, dict):
                continue
            name = str(row.get("name") or "").strip()
            if not name:
                continue
            row_positions = (*positions, index + 1)
            category = Category.objects.create(
                key=unique_key(row.get("id"), level, row_positions),
                parent=parent,
                name=name[:128],
                level=level,
                sort_order=index,
            )
            path = (*parent_path, name[:128])
            paths[path] = category.pk
            if level < 3:
                create_rows(
                    row.get("children") or [],
                    level + 1,
                    category,
                    path,
                    row_positions,
                )

    create_rows(items, 1)

    for product in Product.objects.all().iterator():
        path = tuple(
            value
            for value in (
                str(product.product_domain or "").strip(),
                str(product.level_two or "").strip(),
                str(product.category or "").strip(),
            )
            if value
        )
        category_id = paths.get(path)
        if category_id is None:
            continue
        Product.objects.filter(pk=product.pk).update(category_node_id=category_id)


def remove_relational_category_bindings(apps, schema_editor):
    Product = apps.get_model("product_archive", "ProductArchiveProduct")
    Product.objects.update(category_node_id=None)


class Migration(migrations.Migration):

    dependencies = [
        ("product_archive", "0035_product_price_info_fields"),
    ]

    operations = [
        migrations.CreateModel(
            name="ProductArchiveCategory",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("key", models.CharField(max_length=128, unique=True)),
                ("name", models.CharField(max_length=128)),
                ("level", models.PositiveSmallIntegerField(db_index=True)),
                ("sort_order", models.PositiveIntegerField(default=0)),
                (
                    "parent",
                    models.ForeignKey(
                        blank=True,
                        db_column="parent_id",
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="children",
                        to="product_archive.productarchivecategory",
                    ),
                ),
            ],
            options={
                "db_table": "product_archive_category",
                "ordering": ["level", "sort_order", "id"],
                "indexes": [
                    models.Index(fields=["parent", "sort_order"], name="idx_pa_category_parent_sort"),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        condition=Q(parent__isnull=True),
                        fields=("name",),
                        name="uq_pa_category_root_name",
                    ),
                    models.UniqueConstraint(
                        condition=Q(parent__isnull=False),
                        fields=("parent", "name"),
                        name="uq_pa_category_sibling_name",
                    ),
                ],
            },
        ),
        migrations.AddField(
            model_name="productarchiveproduct",
            name="category_node",
            field=models.ForeignKey(
                blank=True,
                db_column="category_node_id",
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="products",
                to="product_archive.productarchivecategory",
            ),
        ),
        migrations.RunPython(
            create_relational_categories,
            remove_relational_category_bindings,
        ),
    ]
