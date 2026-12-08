from django.db import migrations, models
import django.db.models.deletion


ROLE_DESCRIPTIONS = {
    "admin": "允许进入商城设置并维护商品、权限与审计。",
    "manager": "允许管理项目、方案、任务和商品业务。",
    "product_manager": "允许维护商品、商城类目和敏感字段。",
    "salesperson": "允许商城选品、项目方案、任务和临时产品操作。",
    "viewer": "允许只读浏览迈杰商城。",
}


def migrate_existing_assignments(apps, _schema_editor):
    Role = apps.get_model("maijie_mall_api", "Role")
    RoleAssignmentConfig = apps.get_model("maijie_mall_api", "RoleAssignmentConfig")
    RoleAssignmentRule = apps.get_model("maijie_mall_api", "RoleAssignmentRule")
    created = 0
    for role in Role.objects.all():
        description = ROLE_DESCRIPTIONS.get(role.code)
        if description and role.description != description:
            role.description = description
            role.save(update_fields=["description", "updated_at"])
        for user in role.users.all():
            _, was_created = RoleAssignmentRule.objects.get_or_create(
                role=role,
                scope_type="employee",
                target_id=user.auth_user_id,
                defaults={"target_name": user.name, "sort_order": created},
            )
            if was_created:
                created += 1
    RoleAssignmentConfig.objects.update_or_create(
        key="default",
        defaults={"revision": 1 if created else 0, "configured": bool(created)},
    )


class Migration(migrations.Migration):
    dependencies = [("maijie_mall_api", "0002_seed_defaults")]

    operations = [
        migrations.AddField(
            model_name="appuser",
            name="department_ancestor_ids",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name="appuser",
            name="department_ids",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name="appuser",
            name="org_revision",
            field=models.BigIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="appuser",
            name="org_synced_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name="RoleAssignmentConfig",
            fields=[
                ("key", models.CharField(default="default", max_length=32, primary_key=True, serialize=False)),
                ("revision", models.PositiveBigIntegerField(default=0)),
                ("configured", models.BooleanField(default=False)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
        ),
        migrations.CreateModel(
            name="RoleAssignmentRule",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("scope_type", models.CharField(choices=[("department", "部门"), ("departmentSub", "部门及下级"), ("employee", "人员"), ("excludedEmployee", "排除人员")], max_length=24)),
                ("target_id", models.CharField(max_length=128)),
                ("target_name", models.CharField(blank=True, max_length=255)),
                ("sort_order", models.PositiveIntegerField(default=0)),
                ("created_by", models.CharField(blank=True, max_length=128)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("role", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="assignment_rules", to="maijie_mall_api.role")),
            ],
            options={
                "ordering": ["role_id", "scope_type", "sort_order", "target_name", "target_id"],
                "constraints": [models.UniqueConstraint(fields=("role", "scope_type", "target_id"), name="uniq_mall_role_assignment_rule")],
            },
        ),
        migrations.RunPython(migrate_existing_assignments, migrations.RunPython.noop),
    ]
