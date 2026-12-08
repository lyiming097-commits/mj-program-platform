from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0076_requirement_tree_preferences")]

    operations = [
        migrations.AddField(
            model_name="softwaredefect",
            name="product_source",
            field=models.CharField(
                choices=[("archive", "产品档案"), ("custom", "自定义产品树")],
                default="custom",
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name="softwaredefect",
            name="product_archive_id",
            field=models.PositiveBigIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="softwaredefect",
            name="product_domain_name",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="softwaredefect",
            name="product_category_a_name",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="softwaredefect",
            name="product_category_b_name",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="softwaredefect",
            name="product_name_snapshot",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="softwaredefect",
            name="product_kingdee_code_snapshot",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AlterField(
            model_name="softwaredefect",
            name="custom_scope_node",
            field=models.ForeignKey(
                blank=True,
                db_column="custom_scope_node_id",
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="software_defects",
                to="dev_management_api.customproductnode",
            ),
        ),
        migrations.AlterField(
            model_name="softwaredefect",
            name="product_scope_level",
            field=models.CharField(
                choices=[
                    ("productDomain", "产品域"),
                    ("categoryA", "二级分类"),
                    ("categoryB", "产品分类"),
                    ("product", "具体产品"),
                    ("customDomain", "自定义产品域"),
                    ("customDirectory", "自定义目录"),
                    ("customProduct", "自定义产品"),
                ],
                max_length=24,
            ),
        ),
        migrations.AddIndex(
            model_name="softwaredefect",
            index=models.Index(fields=["product_archive_id"], name="idx_dev_defect_archive"),
        ),
        migrations.AddConstraint(
            model_name="softwaredefect",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(product_source="custom", custom_scope_node__isnull=False, product_archive_id__isnull=True)
                    | models.Q(product_source="archive", custom_scope_node__isnull=True)
                ),
                name="chk_dev_defect_product_source",
            ),
        ),
    ]
