from django.db import migrations, models


def separate_summary_and_content(apps, schema_editor):
    announcement = apps.get_model("procurement_intelligence_api", "ProcurementAnnouncement")
    announcement.objects.filter(content_is_full=False).exclude(content="").update(
        summary=models.F("content"),
        content="",
    )


class Migration(migrations.Migration):
    dependencies = [
        ("procurement_intelligence_api", "0008_procurement_source_content_raw"),
    ]

    operations = [
        migrations.AddField(
            model_name="procurementannouncement",
            name="summary",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.RunPython(separate_summary_and_content, migrations.RunPython.noop),
    ]
