from django.db import migrations, models


def protect_deleted_history(apps, schema_editor):
    for name in ("CustomProductTree", "CustomProductNode"):
        model = apps.get_model("dev_management_api", name)
        if model._base_manager.using(schema_editor.connection.alias).filter(deleted_at__isnull=False).exists():
            raise RuntimeError("存在已删除的产品目录历史记录，不能回滚目录删除迁移，以免恢复已删除目录或丢失历史归属")


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0071_mall_statistics_exclusion")]

    operations = [
        migrations.AlterModelOptions(
            name="customproductnode",
            options={"base_manager_name": "all_objects", "default_manager_name": "objects", "ordering": ["sort_order", "name", "id"]},
        ),
        migrations.AlterModelOptions(
            name="customproducttree",
            options={"base_manager_name": "all_objects", "default_manager_name": "objects", "ordering": ["sort_order", "name", "id"]},
        ),
        migrations.AlterModelManagers(
            name="customproductnode",
            managers=[("objects", models.Manager()), ("all_objects", models.Manager())],
        ),
        migrations.AlterModelManagers(
            name="customproducttree",
            managers=[("objects", models.Manager()), ("all_objects", models.Manager())],
        ),
        migrations.RemoveConstraint(model_name="customproductnode", name="uniq_dev_custom_root_name"),
        migrations.RemoveConstraint(model_name="customproductnode", name="uniq_dev_custom_sibling_name"),
        migrations.RemoveConstraint(model_name="customproductnode", name="uniq_dev_custom_product_code"),
        migrations.AddField(model_name="customproductnode", name="deleted_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="customproducttree", name="deleted_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.AddConstraint(
            model_name="customproductnode",
            constraint=models.UniqueConstraint(
                fields=["tree", "name"], condition=models.Q(parent__isnull=True, deleted_at__isnull=True),
                name="uniq_dev_custom_root_name",
            ),
        ),
        migrations.AddConstraint(
            model_name="customproductnode",
            constraint=models.UniqueConstraint(
                fields=["tree", "parent", "name"], condition=models.Q(parent__isnull=False, deleted_at__isnull=True),
                name="uniq_dev_custom_sibling_name",
            ),
        ),
        migrations.AddConstraint(
            model_name="customproductnode",
            constraint=models.UniqueConstraint(
                fields=["tree", "internal_code"], condition=~models.Q(internal_code="") & models.Q(deleted_at__isnull=True),
                name="uniq_dev_custom_product_code",
            ),
        ),
        migrations.RunPython(migrations.RunPython.noop, protect_deleted_history),
    ]
