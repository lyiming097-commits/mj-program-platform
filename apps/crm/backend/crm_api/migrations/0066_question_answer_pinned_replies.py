from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0065_question_answer_rich_text")]
    operations = [
        migrations.AddField(
            model_name="crmquestionanswercomment",
            name="is_pinned",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="crmquestionanswercomment",
            name="pinned_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AlterModelOptions(
            name="crmquestionanswercomment",
            options={"ordering": ["-is_pinned", "-pinned_at", "-created_at", "-id"]},
        ),
        migrations.RemoveIndex(model_name="crmquestionanswercomment", name="idx_crm_qa_comments"),
        migrations.AddIndex(
            model_name="crmquestionanswercomment",
            index=models.Index(fields=["question_answer", "is_deleted", "-is_pinned", "-pinned_at", "-created_at", "-id"], name="idx_crm_qa_reply_order"),
        ),
    ]
