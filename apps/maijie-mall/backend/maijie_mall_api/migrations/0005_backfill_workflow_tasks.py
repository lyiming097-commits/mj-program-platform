from django.db import migrations


def backfill_workflow_tasks(apps, schema_editor):
    Task = apps.get_model("maijie_mall_api", "Task")
    PresalesRecord = apps.get_model("maijie_mall_api", "PresalesRecord")
    TempProduct = apps.get_model("maijie_mall_api", "TempProduct")

    for record in PresalesRecord.objects.filter(kind="task").iterator():
        payload = record.payload or {}
        Task.objects.get_or_create(
            task_type="presales_workflow",
            reference_type="presales_record",
            reference_id=record.id,
            defaults={
                "opportunity_id": record.opportunity_id,
                "title": str(payload.get("title") or "售前节点任务")[:200],
                "content": str(payload.get("content") or ""),
                "due_date": payload.get("due_date") or None,
                "priority": str(payload.get("priority") or "normal"),
                "status": record.status if record.status in {"pending", "doing", "done"} else "pending",
                "workflow_node": str(payload.get("node_key") or payload.get("workflow_node") or "presales_apply"),
                "history": list(payload.get("history") or []),
                "created_by_id": record.created_by_id,
                "assigned_to_id": record.created_by_id,
            },
        )

    for item in TempProduct.objects.filter(conversion_status="pending").iterator():
        Task.objects.get_or_create(
            task_type="temp_product_conversion",
            reference_type="temp_product",
            reference_id=item.id,
            defaults={
                "title": f"审核商品：{item.name}"[:200],
                "content": item.conversion_note or "",
                "priority": "high",
                "status": "pending",
                "created_by_id": item.conversion_requested_by_id or item.created_by_id,
            },
        )


class Migration(migrations.Migration):
    dependencies = [
        ("maijie_mall_api", "0004_product_source_fields"),
    ]

    operations = [
        migrations.RunPython(backfill_workflow_tasks, migrations.RunPython.noop),
    ]
