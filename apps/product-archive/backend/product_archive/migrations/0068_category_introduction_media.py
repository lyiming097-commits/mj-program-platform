from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("product_archive", "0067_product_introduction_video_permissions")]

    operations = [
        migrations.AddField(
            model_name="productarchivecategory",
            name="introduction_media",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
