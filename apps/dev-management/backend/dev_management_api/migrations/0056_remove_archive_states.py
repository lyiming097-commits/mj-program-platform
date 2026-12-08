from itertools import islice

from django.db import migrations, models


def complete_archived_records(apps, schema_editor):
    alias = schema_editor.connection.alias
    for name in ("DevelopmentRequirement", "SoftwareDefect"):
        apps.get_model("dev_management_api", name).objects.using(alias).filter(
            stage="已归档",
        ).update(stage="已完成")

    Project = apps.get_model("dev_management_api", "DevelopmentProject")
    records = Project.objects.using(alias).filter(status="已归档").only(
        "pk", "status", "extension",
    ).iterator(chunk_size=500)
    while batch := list(islice(records, 500)):
        for project in batch:
            project.status = "已完成"
            project.extension = dict(project.extension or {})
            project.extension.pop("archivedStatus", None)
        Project.objects.using(alias).bulk_update(batch, ["status", "extension"])


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0055_customproducttree_product_type")]

    operations = [
        # Historical audit snapshots stay unchanged. Reversing the schema must
        # never turn originally completed records into archived records.
        migrations.RunPython(complete_archived_records, migrations.RunPython.noop),
        migrations.RemoveConstraint(
            model_name="developmentrequirement", name="chk_dev_req_stage",
        ),
        migrations.RemoveConstraint(
            model_name="softwaredefect", name="chk_dev_defect_stage",
        ),
        migrations.AlterField(
            model_name="developmentproject", name="status",
            field=models.CharField(
                choices=[(value, value) for value in (
                    "开发立项", "方案确认", "详细设计", "样机验证", "小批中试", "正式上市", "暂停", "已完成",
                )], default="开发立项", max_length=32,
            ),
        ),
        migrations.AlterField(
            model_name="developmentrequirement", name="stage",
            field=models.CharField(
                choices=[(value, value) for value in (
                    "待审核", "未排期", "排期中", "开发中", "暂停", "已完成", "已驳回",
                )], default="未排期", max_length=32,
            ),
        ),
        migrations.AlterField(
            model_name="softwaredefect", name="stage",
            field=models.CharField(
                choices=[(value, value) for value in (
                    "未排期", "排期中", "开发中", "暂停", "已完成",
                )], default="未排期", max_length=32,
            ),
        ),
        migrations.AddConstraint(
            model_name="developmentproject",
            constraint=models.CheckConstraint(
                condition=~models.Q(status="已归档"), name="chk_dev_proj_not_archived",
            ),
        ),
        migrations.AddConstraint(
            model_name="developmentrequirement",
            constraint=models.CheckConstraint(
                condition=models.Q(stage__in=(
                    "待审核", "未排期", "排期中", "开发中", "暂停", "已完成", "已驳回",
                )), name="chk_dev_req_stage",
            ),
        ),
        migrations.AddConstraint(
            model_name="softwaredefect",
            constraint=models.CheckConstraint(
                condition=models.Q(stage__in=(
                    "未排期", "排期中", "开发中", "暂停", "已完成",
                )), name="chk_dev_defect_stage",
            ),
        ),
    ]
