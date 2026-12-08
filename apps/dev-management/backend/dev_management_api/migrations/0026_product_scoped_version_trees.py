from django.db import migrations, models
import django.db.models.deletion


def _legacy_main_name(project, branch):
    project_no = str(project.project_no or branch.branch_no or branch.pk).strip()
    project_name = str(project.name or "").strip()
    prefix = f"{project_no} · " if project_name else project_no
    if not project_name:
        return prefix[:255]
    return f"{prefix}{project_name[:max(0, 255 - len(prefix))]}"


def migrate_version_branches(apps, schema_editor):
    VersionBranch = apps.get_model("dev_management_api", "VersionBranch")
    VersionLog = apps.get_model("dev_management_api", "VersionLog")

    invalid = []
    orphan_version_ids = list(
        VersionLog.objects.filter(branch_id__isnull=True)
        .order_by("id")
        .values_list("id", flat=True)[:20]
    )
    invalid.extend(f"version={version_id}:missing-branch" for version_id in orphan_version_ids)

    for branch in VersionBranch.objects.select_related(
        "project",
        "parent_branch",
        "base_version",
    ).order_by("id"):
        project = branch.project
        if project is None or not project.product_archive_id:
            invalid.append(f"branch={branch.pk}:missing-product")
            continue
        if branch.branch_type != "main" and (
            branch.parent_branch_id is None or branch.base_version_id is None
        ):
            invalid.append(f"branch={branch.pk}:missing-source")
            continue
        if branch.branch_type != "main" and (
            branch.base_version.branch_id != branch.parent_branch_id
            or branch.parent_branch.project_id != branch.project_id
        ):
            invalid.append(f"branch={branch.pk}:invalid-source")
            continue
        if branch.branch_type == "main" and (
            branch.parent_branch_id is not None or branch.base_version_id is not None
        ):
            invalid.append(f"branch={branch.pk}:invalid-main-source")

    if invalid:
        preview = ", ".join(invalid[:20])
        suffix = " ..." if len(invalid) > 20 else ""
        raise RuntimeError(
            "Cannot migrate version branches with unresolved product/source data: "
            f"{preview}{suffix}"
        )

    for branch in VersionBranch.objects.select_related("project").order_by("id"):
        project = branch.project
        branch.product_archive_id = project.product_archive_id
        branch.product_domain_name = project.product_domain_name
        branch.product_category_a_name = project.product_category_a_name
        branch.product_category_b_name = project.product_category_b_name
        branch.product_name_snapshot = project.product_name_snapshot
        branch.product_kingdee_code_snapshot = project.product_kingdee_code_snapshot
        if branch.branch_type == "main":
            branch.name = _legacy_main_name(project, branch)
        else:
            branch.branch_type = "iterating"
        branch.save(update_fields=[
            "name",
            "branch_type",
            "product_archive_id",
            "product_domain_name",
            "product_category_a_name",
            "product_category_b_name",
            "product_name_snapshot",
            "product_kingdee_code_snapshot",
        ])


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0025_product_archive_catalog")]

    operations = [
        migrations.RemoveConstraint(
            model_name="versionbranch",
            name="uniq_dev_active_main_project",
        ),
        migrations.RemoveConstraint(
            model_name="versionbranch",
            name="uniq_dev_active_project_branch",
        ),
        migrations.RemoveIndex(
            model_name="versionbranch",
            name="idx_dev_ver_branch_project",
        ),
        migrations.AddField(
            model_name="versionbranch",
            name="product_archive_id",
            field=models.PositiveBigIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="versionbranch",
            name="product_category_a_name",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="versionbranch",
            name="product_category_b_name",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="versionbranch",
            name="product_domain_name",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="versionbranch",
            name="product_kingdee_code_snapshot",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="versionbranch",
            name="product_name_snapshot",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.RunPython(migrate_version_branches, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="versionbranch",
            name="branch_type",
            field=models.CharField(
                choices=[
                    ("main", "主干"),
                    ("iterating", "迭代分支"),
                    ("frozen", "不迭代分支"),
                ],
                default="main",
                max_length=16,
            ),
        ),
        migrations.AlterField(
            model_name="versionbranch",
            name="parent_branch",
            field=models.ForeignKey(
                blank=True,
                db_column="parent_branch_id",
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="child_branches",
                to="dev_management_api.versionbranch",
            ),
        ),
        migrations.AlterField(
            model_name="versionlog",
            name="branch",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="logs",
                to="dev_management_api.versionbranch",
            ),
        ),
        migrations.RemoveField(
            model_name="versionbranch",
            name="project",
        ),
        migrations.AlterField(
            model_name="versionbranch",
            name="product_archive_id",
            field=models.PositiveBigIntegerField(),
        ),
        migrations.AddIndex(
            model_name="versionbranch",
            index=models.Index(
                fields=["product_archive_id", "status"],
                name="idx_dev_ver_branch_product",
            ),
        ),
        migrations.AddConstraint(
            model_name="versionbranch",
            constraint=models.UniqueConstraint(
                condition=models.Q(branch_type="main", status="active"),
                fields=("product_archive_id", "name"),
                name="uniq_dev_active_main_product_name",
            ),
        ),
        migrations.AddConstraint(
            model_name="versionbranch",
            constraint=models.UniqueConstraint(
                condition=models.Q(
                    branch_type__in=("iterating", "frozen"),
                    parent_branch__isnull=False,
                    status="active",
                ),
                fields=("parent_branch", "name"),
                name="uniq_dev_active_sibling_branch_name",
            ),
        ),
        migrations.AddConstraint(
            model_name="versionbranch",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(
                        base_version__isnull=True,
                        branch_type="main",
                        parent_branch__isnull=True,
                    )
                    | models.Q(
                        base_version__isnull=False,
                        branch_type__in=("iterating", "frozen"),
                        parent_branch__isnull=False,
                    )
                ),
                name="chk_dev_version_branch_shape",
            ),
        ),
    ]
