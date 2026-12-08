import uuid

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0091_worklog_customer_registration")]

    operations = [
        migrations.CreateModel(
            name="CrmCustomerPortrait",
            fields=[
                ("customer", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, primary_key=True, related_name="portrait_record", serialize=False, to="crm_api.crmcustomer")),
                ("data", models.JSONField(blank=True, default=dict)),
                ("revision", models.PositiveIntegerField(default=1)),
                ("updated_by", models.CharField(blank=True, default="", max_length=64)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"db_table": "crm_customer_portraits"},
        ),
        migrations.CreateModel(
            name="CrmCustomerPortraitAttachment",
            fields=[
                ("attachment_id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("product_key", models.CharField(max_length=128)),
                ("file", models.FileField(upload_to="crm/customer_portraits/%Y/%m/")),
                ("name", models.CharField(max_length=255)),
                ("content_type", models.CharField(blank=True, default="", max_length=128)),
                ("size", models.PositiveBigIntegerField(default=0)),
                ("uploaded_by", models.CharField(blank=True, default="", max_length=64)),
                ("uploaded_at", models.DateTimeField(auto_now_add=True)),
                ("portrait", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="attachments", to="crm_api.crmcustomerportrait")),
            ],
            options={"db_table": "crm_customer_portrait_attachments", "ordering": ["uploaded_at", "attachment_id"]},
        ),
    ]
