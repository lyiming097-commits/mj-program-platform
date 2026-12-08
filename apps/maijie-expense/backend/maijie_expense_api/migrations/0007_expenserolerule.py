from django.db import migrations, models


def migrate_direct_assignments(apps, _schema_editor):
    assignment_model = apps.get_model("maijie_expense_api", "ExpenseRoleAssignment")
    rule_model = apps.get_model("maijie_expense_api", "ExpenseRoleRule")
    rule_model.objects.bulk_create([
        rule_model(
            role=assignment.role,
            scope_type="employee",
            target_id=assignment.user_id,
            target_name=assignment.user_name,
            sort_order=index,
            created_by=assignment.created_by,
        )
        for index, assignment in enumerate(assignment_model.objects.all())
    ], ignore_conflicts=True)


class Migration(migrations.Migration):
    dependencies = [("maijie_expense_api", "0006_expenseclaim_workflow_snapshot_and_more")]

    operations = [
        migrations.CreateModel(
            name="ExpenseRoleRule",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("role", models.CharField(choices=[("admin", "管理员"), ("approver", "审批人"), ("finance", "财务"), ("cc", "抄送人")], max_length=16)),
                ("scope_type", models.CharField(choices=[("department", "部门"), ("departmentSub", "部门及下级"), ("employee", "人员"), ("excludedEmployee", "排除人员")], max_length=24)),
                ("target_id", models.CharField(max_length=128)),
                ("target_name", models.CharField(blank=True, default="", max_length=255)),
                ("sort_order", models.PositiveIntegerField(default=0)),
                ("created_by", models.CharField(blank=True, default="", max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "db_table": "maijie_expense_role_rules",
                "ordering": ["role", "scope_type", "sort_order", "target_name", "target_id"],
                "constraints": [models.UniqueConstraint(fields=("role", "scope_type", "target_id"), name="uniq_expense_role_rule")],
            },
        ),
        migrations.RunPython(migrate_direct_assignments, migrations.RunPython.noop),
    ]
