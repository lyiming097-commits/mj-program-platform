from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("reward_api", "0003_material_attachments"),
    ]

    operations = [
        migrations.RenameField(
            model_name="rewardapplication",
            old_name="reward_description_html",
            new_name="application_note_html",
        ),
        migrations.RenameField(
            model_name="rewardapplication",
            old_name="reward_description_text",
            new_name="application_note_text",
        ),
        migrations.RenameField(
            model_name="rewardmaterialrevision",
            old_name="reward_description_html",
            new_name="application_note_html",
        ),
        migrations.RenameField(
            model_name="rewardmaterialrevision",
            old_name="reward_description_text",
            new_name="application_note_text",
        ),
        migrations.AlterField(
            model_name="rewardapplication",
            name="application_note_html",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AlterField(
            model_name="rewardapplication",
            name="application_note_text",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AlterField(
            model_name="rewardmaterialrevision",
            name="application_note_html",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AlterField(
            model_name="rewardmaterialrevision",
            name="application_note_text",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="rewardapplication",
            name="reward_content_html",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="rewardapplication",
            name="reward_content_text",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="rewardmaterialrevision",
            name="reward_content_html",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="rewardmaterialrevision",
            name="reward_content_text",
            field=models.TextField(blank=True, default=""),
        ),
    ]
