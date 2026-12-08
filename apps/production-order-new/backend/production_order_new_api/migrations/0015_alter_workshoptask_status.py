from django.db import migrations, models


def repair_split_mode(apps, schema_editor):
    OrderProduct = apps.get_model("production_order_new_api", "OrderProduct")
    WorkshopTask = apps.get_model("production_order_new_api", "WorkshopTask")
    OrderProduct.objects.filter(split_mode="none", split_items__isnull=False).distinct().update(split_mode="split")
    OrderProduct.objects.filter(split_mode="none", split_items__isnull=True, step_index__gte=2).update(split_mode="no_split")
    WorkshopTask.objects.filter(
        product__split_mode="split",
        split_item__isnull=True,
    ).exclude(status__in=["completed", "handoff", "cancelled"]).update(
        status="cancelled",
        note="历史车间任务未绑定拆单项，迁移时取消；请按拆单项重新派生任务",
    )


class Migration(migrations.Migration):

    dependencies = [
        ("production_order_new_api", "0014_alter_workshoptask_status"),
    ]

    operations = [
        migrations.AlterField(
            model_name="workshoptask",
            name="status",
            field=models.CharField(
                choices=[
                    ("queued", "待排产"),
                    ("in_progress", "生产中"),
                    ("inspection", "待检验"),
                    ("rework", "返工中"),
                    ("completed", "已完成"),
                    ("handoff", "已交接"),
                    ("blocked", "设备故障"),
                    ("cancelled", "已取消"),
                ],
                default="queued",
                max_length=16,
            ),
        ),
        migrations.RunPython(repair_split_mode, migrations.RunPython.noop),
    ]
