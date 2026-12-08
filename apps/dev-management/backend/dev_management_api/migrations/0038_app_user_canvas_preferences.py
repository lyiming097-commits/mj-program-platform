from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0037_requirement_development_month_required")]

    operations = [
        migrations.CreateModel(
            name="AppUserPreference",
            fields=[
                ("user_id", models.CharField(max_length=64, primary_key=True, serialize=False)),
                ("canvas_background_gray", models.PositiveSmallIntegerField(default=241)),
                ("canvas_grid_enabled", models.BooleanField(default=True)),
                ("revision", models.PositiveBigIntegerField(default=1)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"db_table": "app_user_preferences"},
        ),
        migrations.AddConstraint(
            model_name="appuserpreference",
            constraint=models.CheckConstraint(
                condition=models.Q(canvas_background_gray__gte=0, canvas_background_gray__lte=255),
                name="chk_dev_canvas_gray",
            ),
        ),
    ]
