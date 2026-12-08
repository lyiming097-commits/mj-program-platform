from django.db import migrations, models


def guard_reverse(apps, schema_editor):
    Definition = apps.get_model("dev_management_api", "MaterialDefinition")
    if Definition.objects.filter(deleted_at__isnull=False).exists():
        raise RuntimeError("存在已删除默认项，请使用发布前备份回滚，不能丢弃删除标记或恢复历史入口")


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0086_material_definitions")]
    operations = [
        migrations.AddField(model_name="materialdefinition", name="deleted_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.RemoveConstraint(model_name="materialdefinition", name="uniq_dev_material_definition_name"),
        migrations.AddConstraint(model_name="materialdefinition", constraint=models.UniqueConstraint(
            fields=("material_area", "name"), condition=models.Q(deleted_at__isnull=True), name="uniq_dev_material_definition_name")),
        migrations.RunPython(migrations.RunPython.noop, guard_reverse),
    ]
