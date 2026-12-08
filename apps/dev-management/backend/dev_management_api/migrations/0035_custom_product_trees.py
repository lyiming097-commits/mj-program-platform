import django.db.models.deletion
from django.db import migrations, models


def backfill_product_sources(apps, schema_editor):
    Requirement = apps.get_model("dev_management_api", "DevelopmentRequirement")
    Project = apps.get_model("dev_management_api", "DevelopmentProject")
    VersionBranch = apps.get_model("dev_management_api", "VersionBranch")

    Requirement.objects.all().update(product_source="archive")
    Project.objects.filter(product_archive_id__isnull=False).update(product_source="archive")
    Project.objects.filter(product_archive_id__isnull=True).update(product_source=None)
    VersionBranch.objects.all().update(product_source="archive")


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0034_manual_requirement_relations")]

    operations = [
        migrations.CreateModel(
            name="CustomProductTree",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("tree_no", models.CharField(max_length=40, unique=True)),
                ("name", models.CharField(max_length=255)),
                ("description", models.TextField(blank=True, default="")),
                ("sort_order", models.IntegerField(default=0)),
                ("is_active", models.BooleanField(default=True)),
                ("created_by_user_id", models.CharField(blank=True, default="", max_length=64)),
                ("updated_by_user_id", models.CharField(blank=True, default="", max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "db_table": "dev_custom_product_trees",
                "ordering": ["sort_order", "name", "id"],
            },
        ),
        migrations.CreateModel(
            name="CustomProductNode",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(choices=[("domain", "产品域"), ("directory", "目录"), ("product", "产品")], max_length=16)),
                ("name", models.CharField(max_length=255)),
                ("level_label", models.CharField(blank=True, default="", max_length=64)),
                ("depth", models.PositiveIntegerField(default=0)),
                ("path_key", models.CharField(blank=True, default="", max_length=2048)),
                ("sort_order", models.IntegerField(default=0)),
                ("is_active", models.BooleanField(default=True)),
                ("abbreviation", models.CharField(blank=True, default="", max_length=128)),
                ("model", models.CharField(blank=True, default="", max_length=128)),
                ("internal_code", models.CharField(blank=True, default="", max_length=128)),
                ("brand", models.CharField(blank=True, default="", max_length=128)),
                ("lifecycle", models.CharField(blank=True, default="", max_length=64)),
                ("cover_storage_key", models.CharField(blank=True, default="", max_length=500)),
                ("cover_original_name", models.CharField(blank=True, default="", max_length=255)),
                ("cover_content_type", models.CharField(blank=True, default="", max_length=128)),
                ("cover_size_bytes", models.PositiveBigIntegerField(default=0)),
                ("created_by_user_id", models.CharField(blank=True, default="", max_length=64)),
                ("updated_by_user_id", models.CharField(blank=True, default="", max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("parent", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="children", to="dev_management_api.customproductnode")),
                ("tree", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="nodes", to="dev_management_api.customproducttree")),
            ],
            options={
                "db_table": "dev_custom_product_nodes",
                "ordering": ["sort_order", "name", "id"],
            },
        ),
        migrations.AddIndex(
            model_name="customproducttree",
            index=models.Index(fields=["is_active", "sort_order"], name="idx_dev_custom_tree_active"),
        ),
        migrations.AddIndex(
            model_name="customproductnode",
            index=models.Index(fields=["tree", "parent", "sort_order"], name="idx_dev_custom_node_parent"),
        ),
        migrations.AddIndex(
            model_name="customproductnode",
            index=models.Index(fields=["tree", "kind", "is_active"], name="idx_dev_custom_node_kind"),
        ),
        migrations.AddIndex(
            model_name="customproductnode",
            index=models.Index(fields=["tree", "path_key"], name="idx_dev_custom_node_path"),
        ),
        migrations.AddConstraint(
            model_name="customproductnode",
            constraint=models.UniqueConstraint(condition=models.Q(("parent__isnull", True)), fields=("tree", "name"), name="uniq_dev_custom_root_name"),
        ),
        migrations.AddConstraint(
            model_name="customproductnode",
            constraint=models.UniqueConstraint(condition=models.Q(("parent__isnull", False)), fields=("tree", "parent", "name"), name="uniq_dev_custom_sibling_name"),
        ),
        migrations.AddConstraint(
            model_name="customproductnode",
            constraint=models.UniqueConstraint(condition=models.Q(("internal_code", ""), _negated=True), fields=("tree", "internal_code"), name="uniq_dev_custom_product_code"),
        ),
        migrations.AddField(
            model_name="developmentrequirement",
            name="product_source",
            field=models.CharField(choices=[("archive", "产品档案"), ("custom", "自定义产品树")], default="archive", max_length=16),
        ),
        migrations.AddField(
            model_name="developmentrequirement",
            name="custom_scope_node",
            field=models.ForeignKey(blank=True, db_column="custom_scope_node_id", null=True, on_delete=django.db.models.deletion.PROTECT, related_name="requirements", to="dev_management_api.customproductnode"),
        ),
        migrations.AlterField(
            model_name="developmentrequirement",
            name="product_scope_level",
            field=models.CharField(choices=[("productDomain", "产品域"), ("categoryA", "二级分类"), ("categoryB", "产品分类"), ("product", "具体产品"), ("customDomain", "自定义产品域"), ("customDirectory", "自定义目录"), ("customProduct", "自定义产品")], default="product", max_length=24),
        ),
        migrations.AddIndex(
            model_name="developmentrequirement",
            index=models.Index(fields=["product_source", "custom_scope_node"], name="idx_dev_req_custom_scope"),
        ),
        migrations.AddConstraint(
            model_name="developmentrequirement",
            constraint=models.CheckConstraint(condition=models.Q(models.Q(("custom_scope_node__isnull", True), ("product_source", "archive")), models.Q(("custom_scope_node__isnull", False), ("product_archive_id__isnull", True), ("product_source", "custom")), _connector="OR"), name="chk_dev_req_product_source"),
        ),
        migrations.AddField(
            model_name="developmentproject",
            name="product_source",
            field=models.CharField(blank=True, choices=[("archive", "产品档案"), ("custom", "自定义产品树")], default=None, max_length=16, null=True),
        ),
        migrations.AddField(
            model_name="developmentproject",
            name="custom_product",
            field=models.ForeignKey(blank=True, db_column="custom_product_id", null=True, on_delete=django.db.models.deletion.PROTECT, related_name="projects", to="dev_management_api.customproductnode"),
        ),
        migrations.AddIndex(
            model_name="developmentproject",
            index=models.Index(fields=["product_source", "custom_product"], name="idx_dev_proj_custom_prod"),
        ),
        migrations.RemoveConstraint(
            model_name="versionbranch",
            name="uniq_dev_active_main_product_name",
        ),
        migrations.AddField(
            model_name="versionbranch",
            name="product_source",
            field=models.CharField(choices=[("archive", "产品档案"), ("custom", "自定义产品树")], default="archive", max_length=16),
        ),
        migrations.AddField(
            model_name="versionbranch",
            name="custom_product",
            field=models.ForeignKey(blank=True, db_column="custom_product_id", null=True, on_delete=django.db.models.deletion.PROTECT, related_name="version_branches", to="dev_management_api.customproductnode"),
        ),
        migrations.AlterField(
            model_name="versionbranch",
            name="product_archive_id",
            field=models.PositiveBigIntegerField(blank=True, null=True),
        ),
        migrations.AddIndex(
            model_name="versionbranch",
            index=models.Index(fields=["product_source", "custom_product", "status"], name="idx_dev_ver_custom_product"),
        ),
        migrations.AddConstraint(
            model_name="versionbranch",
            constraint=models.UniqueConstraint(condition=models.Q(("branch_type", "main"), ("product_archive_id__isnull", False), ("product_source", "archive"), ("status", "active")), fields=("product_archive_id", "name"), name="uniq_dev_active_main_product_name"),
        ),
        migrations.AddConstraint(
            model_name="versionbranch",
            constraint=models.UniqueConstraint(condition=models.Q(("branch_type", "main"), ("custom_product__isnull", False), ("product_source", "custom"), ("status", "active")), fields=("custom_product", "name"), name="uniq_dev_active_main_custom_name"),
        ),
        migrations.RunPython(backfill_product_sources, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="developmentproject",
            constraint=models.CheckConstraint(condition=models.Q(models.Q(("custom_product__isnull", True), ("product_archive_id__isnull", True), ("product_source__isnull", True)), models.Q(("custom_product__isnull", True), ("product_archive_id__isnull", False), ("product_source", "archive")), models.Q(("custom_product__isnull", False), ("product_archive_id__isnull", True), ("product_source", "custom")), _connector="OR"), name="chk_dev_proj_product_source"),
        ),
        migrations.AddConstraint(
            model_name="versionbranch",
            constraint=models.CheckConstraint(condition=models.Q(models.Q(("custom_product__isnull", True), ("product_archive_id__isnull", False), ("product_source", "archive")), models.Q(("custom_product__isnull", False), ("product_archive_id__isnull", True), ("product_source", "custom")), _connector="OR"), name="chk_dev_version_product_source"),
        ),
    ]
