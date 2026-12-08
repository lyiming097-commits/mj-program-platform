from django.db import migrations
from django.db.models import F


BUILTIN_KEY = "system-no-attendance"
BUILTIN_NAME = "无考勤"


def install_builtin_group(apps, schema_editor):
    alias = schema_editor.connection.alias
    group_model = apps.get_model("crm_api", "CrmAttendanceGroupTemplate")
    revision_model = apps.get_model("crm_api", "CrmConfigurationRevision")
    groups = group_model.objects.using(alias)
    group = groups.select_for_update().filter(template_key=BUILTIN_KEY).first()
    if group is None:
        group = groups.select_for_update().filter(name=BUILTIN_NAME).first()
    if group is not None:
        # Promote the existing row in place: preserve its ID, assignments, default
        # status, authors and timestamps. Never overwrite a different rule.
        if (group.name, group.attendance_time, group.non_attendance_time, group.required_visit_count) != (BUILTIN_NAME, "", "", 0):
            raise RuntimeError("现有无考勤分组配置不符合空时段、0次拜访，请核对后再升级")
        if group.template_key == BUILTIN_KEY:
            return
        groups.filter(pk=group.pk).update(template_key=BUILTIN_KEY)
    else:
        groups.create(template_key=BUILTIN_KEY, name=BUILTIN_NAME,
                      attendance_time="", non_attendance_time="", required_visit_count=0,
                      is_default=False)
    # Both collection editors and personnel selectors must reload the new identity.
    for key in ("attendance-group-templates", "attendance-groups"):
        state, _ = revision_model.objects.using(alias).get_or_create(key=key, defaults={"revision": 1})
        revision_model.objects.using(alias).filter(pk=state.pk).update(revision=F("revision") + 1)


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0082_customer_business_info_lock")]
    operations = [migrations.RunPython(install_builtin_group, migrations.RunPython.noop)]
