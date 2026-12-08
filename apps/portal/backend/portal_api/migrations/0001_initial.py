from django.db import migrations, models
import django.db.models.deletion


def seed_modules(apps, schema_editor):
    portal_module = apps.get_model("portal_api", "PortalModule")
    defaults = [
        {
            "module_id": "crm",
            "label": "CRM",
            "description": "客户、拜访、商机业务",
            "path": "/crm/",
            "status": "active",
            "sort_order": 10,
        },
        {
            "module_id": "cable-mall",
            "label": "线缆商城",
            "description": "线材商城系统",
            "path": "/cable-mall/",
            "status": "active",
            "sort_order": 20,
        },
        {
            "module_id": "product-archive",
            "label": "产品档案",
            "description": "产品资料、参数、证书管理",
            "path": "",
            "status": "planned",
            "sort_order": 30,
        },
    ]
    for item in defaults:
        portal_module.objects.update_or_create(module_id=item["module_id"], defaults=item)


class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        migrations.CreateModel(
            name="PortalModule",
            fields=[
                ("module_id", models.SlugField(max_length=64, primary_key=True, serialize=False)),
                ("label", models.CharField(max_length=100)),
                ("description", models.CharField(blank=True, default="", max_length=255)),
                ("path", models.CharField(blank=True, default="", max_length=255)),
                ("status", models.CharField(db_index=True, default="active", max_length=16)),
                ("visibility", models.CharField(db_index=True, default="all", max_length=16)),
                ("sort_order", models.IntegerField(db_index=True, default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"db_table": "portal_modules", "ordering": ["sort_order", "module_id"]},
        ),
        migrations.CreateModel(
            name="PortalModuleAccess",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("user_id", models.CharField(db_index=True, max_length=64)),
                ("allowed", models.BooleanField(db_index=True, default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "module",
                    models.ForeignKey(
                        db_column="module_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="user_access_rules",
                        to="portal_api.portalmodule",
                    ),
                ),
            ],
            options={"db_table": "portal_module_access", "ordering": ["module_id", "user_id"]},
        ),
        migrations.AddConstraint(
            model_name="portalmoduleaccess",
            constraint=models.UniqueConstraint(fields=("module", "user_id"), name="uniq_portal_module_user_access"),
        ),
        migrations.RunPython(seed_modules, reverse_code=migrations.RunPython.noop),
    ]
