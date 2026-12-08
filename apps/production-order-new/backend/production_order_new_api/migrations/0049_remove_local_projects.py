from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("production_order_new_api", "0048_project_sections"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RemoveField(
                    model_name="contractregister",
                    name="project",
                ),
                migrations.RunSQL(
                    sql=[
                        "ALTER TABLE production_project_register RENAME TO production_project_register_archive_202610",
                        "ALTER TABLE production_project_opportunity RENAME TO production_project_opportunity_archive_202610",
                    ],
                    reverse_sql=[
                        "ALTER TABLE production_project_opportunity_archive_202610 RENAME TO production_project_opportunity",
                        "ALTER TABLE production_project_register_archive_202610 RENAME TO production_project_register",
                    ],
                ),
            ],
            state_operations=[
                migrations.RemoveField(
                    model_name="contractregister",
                    name="project",
                ),
                migrations.DeleteModel(name="ProjectOpportunity"),
                migrations.DeleteModel(name="ProjectRegister"),
            ],
        ),
    ]
