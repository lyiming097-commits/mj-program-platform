from django.db import migrations, models


def backfill_project_product_scope(apps, schema_editor):
    DevelopmentProject = apps.get_model("dev_management_api", "DevelopmentProject")

    projects = DevelopmentProject.objects.filter(
        company_name="",
        product_camp_name="",
        product_name="",
    ).prefetch_related("requirement_links__requirement")
    for project in projects.iterator(chunk_size=200):
        scopes = {
            (
                link.requirement.company_name.strip(),
                link.requirement.product_camp_name.strip(),
                link.requirement.product_name.strip(),
            )
            for link in project.requirement_links.all()
            if (
                link.requirement.company_name.strip()
                and link.requirement.product_camp_name.strip()
                and link.requirement.product_name.strip()
            )
        }
        if len(scopes) != 1:
            continue
        company, product_camp, product = scopes.pop()
        DevelopmentProject.objects.filter(pk=project.pk).update(
            company_name=company,
            product_camp_name=product_camp,
            product_name=product,
        )


class Migration(migrations.Migration):

    dependencies = [
        ("dev_management_api", "0015_app_permission_roles"),
    ]

    operations = [
        migrations.AddField(
            model_name="developmentproject",
            name="company_name",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="developmentproject",
            name="product_camp_name",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="developmentproject",
            name="product_name",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.RunPython(backfill_project_product_scope, migrations.RunPython.noop),
        migrations.AddIndex(
            model_name="developmentproject",
            index=models.Index(
                fields=["company_name", "product_camp_name", "product_name"],
                name="idx_dev_project_product",
            ),
        ),
    ]
