from django.db import migrations, models


def backfill_requirement_scopes_and_relations(apps, schema_editor):
    Requirement = apps.get_model("dev_management_api", "DevelopmentRequirement")
    Project = apps.get_model("dev_management_api", "DevelopmentProject")
    ProjectRequirement = apps.get_model("dev_management_api", "ProjectRequirement")
    VersionLog = apps.get_model("dev_management_api", "VersionLog")
    VersionRequirement = apps.get_model("dev_management_api", "VersionRequirement")

    Requirement.objects.all().update(product_scope_level="product")
    ProjectRequirement.objects.all().update(is_manual=True)
    VersionRequirement.objects.all().update(is_manual=True)

    for requirement in Requirement.objects.filter(
        deleted_at__isnull=True,
        product_archive_id__isnull=False,
    ).iterator():
        project_ids = Project.objects.filter(
            deleted_at__isnull=True,
            product_archive_id=requirement.product_archive_id,
        ).values_list("id", flat=True)
        for project_id in project_ids.iterator():
            link, created = ProjectRequirement.objects.get_or_create(
                project_id=project_id,
                requirement_id=requirement.id,
                defaults={"is_manual": False, "is_inherited": True},
            )
            if not created and not link.is_inherited:
                link.is_inherited = True
                link.save(update_fields=["is_inherited"])

        version_ids = VersionLog.objects.filter(
            deleted_at__isnull=True,
            branch__product_archive_id=requirement.product_archive_id,
        ).values_list("id", flat=True)
        for version_id in version_ids.iterator():
            link, created = VersionRequirement.objects.get_or_create(
                version_log_id=version_id,
                requirement_id=requirement.id,
                defaults={"is_manual": False, "is_inherited": True},
            )
            if not created and not link.is_inherited:
                link.is_inherited = True
                link.save(update_fields=["is_inherited"])

    for requirement in Requirement.objects.filter(
        status="开发中",
        deleted_at__isnull=True,
    ).iterator():
        link = ProjectRequirement.objects.filter(
            requirement_id=requirement.id,
            is_manual=True,
            project__deleted_at__isnull=True,
        ).order_by("created_at", "id").first()
        if link is not None:
            link.is_conversion = True
            link.save(update_fields=["is_conversion"])


def reverse_inherited_relations(apps, schema_editor):
    ProjectRequirement = apps.get_model("dev_management_api", "ProjectRequirement")
    VersionRequirement = apps.get_model("dev_management_api", "VersionRequirement")

    ProjectRequirement.objects.filter(is_inherited=True, is_manual=False).delete()
    VersionRequirement.objects.filter(is_inherited=True, is_manual=False).delete()
    ProjectRequirement.objects.update(is_inherited=False, is_conversion=False)
    VersionRequirement.objects.update(is_inherited=False)


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0032_three_level_permissions")]

    operations = [
        migrations.AddField(
            model_name="developmentrequirement",
            name="product_scope_level",
            field=models.CharField(
                choices=[
                    ("productDomain", "产品域"),
                    ("categoryA", "二级分类"),
                    ("categoryB", "产品分类"),
                    ("product", "具体产品"),
                ],
                default="product",
                max_length=24,
            ),
        ),
        migrations.AddField(
            model_name="projectrequirement",
            name="is_conversion",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="projectrequirement",
            name="is_inherited",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="projectrequirement",
            name="is_manual",
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name="versionrequirement",
            name="is_inherited",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="versionrequirement",
            name="is_manual",
            field=models.BooleanField(default=True),
        ),
        migrations.RunPython(
            backfill_requirement_scopes_and_relations,
            reverse_inherited_relations,
        ),
    ]
