from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("warehouse_access", "0001_initial"),
        ("warehouse_companies", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="WarehouseUserPreference",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("user_id", models.CharField(max_length=64, unique=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "company",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="warehouse_user_preferences",
                        to="warehouse_companies.warehousecompany",
                    ),
                ),
            ],
            options={"db_table": "warehouse_user_preferences", "ordering": ["user_id"]},
        ),
    ]
