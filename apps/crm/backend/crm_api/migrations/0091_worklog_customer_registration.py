from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0090_visit_participants")]

    operations = [
        migrations.CreateModel(
            name="CrmWorkLogCustomerRegistration",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("customer_key", models.CharField(max_length=320)),
                ("detail", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="customer_registration", to="crm_api.crmworklogvisitdetail")),
                ("source_visits", models.ManyToManyField(blank=True, related_name="customer_registrations", to="crm_api.crmvisit")),
                ("work_log", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="customer_registrations", to="crm_api.crmworklog")),
            ],
            options={
                "db_table": "crm_work_log_customer_registrations",
                "constraints": [models.UniqueConstraint(fields=("work_log", "customer_key"), name="uniq_worklog_customer_registration")],
            },
        ),
    ]
