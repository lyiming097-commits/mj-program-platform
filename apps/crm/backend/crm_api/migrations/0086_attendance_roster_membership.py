from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0085_attendance_month_group_snapshot")]
    operations = [
        migrations.AddField(
            model_name="crmattendancegroupmonthsetting", name="roster_generation",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.CreateModel(
            name="CrmAttendanceRosterMember",
            fields=[
                ("employee", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, primary_key=True, serialize=False, to="crm_api.employee")),
                ("active", models.BooleanField(default=True)),
                ("generation", models.PositiveIntegerField(default=0)),
                ("entered_month", models.DateField()),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"db_table": "crm_attendance_roster_members"},
        ),
    ]
