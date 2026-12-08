from django.db import migrations
from django.db.models import Exists, OuterRef


def initialize_department_visibility(apps, schema_editor):
    """Reset existing personal visibility once; retain order and root ACLs."""
    alias = schema_editor.connection.alias
    Department = apps.get_model("task_management_api", "TaskDepartment")
    Member = apps.get_model("task_management_api", "TaskDepartmentMember")
    Preference = apps.get_model("task_management_api", "TaskDepartmentTreePreference")
    active_departments = Department.objects.using(alias).filter(
        is_active=True, is_selectable=True, directory_source="dingtalk",
        auth_department_id__isnull=False,
    )
    # Auth sync materializes every current supervisor as a member. Do not use
    # stale manager metadata or an ACL grant as organizational membership.
    membership = Member.objects.using(alias).filter(
        department_id=OuterRef("department_id"), user_id=OuterRef("user_id"),
    )
    Preference.objects.using(alias).filter(department_id__in=active_departments).update(
        is_hidden=~Exists(membership),
    )


class Migration(migrations.Migration):
    dependencies = [("task_management_api", "0044_department_tree_access")]
    operations = [migrations.RunPython(initialize_department_visibility, migrations.RunPython.noop)]
