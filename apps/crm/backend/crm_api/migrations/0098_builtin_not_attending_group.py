from django.db import migrations
from django.db.models import F


def install_builtin_group(apps, schema_editor):
    alias = schema_editor.connection.alias
    groups = apps.get_model("crm_api", "CrmAttendanceGroupTemplate").objects.using(alias)
    key = "system-not-attending"
    if groups.filter(template_key=key).exists():
        return
    # A regular group with the same name must be reviewed before promotion;
    # silently changing its identity would change its members' statistics.
    if groups.filter(name="不考勤").exists():
        raise RuntimeError("已存在名为不考勤的普通分组，请核对后再升级为系统内置分组")
    groups.create(template_key=key, name="不考勤", is_default=False,
                  attendance_time="", non_attendance_time="", required_visit_count=0)
    revisions = apps.get_model("crm_api", "CrmConfigurationRevision").objects.using(alias)
    for key in ("attendance-group-templates", "attendance-groups"):
        row, _ = revisions.get_or_create(key=key, defaults={"revision": 1})
        revisions.filter(pk=row.pk).update(revision=F("revision") + 1)


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0097_work_log_comments")]
    operations = [migrations.RunPython(install_builtin_group, migrations.RunPython.noop)]
