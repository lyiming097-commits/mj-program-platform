import uuid

from django.db import migrations, models
import django.db.models.deletion


def backfill_versions(apps, _schema_editor):
    Solution = apps.get_model("maijie_mall_api", "Solution")
    SolutionItem = apps.get_model("maijie_mall_api", "SolutionItem")
    for opportunity_id in Solution.objects.values_list("opportunity_id", flat=True).distinct():
        repository_id = uuid.uuid4()
        previous_id = None
        versions = list(Solution.objects.filter(opportunity_id=opportunity_id).order_by("created_at", "id"))
        for version_no, solution in enumerate(versions, 1):
            Solution.objects.filter(pk=solution.pk).update(
                repository_id=repository_id,
                version_no=version_no,
                base_version_id=previous_id,
                review_status="approved",
                is_current=version_no == len(versions),
            )
            previous_id = solution.pk
    for item_id in SolutionItem.objects.values_list("id", flat=True):
        SolutionItem.objects.filter(pk=item_id).update(lineage_key=uuid.uuid4())


def seed_project_manager(apps, _schema_editor):
    Permission = apps.get_model("maijie_mall_api", "Permission")
    Role = apps.get_model("maijie_mall_api", "Role")
    review_permission, _ = Permission.objects.update_or_create(
        code="solution.review",
        defaults={"name": "审核方案版本", "type": "action", "sort_order": 18},
    )
    project_permissions = Permission.objects.filter(code__in={
        "mall.menu", "opportunity.menu", "opportunity.edit", "solution.edit",
        "solution.export", "solution.review", "task.menu",
    })
    role, _ = Role.objects.update_or_create(
        code="project_manager",
        defaults={"name": "项目管理员", "status": "active"},
    )
    role.permissions.set(project_permissions)
    admin = Role.objects.filter(code="admin", status="active").first()
    if admin:
        admin.permissions.add(review_permission)


class Migration(migrations.Migration):
    dependencies = [("maijie_mall_api", "0009_rename_cart_permission")]
    operations = [
        migrations.AddField(model_name="solution", name="repository_id", field=models.UUIDField(default=uuid.uuid4, db_index=True, editable=False)),
        migrations.AddField(model_name="solution", name="version_no", field=models.PositiveIntegerField(default=1)),
        migrations.AddField(model_name="solution", name="base_version", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="derived_versions", to="maijie_mall_api.solution")),
        migrations.AddField(model_name="solution", name="review_status", field=models.CharField(db_index=True, default="draft", max_length=20)),
        migrations.AddField(model_name="solution", name="submitted_by", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="submitted_solution_versions", to="maijie_mall_api.appuser")),
        migrations.AddField(model_name="solution", name="submitted_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="solution", name="reviewed_by", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="reviewed_solution_versions", to="maijie_mall_api.appuser")),
        migrations.AddField(model_name="solution", name="reviewed_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="solution", name="review_comment", field=models.TextField(blank=True)),
        migrations.AddField(model_name="solutionitem", name="lineage_key", field=models.UUIDField(default=uuid.uuid4, db_index=True, editable=False)),
        migrations.RunPython(backfill_versions, migrations.RunPython.noop),
        migrations.AddConstraint(model_name="solution", constraint=models.UniqueConstraint(fields=("repository_id", "version_no"), name="unique_solution_repository_version")),
        migrations.AddConstraint(
            model_name="solution",
            constraint=models.UniqueConstraint(
                condition=models.Q(("is_current", True)),
                fields=("repository_id",),
                name="unique_current_solution_version",
            ),
        ),
        migrations.RunPython(seed_project_manager, migrations.RunPython.noop),
    ]
