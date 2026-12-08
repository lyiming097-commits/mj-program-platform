from django.db import migrations


PRODUCT_OPTIMIZATION = "\u4ea7\u54c1\u4f18\u5316"
VALID_REQUIREMENT_TYPES = (
    PRODUCT_OPTIMIZATION,
    "\u65b0\u4ea7\u54c1\u5f00\u53d1",
    "\u95ee\u9898\u4fee\u590d",
)


def normalize_requirement_types(apps, schema_editor):
    Requirement = apps.get_model("dev_management_api", "DevelopmentRequirement")
    database = schema_editor.connection.alias
    (
        Requirement.objects.using(database)
        .exclude(source__in=VALID_REQUIREMENT_TYPES)
        .update(source=PRODUCT_OPTIMIZATION)
    )


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0043_project_creator_name_snapshot")]

    operations = [
        migrations.RunPython(
            normalize_requirement_types,
            migrations.RunPython.noop,
        ),
    ]
