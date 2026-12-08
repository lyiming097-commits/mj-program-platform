from django.db import migrations, models
from django.db.migrations.exceptions import IrreversibleError


def unify(apps, schema_editor):
    Old = apps.get_model("crm_api", "CrmWorkLogOnlineEntry")
    Detail = apps.get_model("crm_api", "CrmWorkLogVisitDetail")
    alias = schema_editor.connection.alias
    for row in Old.objects.using(alias).all().iterator(chunk_size=500):
        if Detail.objects.using(alias).filter(pk=row.pk).exists():
            raise RuntimeError(f"线上交流ID与登记明细冲突：{row.pk}，迁移已中止")
        Detail.objects.using(alias).create(detail_id=row.pk, work_log_id=row.work_log_id,
            activity_type="online", customer_id=row.customer_id, customer_name=row.customer_name,
            entry_details={"otherContent": row.content}, sort_order=row.sort_order)
        Detail.objects.using(alias).filter(pk=row.pk).update(created_at=row.created_at, updated_at=row.updated_at)


def restore(apps, schema_editor):
    Old = apps.get_model("crm_api", "CrmWorkLogOnlineEntry")
    Detail = apps.get_model("crm_api", "CrmWorkLogVisitDetail")
    Attachment = apps.get_model("crm_api", "CrmWorkLogAttachment")
    alias = schema_editor.connection.alias
    rows = Detail.objects.using(alias).filter(activity_type="online")
    if Attachment.objects.using(alias).filter(visit_detail_id__in=rows.values("pk")).exists():
        raise IrreversibleError("线上交流已有图片附件，不能回退为旧单文本表")
    for row in rows.iterator(chunk_size=500):
        entry = row.entry_details or {}
        if row.purpose or row.result or row.problems or row.next_actions or any(value for key, value in entry.items() if key != "otherContent"):
            raise IrreversibleError("线上交流已有完整登记信息，请使用数据库备份回退")
        Old.objects.using(alias).create(entry_id=row.pk, work_log_id=row.work_log_id,
            customer_id=row.customer_id, customer_name=row.customer_name, content=entry.get("otherContent", ""), sort_order=row.sort_order)
        Old.objects.using(alias).filter(pk=row.pk).update(created_at=row.created_at, updated_at=row.updated_at)
    rows.delete()
    # The next reverse operation removes constraints from this same table.
    # Flush deferred FK triggers before PostgreSQL performs that ALTER TABLE.
    if schema_editor.connection.vendor == "postgresql":
        with schema_editor.connection.cursor() as cursor:
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0095_customer_contact_soft_delete")]
    operations = [
        migrations.AddField(model_name="crmworklogvisitdetail", name="activity_type",
            field=models.CharField(max_length=16, default="offline", choices=[("offline", "线下拜访"), ("online", "线上交流")])),
        migrations.AddConstraint(model_name="crmworklogvisitdetail", constraint=models.CheckConstraint(
            condition=models.Q(activity_type__in=["offline", "online"]), name="chk_worklog_activity_type")),
        migrations.AddConstraint(model_name="crmworklogvisitdetail", constraint=models.CheckConstraint(
            condition=models.Q(activity_type="offline") | models.Q(source_visit__isnull=True), name="chk_online_without_checkin")),
        migrations.RunPython(unify, restore),
        migrations.DeleteModel(name="CrmWorkLogOnlineEntry"),
    ]
