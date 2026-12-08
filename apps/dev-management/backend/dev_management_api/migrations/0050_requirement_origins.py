import django.db.models.deletion
from django.db import migrations, models

import dev_management_api.requirements.development_periods


VALID_MONTHS = tuple(f"{month}月" for month in range(1, 13))


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0049_project_stage_output_links")]

    operations = [
        migrations.AlterField(
            model_name="developmentrequirement",
            name="priority",
            field=models.CharField(
                blank=True,
                choices=[(f"P{index}", f"P{index}") for index in range(4)],
                default="P2",
                max_length=8,
            ),
        ),
        migrations.RemoveConstraint(
            model_name="developmentrequirement",
            name="chk_dev_req_month",
        ),
        migrations.RemoveConstraint(
            model_name="developmentrequirement",
            name="chk_dev_req_year",
        ),
        migrations.AlterField(
            model_name="developmentrequirement",
            name="development_month",
            field=models.CharField(
                blank=True,
                choices=[(month, month) for month in VALID_MONTHS],
                max_length=16,
                null=True,
            ),
        ),
        migrations.AlterField(
            model_name="developmentrequirement",
            name="development_year",
            field=models.PositiveSmallIntegerField(
                blank=True,
                default=dev_management_api.requirements.development_periods.current_development_year,
                null=True,
            ),
        ),
        migrations.AddConstraint(
            model_name="developmentrequirement",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(development_month__isnull=True)
                    | models.Q(development_month__in=VALID_MONTHS)
                ),
                name="chk_dev_req_month",
            ),
        ),
        migrations.AddConstraint(
            model_name="developmentrequirement",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(development_year__isnull=True)
                    | models.Q(development_year__gte=2000, development_year__lte=9999)
                ),
                name="chk_dev_req_year",
            ),
        ),
        migrations.AddConstraint(
            model_name="developmentrequirement",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(development_year__isnull=True, development_month__isnull=True)
                    | models.Q(development_year__isnull=False, development_month__isnull=False)
                ),
                name="chk_dev_req_period_pair",
            ),
        ),
        migrations.CreateModel(
            name="RequirementOrigin",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "origin_app",
                    models.CharField(
                        choices=[("maijie-mall", "maijie-mall")],
                        default="maijie-mall",
                        max_length=64,
                    ),
                ),
                ("source_id", models.CharField(max_length=255)),
                ("external_request_id", models.CharField(max_length=128)),
                ("payload_fingerprint", models.CharField(max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "requirement",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="origin",
                        to="dev_management_api.developmentrequirement",
                    ),
                ),
            ],
            options={"db_table": "dev_requirement_origins"},
        ),
        migrations.AddConstraint(
            model_name="requirementorigin",
            constraint=models.UniqueConstraint(
                fields=("origin_app", "external_request_id"),
                name="uniq_dev_req_origin_request",
            ),
        ),
        migrations.AddConstraint(
            model_name="requirementorigin",
            constraint=models.CheckConstraint(
                condition=models.Q(origin_app="maijie-mall"),
                name="chk_dev_req_origin_app",
            ),
        ),
        migrations.AddIndex(
            model_name="requirementorigin",
            index=models.Index(
                fields=["origin_app", "source_id"],
                name="idx_dev_req_origin_source",
            ),
        ),
    ]
