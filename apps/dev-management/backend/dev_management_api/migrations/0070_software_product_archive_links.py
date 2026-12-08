import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0069_project_output_order")]
    operations = [migrations.CreateModel(
        name="SoftwareProductArchiveLink",
        fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("scope_key", models.CharField(max_length=64)),
            ("scope", models.JSONField(default=dict)),
            ("product", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="archive_links", to="dev_management_api.customproductnode")),
        ],
        options={
            "db_table": "dev_software_product_archive_links", "ordering": ["id"],
            "constraints": [models.UniqueConstraint(fields=("product", "scope_key"), name="uniq_dev_software_archive_scope")],
        },
    )]
