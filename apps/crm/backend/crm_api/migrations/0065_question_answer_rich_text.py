from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0064_question_answer_public_replies")]
    operations = [
        migrations.AddField(
            model_name="crmquestionanswercomment",
            name="body_html",
            field=models.TextField(blank=True, default=""),
        ),
    ]
