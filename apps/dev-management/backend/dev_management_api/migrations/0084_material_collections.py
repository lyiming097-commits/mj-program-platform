from django.db import migrations, models
import django.db.models.deletion
from django.utils import timezone


def assign_default_workspaces(apps, schema_editor):
    Workspace = apps.get_model("dev_management_api", "DevelopmentMaterialWorkspace")
    Folder = apps.get_model("dev_management_api", "DevelopmentMaterialFolder")
    Link = apps.get_model("dev_management_api", "DevelopmentMaterialAttachment")
    for folder in Folder.objects.all().iterator():
        identity = folder.product_archive_id if folder.product_source == "archive" else folder.custom_product_id
        area, _ = Workspace.objects.get_or_create(product_key=f"{folder.product_source}:{identity}", kind="development")
        Folder.objects.filter(pk=folder.pk).update(workspace_id=area.pk)
        if Link.objects.filter(folder_id=folder.pk).exclude(workspace_id=area.pk).exists():
            raise RuntimeError("资料目录与现有文件工作区不一致，请核对后重试迁移")


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0083_development_material_file_manager")]
    operations = [
        migrations.AlterField(model_name="developmentmaterialworkspace", name="product_key", field=models.CharField(max_length=80)),
        migrations.AddField(model_name="developmentmaterialworkspace", name="kind", field=models.CharField(choices=[("development", "开发资料"), ("collection", "资料夹")], default="development", max_length=16)),
        migrations.AddField(model_name="developmentmaterialworkspace", name="sort_order", field=models.PositiveIntegerField(default=0)),
        migrations.AddField(model_name="developmentmaterialworkspace", name="name", field=models.CharField(blank=True, default="", max_length=255)),
        migrations.AddField(model_name="developmentmaterialworkspace", name="created_by_user_id", field=models.CharField(blank=True, default="", max_length=64)),
        migrations.AddField(model_name="developmentmaterialworkspace", name="updated_by_user_id", field=models.CharField(blank=True, default="", max_length=64)),
        migrations.AddField(model_name="developmentmaterialworkspace", name="created_at", field=models.DateTimeField(auto_now_add=True, default=timezone.now), preserve_default=False),
        migrations.AddField(model_name="developmentmaterialworkspace", name="updated_at", field=models.DateTimeField(auto_now=True)),
        migrations.AddField(model_name="developmentmaterialworkspace", name="deleted_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.AddConstraint(model_name="developmentmaterialworkspace", constraint=models.UniqueConstraint(condition=models.Q(kind="development"), fields=("product_key",), name="uniq_dev_material_default_area")),
        migrations.AddConstraint(model_name="developmentmaterialworkspace", constraint=models.UniqueConstraint(condition=models.Q(kind="collection", deleted_at__isnull=True), fields=("product_key", "name"), name="uniq_dev_material_collection")),
        migrations.AddField(model_name="developmentmaterialfolder", name="workspace", field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name="folders", to="dev_management_api.developmentmaterialworkspace")),
        migrations.RunPython(assign_default_workspaces, migrations.RunPython.noop),
        migrations.AlterField(model_name="developmentmaterialfolder", name="workspace", field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="folders", to="dev_management_api.developmentmaterialworkspace")),
        migrations.RemoveConstraint(model_name="developmentmaterialfolder", name="uniq_dev_mat_archive_root"),
        migrations.RemoveConstraint(model_name="developmentmaterialfolder", name="uniq_dev_mat_custom_root"),
        migrations.AddConstraint(model_name="developmentmaterialfolder", constraint=models.UniqueConstraint(condition=models.Q(deleted_at__isnull=True, parent_folder__isnull=True), fields=("workspace", "name"), name="uniq_dev_mat_workspace_root")),
    ]
