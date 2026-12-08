from django.db import migrations, models


DEFAULT_WORKFLOW = [
    {"id": "apply", "name": "报销申请", "owner": "申请人", "type": "start", "required": True},
    {"id": "department", "name": "部门审核", "owner": "审批人", "type": "approval", "mode": "或签", "required": False},
    {"id": "finance", "name": "财务审核", "owner": "财务", "type": "approval", "mode": "或签", "required": False},
    {"id": "payment", "name": "付款审核", "owner": "财务", "type": "approval", "mode": "或签", "required": False},
    {"id": "archive", "name": "完成", "owner": "系统", "type": "end", "required": True},
]


def populate_workflow_snapshots(apps, _schema_editor):
    claim_model = apps.get_model("maijie_expense_api", "ExpenseClaim")
    indexes = {"approving": 1, "finance": 2, "payment": 3, "completed": 4, "paid": 4}
    for claim in claim_model.objects.all().iterator():
        claim.workflow_snapshot = DEFAULT_WORKFLOW
        claim.workflow_index = indexes.get(claim.status, 0)
        claim.save(update_fields=["workflow_snapshot", "workflow_index"])


class Migration(migrations.Migration):
    dependencies = [("maijie_expense_api", "0005_expenseapprovalaction_checklist")]

    operations = [
        migrations.AddField(
            model_name="expenseclaim",
            name="workflow_index",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="expenseclaim",
            name="workflow_snapshot",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AlterField(
            model_name="expenseapprovalaction",
            name="action",
            field=models.CharField(
                choices=[("submit", "提交"), ("approve", "通过"), ("return", "退回"), ("withdraw", "撤回"), ("add_approver", "加签")],
                max_length=16,
            ),
        ),
        migrations.RunPython(populate_workflow_snapshots, migrations.RunPython.noop),
    ]
