from django.db import migrations, models
from django.db.models import F


VERSION_OFFSET = 1_000_000


def shift_versions_down(apps, _schema_editor):
    Solution = apps.get_model("maijie_mall_api", "Solution")
    Solution.objects.update(version_no=F("version_no") + VERSION_OFFSET)
    Solution.objects.update(version_no=F("version_no") - VERSION_OFFSET - 1)


def shift_versions_up(apps, _schema_editor):
    Solution = apps.get_model("maijie_mall_api", "Solution")
    Solution.objects.update(version_no=F("version_no") + VERSION_OFFSET)
    Solution.objects.update(version_no=F("version_no") - VERSION_OFFSET + 1)


class Migration(migrations.Migration):
    # PostgreSQL must commit the version updates before altering the same table.
    atomic = False

    dependencies = [("maijie_mall_api", "0010_solution_version_review")]

    operations = [
        migrations.RunPython(shift_versions_down, shift_versions_up),
        migrations.AlterField(
            model_name="solution",
            name="version_no",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.RemoveField(model_name="solution", name="is_pinned"),
    ]
