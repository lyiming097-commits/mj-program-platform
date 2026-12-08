from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0040_product_comment_acknowledgements")]

    operations = [
        migrations.AddField(
            model_name="productcomment",
            name="accepted_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="productcomment",
            name="accepted_by_actor_user_id",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="productcomment",
            name="accepted_by_name_snapshot",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="productcomment",
            name="accepted_by_user_id",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.DeleteModel(name="ProductCommentAcknowledgement"),
    ]
