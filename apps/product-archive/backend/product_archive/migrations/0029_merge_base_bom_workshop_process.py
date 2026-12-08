from django.db import migrations, models


WORKSHOP_PROCESS_OPTIONS = (
    "钣金折弯",
    "钣金激光",
    "钣金焊接",
    "喷塑",
    "木工",
    "白板",
    "电子",
    "装配",
)


def normalized_process_values(material):
    steps = material.process_steps if isinstance(material.process_steps, list) else []
    values = [str(value).strip() for value in steps if str(value).strip()]
    workshop = str(material.workshop or "").strip()
    if workshop:
        values.append(workshop)
    return values


def infer_workshop_process(material):
    for value in normalized_process_values(material):
        if value in WORKSHOP_PROCESS_OPTIONS:
            return value
        if "折弯" in value:
            return "钣金折弯"
        if "激光" in value:
            return "钣金激光"
        if "焊接" in value:
            return "钣金焊接"
        for option in WORKSHOP_PROCESS_OPTIONS[3:]:
            if option in value:
                return option
    return ""


def forwards(apps, schema_editor):
    Material = apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
    for material in Material.objects.all().iterator():
        Material.objects.filter(pk=material.pk).update(
            workshop_process=infer_workshop_process(material),
        )


def backwards(apps, schema_editor):
    Material = apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
    legacy_values = {
        "钣金折弯": ("钣金", ["折弯"]),
        "钣金激光": ("钣金", ["激光"]),
        "钣金焊接": ("钣金", ["焊接"]),
        "喷塑": ("喷塑", ["喷塑"]),
        "木工": ("木工", ["木工"]),
        "白板": ("白板", ["白板"]),
        "电子": ("电子", ["电子"]),
        "装配": ("装配", ["装配"]),
    }
    for material in Material.objects.all().iterator():
        workshop, process_steps = legacy_values.get(material.workshop_process, ("", []))
        Material.objects.filter(pk=material.pk).update(
            workshop=workshop,
            process_steps=process_steps,
        )


class Migration(migrations.Migration):

    dependencies = [
        ("product_archive", "0028_remove_base_bom_weight_volume"),
    ]

    operations = [
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="workshop_process",
            field=models.CharField(
                blank=True,
                choices=[(value, value) for value in WORKSHOP_PROCESS_OPTIONS],
                default="",
                max_length=16,
            ),
        ),
        migrations.RunPython(forwards, backwards),
        migrations.RemoveField(
            model_name="productarchivebasebommaterial",
            name="process_steps",
        ),
        migrations.RemoveField(
            model_name="productarchivebasebommaterial",
            name="workshop",
        ),
    ]
