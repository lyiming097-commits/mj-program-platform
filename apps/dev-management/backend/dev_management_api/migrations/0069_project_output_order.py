from django.db import migrations, models


def preserve_output_order(apps, schema_editor):
    Output = apps.get_model("dev_management_api", "ProjectStageOutput")
    stage_id, index = None, 0
    pending = []
    for output in Output.objects.using(schema_editor.connection.alias).order_by("project_stage_id", "id").iterator():
        if output.project_stage_id != stage_id:
            stage_id, index = output.project_stage_id, 0
        output.sort_order = index
        index += 1
        pending.append(output)
        if len(pending) == 1000:
            Output.objects.using(schema_editor.connection.alias).bulk_update(pending, ["sort_order"])
            pending = []
    if pending:
        Output.objects.using(schema_editor.connection.alias).bulk_update(pending, ["sort_order"])


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0068_requirement_transfer_origin_scope")]
    operations = [
        migrations.AddField(model_name="projectstageoutput", name="sort_order", field=models.PositiveIntegerField(default=0)),
        migrations.RunPython(preserve_output_order, migrations.RunPython.noop),
        migrations.AlterModelOptions(name="projectstageoutput", options={"ordering": ["sort_order", "id"]}),
    ]
