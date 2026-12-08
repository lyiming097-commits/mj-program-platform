import django.db.models.deletion
from django.db import migrations, models


def migrate_products(apps, schema_editor):
    Project = apps.get_model("dev_management_api", "DevelopmentProject")
    Product = apps.get_model("dev_management_api", "ProjectProduct")
    Node = apps.get_model("dev_management_api", "CustomProductNode")
    alias = schema_editor.connection.alias
    nodes = {node.pk: node for node in Node.objects.using(alias).all()}
    rows = []
    for project in Project.objects.using(alias).all().iterator(chunk_size=500):
        if not project.product_archive_id and not project.custom_product_id:
            continue
        fields = {field: getattr(project, field) for field in (
            "product_archive_id", "custom_product_id", "product_domain_name", "product_category_a_name",
            "product_category_b_name", "product_name_snapshot", "product_kingdee_code_snapshot",
        )}
        if project.custom_product_id:
            node = nodes[project.custom_product_id]
            path = [{"id": nodes[node_id].pk, "kind": nodes[node_id].kind, "name": nodes[node_id].name}
                    for node_id in (int(value) for value in node.path_key.strip("/").split("/") if value)
                    if node_id in nodes]
        else:
            path = [{"kind": kind, "name": getattr(project, field)} for kind, field in (
                ("productDomain", "product_domain_name"), ("categoryA", "product_category_a_name"),
                ("categoryB", "product_category_b_name"), ("product", "product_name_snapshot"),
            ) if getattr(project, field)]
        rows.append(Product(project_id=project.pk, product_source="custom" if project.custom_product_id else "archive",
                            product_path_snapshot=path, **fields))
        if len(rows) == 500:
            Product.objects.using(alias).bulk_create(rows)
            rows = []
    Product.objects.using(alias).bulk_create(rows)


def guard_reverse(apps, schema_editor):
    Product = apps.get_model("dev_management_api", "ProjectProduct")
    if Product.objects.using(schema_editor.connection.alias).values("project_id").annotate(
        count=models.Count("pk"),
    ).filter(count__gt=1).exists():
        raise RuntimeError("存在关联多个产品的项目，不能回滚并丢失关联；请先处理这些项目")


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0065_version_branch_soft_delete")]
    operations = [
        migrations.CreateModel(
            name="ProjectProduct",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("product_source", models.CharField(choices=[("archive", "产品档案"), ("custom", "自定义产品树")], max_length=16)),
                ("product_archive_id", models.PositiveBigIntegerField(blank=True, null=True)),
                ("product_domain_name", models.CharField(blank=True, default="", max_length=128)),
                ("product_category_a_name", models.CharField(blank=True, default="", max_length=128)),
                ("product_category_b_name", models.CharField(blank=True, default="", max_length=128)),
                ("product_name_snapshot", models.CharField(blank=True, default="", max_length=255)),
                ("product_kingdee_code_snapshot", models.CharField(blank=True, default="", max_length=128)),
                ("product_path_snapshot", models.JSONField(blank=True, default=list)),
                ("custom_product", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                                     related_name="project_product_links", to="dev_management_api.customproductnode")),
                ("project", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="product_links",
                                              to="dev_management_api.developmentproject")),
            ],
            options={
                "db_table": "dev_project_products",
                "ordering": ["product_source", "product_archive_id", "custom_product_id", "id"],
                "constraints": [
                    models.UniqueConstraint(fields=("project", "product_archive_id"), name="uniq_dev_proj_prod_archive"),
                    models.UniqueConstraint(fields=("project", "custom_product"), name="uniq_dev_proj_prod_custom"),
                    models.CheckConstraint(condition=(
                        models.Q(product_source="archive", product_archive_id__isnull=False, custom_product__isnull=True)
                        | models.Q(product_source="custom", product_archive_id__isnull=True, custom_product__isnull=False)
                    ), name="chk_dev_project_product_source"),
                ],
            },
        ),
        migrations.RunPython(migrate_products, guard_reverse),
    ]
