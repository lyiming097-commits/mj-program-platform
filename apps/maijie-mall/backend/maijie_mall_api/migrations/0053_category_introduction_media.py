from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("maijie_mall_api", "0052_remove_mallpricepreference_unlock_state"),
    ]

    operations = [
        migrations.AddField(
            model_name="category",
            name="introduction_video_url",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="category",
            name="introduction_files",
            field=models.JSONField(blank=True, default=list),
        ),
    ]
