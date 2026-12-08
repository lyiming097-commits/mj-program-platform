import re
from urllib.parse import urlsplit

from django.db import migrations, models
import django.db.models.deletion


HTTP_LINK_PATTERN = re.compile(r"https?://[^\s<>\"'，。；：！？、）】》」』]+", re.IGNORECASE)
TRAILING_LINK_PUNCTUATION = re.compile(r"[.,;:!?)\]}，。；：！？、）】》」』]+$")


def copy_historical_output_links(apps, schema_editor):
    ProjectStageOutput = apps.get_model("dev_management_api", "ProjectStageOutput")
    ProjectStageOutputLink = apps.get_model("dev_management_api", "ProjectStageOutputLink")
    database = schema_editor.connection.alias
    pending = []
    outputs = ProjectStageOutput.objects.using(database).exclude(result_text="").only("id", "result_text")
    for output in outputs.iterator(chunk_size=500):
        seen = set()
        sort_order = 0
        for candidate in HTTP_LINK_PATTERN.findall(output.result_text or ""):
            url = TRAILING_LINK_PUNCTUATION.sub("", candidate)
            if not url or url in seen:
                continue
            parsed = urlsplit(url)
            if len(url) > 2048 or parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
                continue
            seen.add(url)
            pending.append(ProjectStageOutputLink(
                stage_output_id=output.pk,
                name=parsed.hostname[:255],
                url=url,
                sort_order=sort_order,
            ))
            sort_order += 1
    if pending:
        ProjectStageOutputLink.objects.using(database).bulk_create(pending, batch_size=500)


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0048_requirement_stage")]

    operations = [
        migrations.CreateModel(
            name="ProjectStageOutputLink",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(blank=True, default="", max_length=255)),
                ("url", models.URLField(max_length=2048)),
                ("sort_order", models.PositiveIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("stage_output", models.ForeignKey(db_column="stage_output_id", on_delete=django.db.models.deletion.CASCADE, related_name="links", to="dev_management_api.projectstageoutput")),
            ],
            options={
                "db_table": "dev_project_stage_output_links",
                "ordering": ["sort_order", "id"],
            },
        ),
        migrations.AddConstraint(
            model_name="projectstageoutputlink",
            constraint=models.UniqueConstraint(fields=("stage_output", "url"), name="uniq_dev_stage_output_url"),
        ),
        migrations.AddIndex(
            model_name="projectstageoutputlink",
            index=models.Index(fields=["stage_output", "sort_order"], name="idx_dev_output_link_order"),
        ),
        migrations.RunPython(copy_historical_output_links, migrations.RunPython.noop),
    ]
