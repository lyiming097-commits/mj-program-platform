from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("task_management_api", "0084_custom_department_directory")]
    operations = [
        migrations.AddField("taskdepartmentcollaborationentry", "progress_required", models.BooleanField(default=False)),
        migrations.AlterField("taskdepartmentcollaborationentry", "relationship",
            models.CharField(max_length=16, choices=[
                ("incoming", "公司交办部门的"), ("dept_incoming", "其他部门交办本部门的"),
                ("outgoing", "部门交办个人的"), ("dept_outgoing", "本部门交办给其他部门的")])),
    ]
