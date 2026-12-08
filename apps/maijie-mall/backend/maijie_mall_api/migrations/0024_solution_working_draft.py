from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("maijie_mall_api", "0023_solution_quote_units")]

    operations = [
        migrations.CreateModel(
            name="SolutionWorkingDraft",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("payload", models.JSONField(default=dict)),
                ("solution", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="working_drafts", to="maijie_mall_api.solution")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="solution_working_drafts", to="maijie_mall_api.appuser")),
            ],
        ),
        migrations.AddConstraint(
            model_name="solutionworkingdraft",
            constraint=models.UniqueConstraint(fields=("solution", "user"), name="unique_solution_working_draft"),
        ),
    ]
