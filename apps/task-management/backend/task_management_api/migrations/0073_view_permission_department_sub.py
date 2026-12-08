from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("task_management_api", "0072_task_pool_state")]

    operations = [
        migrations.AlterField(
            model_name="taskuserviewpermission", name="scope_type",
            field=models.CharField(max_length=16, choices=[
                ("department", "部门"), ("departmentSub", "部门及下级"), ("employee", "人员"),
            ]),
        ),
        migrations.AlterField(
            model_name="taskcompanytreepermission", name="scope_type",
            field=models.CharField(max_length=16, choices=[
                ("department", "部门"), ("departmentSub", "部门及下级"), ("employee", "人员"),
                ("excludedEmployee", "剔除人员"),
            ]),
        ),
        migrations.AlterField(
            model_name="taskdepartmenttreepermission", name="scope_type",
            field=models.CharField(max_length=16, choices=[
                ("department", "部门"), ("departmentSub", "部门及下级"), ("employee", "人员"),
                ("excludedEmployee", "剔除人员"), ("excludedDept", "移除默认查看部门"),
                ("excludedManager", "旧版主管撤销"), ("excludedMember", "撤销本次部门成员默认权限"),
            ]),
        ),
    ]
