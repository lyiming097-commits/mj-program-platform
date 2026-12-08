from django.db import migrations, models


PROCESS_MAP = {
    "钣金下料": "钣金下料",
    "钣金激光": "钣金下料",
    "钣金折弯": "钣金折弯",
    "钣金五金": "钣金五金",
    "钣金焊接": "钣金焊接",
    "喷塑": "钣金喷塑",
    "钣金喷塑": "钣金喷塑",
    "木工": "木工",
    "装配": "装配",
}
REVERSE_PROCESS_MAP = {
    "钣金下料": "钣金激光",
    "钣金折弯": "钣金折弯",
    "钣金五金": "",
    "钣金焊接": "钣金焊接",
    "钣金喷塑": "喷塑",
    "木工": "木工",
    "装配": "装配",
}


def normalized_processes(value):
    if isinstance(value, (list, tuple)):
        raw_values = value
    else:
        raw_values = str(value or "").replace("->", "→").split("→")
    result = []
    for raw_value in raw_values:
        mapped = PROCESS_MAP.get(str(raw_value or "").strip(), "")
        if mapped and mapped not in result:
            result.append(mapped)
    return result


def forwards(apps, schema_editor):
    Material = apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
    Node = apps.get_model("product_archive", "ProductArchiveStandardBomNode")
    for material in Material.objects.all().iterator():
        Material.objects.filter(pk=material.pk).update(
            workshop_process_values=normalized_processes(material.workshop_process),
        )
    for node in Node.objects.all().iterator():
        payload = dict(node.source_payload or {})
        if "车间工艺" not in payload:
            continue
        payload["车间工艺"] = " → ".join(normalized_processes(payload.get("车间工艺")))
        Node.objects.filter(pk=node.pk).update(source_payload=payload)


def backwards(apps, schema_editor):
    Material = apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
    Node = apps.get_model("product_archive", "ProductArchiveStandardBomNode")
    for material in Material.objects.all().iterator():
        values = material.workshop_process_values if isinstance(material.workshop_process_values, list) else []
        legacy_value = next((REVERSE_PROCESS_MAP.get(value, "") for value in values if REVERSE_PROCESS_MAP.get(value, "")), "")
        Material.objects.filter(pk=material.pk).update(workshop_process=legacy_value)
    for node in Node.objects.all().iterator():
        payload = dict(node.source_payload or {})
        if "车间工艺" not in payload:
            continue
        values = normalized_processes(payload.get("车间工艺"))
        payload["车间工艺"] = next((REVERSE_PROCESS_MAP.get(value, "") for value in values if REVERSE_PROCESS_MAP.get(value, "")), "")
        Node.objects.filter(pk=node.pk).update(source_payload=payload)


class Migration(migrations.Migration):

    dependencies = [
        ("product_archive", "0031_base_bom_material_extended_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="workshop_process_values",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.RunPython(forwards, backwards),
        migrations.RemoveField(
            model_name="productarchivebasebommaterial",
            name="workshop_process",
        ),
        migrations.RenameField(
            model_name="productarchivebasebommaterial",
            old_name="workshop_process_values",
            new_name="workshop_process",
        ),
    ]
