from django.db import migrations
from django.utils import timezone


def cleanup_empty_solution_workspaces(apps, schema_editor):
    Solution = apps.get_model("maijie_mall_api", "Solution")
    SolutionItem = apps.get_model("maijie_mall_api", "SolutionItem")
    SolutionWorkingDraft = apps.get_model("maijie_mall_api", "SolutionWorkingDraft")
    database = schema_editor.connection.alias

    saved_repositories = Solution.objects.using(database).filter(
        is_deleted=False,
        version_no__gt=0,
    ).values("repository_id")
    item_solution_ids = SolutionItem.objects.using(database).values("solution_id")
    draft_solution_ids = SolutionWorkingDraft.objects.using(database).values("solution_id")
    Solution.objects.using(database).filter(
        is_deleted=False,
        version_no=0,
    ).exclude(
        repository_id__in=saved_repositories,
    ).exclude(
        id__in=item_solution_ids,
    ).exclude(
        id__in=draft_solution_ids,
    ).update(
        is_deleted=True,
        is_current=False,
        updated_at=timezone.now(),
    )


class Migration(migrations.Migration):
    dependencies = [
        ("maijie_mall_api", "0043_solutiontemplateworkingdraft"),
    ]

    operations = [
        migrations.RunPython(cleanup_empty_solution_workspaces, migrations.RunPython.noop),
    ]
