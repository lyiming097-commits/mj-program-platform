import django.db.models.deletion
from django.db import migrations, models


def assign_branch_projects(apps, schema_editor):
    DevelopmentProject = apps.get_model("dev_management_api", "DevelopmentProject")
    ProjectRequirement = apps.get_model("dev_management_api", "ProjectRequirement")
    VersionBranch = apps.get_model("dev_management_api", "VersionBranch")
    VersionProject = apps.get_model("dev_management_api", "VersionProject")
    VersionRequirement = apps.get_model("dev_management_api", "VersionRequirement")

    branches = {branch.pk: branch for branch in VersionBranch.objects.all()}

    def root_id(branch):
        visited = set()
        current = branch
        while current.parent_branch_id and current.parent_branch_id not in visited:
            visited.add(current.pk)
            parent = branches.get(current.parent_branch_id)
            if parent is None:
                break
            current = parent
        return current.pk

    components = {}
    for branch in branches.values():
        components.setdefault(root_id(branch), []).append(branch)

    for component in components.values():
        branch_ids = [branch.pk for branch in component]
        version_project_ids = set(
            VersionProject.objects.filter(version_log__branch_id__in=branch_ids)
            .values_list("project_id", flat=True)
        )
        requirement_ids = VersionRequirement.objects.filter(
            version_log__branch_id__in=branch_ids,
        ).values_list("requirement_id", flat=True)
        requirement_project_ids = set(
            ProjectRequirement.objects.filter(requirement_id__in=requirement_ids)
            .values_list("project_id", flat=True)
        )
        project_ids = version_project_ids | requirement_project_ids
        if len(project_ids) > 1:
            branch_nos = ", ".join(sorted(branch.branch_no for branch in component))
            project_nos = ", ".join(
                DevelopmentProject.objects.filter(pk__in=project_ids)
                .order_by("project_no")
                .values_list("project_no", flat=True)
            )
            raise RuntimeError(
                f"Version tree [{branch_nos}] maps to multiple projects [{project_nos}]. "
                "Resolve the legacy version-project links before migrating."
            )
        if project_ids:
            VersionBranch.objects.filter(pk__in=branch_ids).update(project_id=next(iter(project_ids)))

    duplicate_main = (
        VersionBranch.objects.filter(project_id__isnull=False, branch_type="main", status="active")
        .values("project_id")
        .annotate(total=models.Count("id"))
        .filter(total__gt=1)
        .order_by("project_id")
        .first()
    )
    if duplicate_main:
        raise RuntimeError(
            f"Project {duplicate_main['project_id']} has multiple active main branches. "
            "Resolve them before migrating."
        )

    duplicate_name = (
        VersionBranch.objects.filter(project_id__isnull=False, status="active")
        .values("project_id", "name")
        .annotate(total=models.Count("id"))
        .filter(total__gt=1)
        .order_by("project_id", "name")
        .first()
    )
    if duplicate_name:
        raise RuntimeError(
            f"Project {duplicate_name['project_id']} has duplicate active branch name "
            f"{duplicate_name['name']!r}. Resolve it before migrating."
        )


def clear_branch_projects(apps, schema_editor):
    VersionBranch = apps.get_model("dev_management_api", "VersionBranch")
    VersionBranch.objects.update(project_id=None)


class Migration(migrations.Migration):
    dependencies = [
        ("dev_management_api", "0011_version_branch_constraints"),
    ]

    operations = [
        migrations.AddField(
            model_name="versionbranch",
            name="project",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="version_branches",
                to="dev_management_api.developmentproject",
            ),
        ),
        migrations.RunPython(assign_branch_projects, clear_branch_projects),
    ]
