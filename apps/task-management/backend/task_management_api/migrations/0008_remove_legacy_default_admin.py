from django.db import migrations


def remove_legacy_default_admin(apps, schema_editor):
    """Drop the one-row bootstrap rule created by the old implementation.

    Before the permission model became fully rule-driven, the first trusted
    platform administrator caused a direct ``admin`` rule to be persisted for
    the workspace owner.  There is no marker column on that historical row,
    so only remove the unambiguous bootstrap shape: the default workspace has
    exactly one app rule and that rule is a direct employee grant for the
    persisted owner.  Configurations with multiple rules are left untouched;
    administrators can explicitly remove any stale owner row from the UI.
    """
    AppPermissionRule = apps.get_model("task_management_api", "AppPermissionRule")
    TaskWorkspace = apps.get_model("task_management_api", "TaskWorkspace")

    for workspace in TaskWorkspace.objects.filter(key="default").only("owner_user_id", "owner_name"):
        owner_id = str(workspace.owner_user_id or "").strip()
        if not owner_id:
            continue
        rules = AppPermissionRule.objects.filter(permission="admin")
        if rules.count() != 1:
            continue
        rule = rules.first()
        if rule is None or rule.scope_type != "employee" or str(rule.target_id or "").strip() != owner_id:
            continue
        # The bootstrap helper always used the first sort position, the
        # owner's snapshot name, and the owner as the audit actor.  Requiring
        # that signature avoids deleting a deliberate one-person assignment.
        owner_name = str(workspace.owner_name or "").strip() or owner_id
        created_by = str(rule.created_by or "").strip()
        target_name = str(rule.target_name or "").strip()
        if rule.sort_order != 0 or created_by not in {"", owner_id}:
            continue
        if target_name and target_name not in {owner_name, owner_id}:
            continue
        rule.delete()


def preserve_rules(apps, schema_editor):
    # This is intentionally irreversible: recreating a row would silently
    # restore the very implicit administrator the migration removes.
    return None


class Migration(migrations.Migration):

    dependencies = [
        ("task_management_api", "0007_active_tree_name_constraints"),
    ]

    operations = [
        migrations.RunPython(remove_legacy_default_admin, preserve_rules),
    ]
