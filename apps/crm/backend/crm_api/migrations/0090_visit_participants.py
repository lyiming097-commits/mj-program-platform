from django.db import migrations, models
from django.contrib.postgres.indexes import GinIndex


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0089_work_log_reviews")]

    operations = [
        migrations.AddField(model_name="crmvisit", name="participant_user_ids", field=models.JSONField(blank=True, default=list)),
        migrations.AddField(model_name="crmvisit", name="participants", field=models.JSONField(blank=True, default=list)),
        migrations.AddIndex(model_name="crmvisit", index=GinIndex(fields=["participant_user_ids"], name="idx_crm_visit_participants")),
    ]
