from django.db import migrations, models


def convert_requirement_types(apps, schema_editor):
    requirement = apps.get_model("prototype_management_api", "SoftwareDefect")
    alias = schema_editor.connection.alias
    requirement.objects.using(alias).filter(defect_type="产品优化").update(defect_type="原型优化")
    requirement.objects.using(alias).filter(defect_type="新产品开发").update(defect_type="新原型开发")


def restore_requirement_types(apps, schema_editor):
    requirement = apps.get_model("prototype_management_api", "SoftwareDefect")
    alias = schema_editor.connection.alias
    requirement.objects.using(alias).filter(defect_type="原型优化").update(defect_type="产品优化")
    requirement.objects.using(alias).filter(defect_type="新原型开发").update(defect_type="新产品开发")


class Migration(migrations.Migration):
    dependencies = [("prototype_management_api", "0004_architecture_attachments")]

    operations = [
        migrations.RemoveConstraint("customproducttree", "chk_ps_custom_tree_product_type"),
        migrations.RemoveConstraint("customproductnode", "uniq_ps_custom_product_code"),
        migrations.RemoveConstraint("productcomment", "chk_ps_comment_target"),
        migrations.RemoveIndex("customproductnode", "idx_ps_custom_node_kind"),
        migrations.RemoveIndex("productcomment", "idx_ps_comment_archive"),
        migrations.RemoveIndex("productcomment", "idx_ps_comment_custom"),
        migrations.RenameField("productcomment", "custom_product", "node"),
        migrations.RenameField("productcomment", "product_name_snapshot", "node_name_snapshot"),
        migrations.AlterField(
            "productcomment", "node",
            models.ForeignKey(on_delete=models.CASCADE, related_name="comments", to="prototype_management_api.customproductnode"),
        ),
        migrations.AddIndex(
            "productcomment",
            models.Index(fields=["node", "deleted_at", "created_at"], name="idx_ps_comment_custom"),
        ),
        migrations.RemoveField("productcomment", "product_source"),
        migrations.RemoveField("productcomment", "product_archive_id"),
        migrations.RemoveField("customproducttree", "product_type"),
        migrations.RemoveField("customproductnode", "kind"),
        migrations.RemoveField("customproductnode", "abbreviation"),
        migrations.RemoveField("customproductnode", "model"),
        migrations.RemoveField("customproductnode", "internal_code"),
        migrations.RemoveField("customproductnode", "brand"),
        migrations.RemoveField("customproductnode", "lifecycle"),
        migrations.RemoveField("softwaredefect", "product_scope_level"),
        migrations.RunPython(convert_requirement_types, restore_requirement_types),
        migrations.AlterField(
            "softwaredefect", "defect_type",
            models.CharField(choices=[("原型优化", "原型优化"), ("新原型开发", "新原型开发"), ("问题修复", "问题修复")], max_length=64),
        ),
    ]
