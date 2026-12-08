import uuid

from django.db import migrations


def preserve_saved_answers(apps, schema_editor):
    question_model = apps.get_model("crm_api", "CrmQuestionAnswer")
    reply_model = apps.get_model("crm_api", "CrmQuestionAnswerComment")
    database = schema_editor.connection.alias
    for question in question_model.objects.using(database).exclude(answer="").iterator():
        if not question.answer.strip():
            continue
        reply, created = reply_model.objects.using(database).get_or_create(
            id=uuid.uuid5(question.id, "legacy-formal-answer"),
            defaults={
                "question_answer_id": question.id,
                "body": question.answer,
                "created_by": question.answered_by or question.updated_by or question.created_by,
                "created_by_name": question.answered_by_name or question.updated_by_name or question.created_by_name,
            },
        )
        if created:
            reply_model.objects.using(database).filter(id=reply.id).update(
                created_at=question.answered_at or question.updated_at,
            )


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0063_question_answer_collaboration")]
    operations = [migrations.RunPython(preserve_saved_answers, migrations.RunPython.noop)]
