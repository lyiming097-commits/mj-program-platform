from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0006_realign_identity_sequences"),
    ]

    operations = [
        migrations.CreateModel(
            name="CrmOtherBusinessYear",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("year", models.PositiveSmallIntegerField(unique=True)),
                ("month_01_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("month_02_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("month_03_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("month_04_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("month_05_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("month_06_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("month_07_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("month_08_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("month_09_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("month_10_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("month_11_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("month_12_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("attachment_name", models.CharField(blank=True, default="", max_length=255)),
                ("attachment_path", models.TextField(blank=True, default="")),
                ("attachment_size", models.PositiveBigIntegerField(default=0)),
                ("attachment_content_type", models.CharField(blank=True, default="", max_length=128)),
                ("attachment_uploaded_at", models.DateTimeField(blank=True, null=True)),
                ("attachment_uploaded_by", models.CharField(blank=True, default="", max_length=64)),
                ("revision", models.PositiveBigIntegerField(default=0)),
                ("created_by", models.CharField(blank=True, default="", max_length=64)),
                ("updated_by", models.CharField(blank=True, default="", max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "db_table": "crm_other_business_years",
                "ordering": ["-year"],
            },
        ),
    ]
