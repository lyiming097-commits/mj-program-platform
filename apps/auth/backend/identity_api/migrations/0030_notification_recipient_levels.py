from django.db import migrations, models


def populate_recipient_levels(apps, schema_editor):
    Notice = apps.get_model("identity_api", "PlatformNotification")
    Recipient = apps.get_model("identity_api", "NotificationRecipient")
    alias = schema_editor.connection.alias
    # Historical acknowledgement text and actor snapshots remain immutable.
    Notice.objects.using(alias).filter(level="confirm").update(level="accept")
    for level in ("ordinary", "accept", "cc"):
        Recipient.objects.using(alias).filter(notification_id__in=Notice.objects.using(alias).filter(level=level).values("id")).update(level=level)


class Migration(migrations.Migration):
    dependencies = [("identity_api", "0029_notification_levels")]
    operations = [
        migrations.AlterField(model_name="platformnotification", name="level", field=models.CharField(choices=[("ordinary", "普通通知"), ("confirm", "确认（历史）"), ("accept", "确认并接受通知"), ("cc", "抄送通知")], db_default="ordinary", default="ordinary", max_length=12)),
        migrations.AlterField(model_name="notificationacknowledgement", name="level", field=models.CharField(choices=[("ordinary", "普通通知"), ("confirm", "确认（历史）"), ("accept", "确认并接受通知"), ("cc", "抄送通知")], max_length=12)),
        migrations.AddField(model_name="notificationrecipient", name="level", field=models.CharField(choices=[("ordinary", "普通通知"), ("confirm", "确认（历史）"), ("accept", "确认并接受通知"), ("cc", "抄送通知")], db_default="ordinary", default="ordinary", max_length=12)),
        migrations.RunPython(populate_recipient_levels, migrations.RunPython.noop),
    ]
