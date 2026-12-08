from django.db import migrations


LEGACY_DEFAULT_IDS = ["apply", "department", "finance", "payment", "archive"]
RESULT_CC_NODE = {
    "id": "result-cc",
    "name": "审批结果抄送",
    "owner": "抄送人",
    "type": "cc",
    "description": "审批完成后只读接收结果",
    "required": False,
}


def is_legacy_default(workflow):
    return (
        isinstance(workflow, list)
        and [node.get("id") for node in workflow if isinstance(node, dict)] == LEGACY_DEFAULT_IDS
        and not any(node.get("type") == "cc" for node in workflow if isinstance(node, dict))
    )


def add_result_cc_node(workflow):
    next_workflow = [dict(node) for node in workflow]
    end_index = next(index for index, node in enumerate(next_workflow) if node.get("type") == "end")
    next_workflow.insert(end_index, dict(RESULT_CC_NODE))
    return next_workflow, end_index + 1


def forwards(apps, _schema_editor):
    configuration_model = apps.get_model("maijie_expense_api", "ExpenseConfiguration")
    claim_model = apps.get_model("maijie_expense_api", "ExpenseClaim")

    configuration = configuration_model.objects.filter(key="workflow").first()
    if configuration is not None and is_legacy_default(configuration.data):
        workflow, _ = add_result_cc_node(configuration.data)
        configuration.data = workflow
        configuration.save(update_fields=["data", "updated_at"])

    for claim in claim_model.objects.all().iterator():
        if not is_legacy_default(claim.workflow_snapshot):
            continue
        workflow, end_index = add_result_cc_node(claim.workflow_snapshot)
        claim.workflow_snapshot = workflow
        if claim.status in {"completed", "paid"}:
            claim.workflow_index = end_index
        claim.save(update_fields=["workflow_snapshot", "workflow_index", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [("maijie_expense_api", "0007_expenserolerule")]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
