from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("product_archive", "0032_base_bom_workshop_process_sequence"),
    ]

    operations = [
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="subject_level_one",
            field=models.CharField(blank=True, db_index=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="subject_level_two",
            field=models.CharField(blank=True, db_index=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="subject_level_three",
            field=models.CharField(blank=True, db_index=True, default="", max_length=128),
        ),
    ]
